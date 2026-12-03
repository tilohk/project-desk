import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CheckRule, Issue, ProjectIssues, Suppression } from '../api'
import { Checks } from './Checks'

const rules: CheckRule[] = [
  { id: 'missing_sample', severity: 'error', title: 'Missing samples', description: 'Not on disk.' },
  { id: 'track_off', severity: 'info', title: 'Tracks switched off', description: 'Activator off.' },
  { id: 'empty_track', severity: 'info', title: 'Tracks without clips', description: 'No clips.' },
]

function issue(rule: string, severity: Issue['severity'], message: string): Issue {
  return {
    rule,
    severity,
    message,
    target: null,
    target_id: message,
    value: null,
    threshold: null,
    unit: null,
    time_ranges: [],
    fingerprint: `${rule}:${message}`,
  }
}

function respond(body: ProjectIssues) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('Checks', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('groups issues by rule with errors open and notes collapsed', async () => {
    const issues = [
      issue('missing_sample', 'error', 'Sample file not found: kick.wav'),
      issue('track_off', 'info', "'Alt' is switched off."),
      issue('track_off', 'info', "'Old' is switched off."),
    ]
    vi.stubGlobal('fetch', vi.fn(() => respond({ version_id: 3, issues, rules, worse: [], accepted: [] })))

    render(<Checks projectId={1} status="in_progress" />)

    expect(await screen.findByText('1 error · 2 notes in the latest save')).toBeTruthy()
    const groups = [...document.querySelectorAll('details')].map((details) => details.open)
    expect(groups).toEqual([true, false])
    expect(screen.getByText('Sample file not found: kick.wav')).toBeTruthy()
    expect(screen.queryByText('Tracks without clips')).toBeNull() // no issues, no group
  })

  it('says when nothing was found', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond({ version_id: 3, issues: [], rules, worse: [], accepted: [] })))

    render(<Checks projectId={1} status="mixing" />)

    expect(await screen.findByText('No open issues found by the 3 checks.')).toBeTruthy()
  })

  it('shows issues that came back and the accepted ones, and accepts an issue', async () => {
    const fader = { ...issue('missing_sample', 'error', 'Sample file not found: kick.wav') }
    const off = issue('track_off', 'info', "'Alt' is switched off.")
    const body: ProjectIssues = {
      version_id: 3,
      issues: [fader],
      rules,
      worse: [{ fingerprint: fader.fingerprint, suppression: suppression({ accepted_value: 2, unit: 'dB' }) }],
      accepted: [{ issue: off, suppression: suppression({ reason: 'kept as an alternative' }) }],
    }
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST'
        ? Promise.resolve(new Response(JSON.stringify(suppression({})), { status: 201 }))
        : respond(body),
    )
    vi.stubGlobal('fetch', fetch)

    render(<Checks projectId={1} status="mixing" />)

    expect(await screen.findByText(/Worse than what you accepted \(2 dB\)/)).toBeTruthy()
    expect(screen.getByText('Accepted as artistic choices')).toBeTruthy()
    expect(screen.getByText(/“kept as an alternative” · this project/)).toBeTruthy()

    fireEvent.click(screen.getByText('Artistic choice'))
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'on purpose' } })
    fireEvent.change(screen.getByLabelText('Scope'), { target: { value: 'all' } })
    fireEvent.click(screen.getByText('Accept'))

    await screen.findByText('Artistic choice')
    const post = fetch.mock.calls.find(([, init]) => init?.method === 'POST')
    expect(post?.[0]).toBe('/api/suppressions')
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      project_id: 1,
      fingerprint: fader.fingerprint,
      scope: 'all',
      reason: 'on purpose',
    })
  })
})

function suppression(changes: Partial<Suppression>): Suppression {
  return {
    id: 4,
    scope: 'project',
    project_id: 1,
    project_name: 'Night Drive',
    rule: 'track_off',
    target_id: null,
    target: null,
    accepted_value: null,
    unit: null,
    tolerance: 1,
    tolerance_relative: false,
    tolerance_is_default: true,
    reason: null,
    created_at: '2026-12-03T10:00:00Z',
    ...changes,
  }
}
