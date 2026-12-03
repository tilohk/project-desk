import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CheckRule, Issue, ProjectIssues } from '../api'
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
    vi.stubGlobal('fetch', vi.fn(() => respond({ version_id: 3, issues, rules })))

    render(<Checks projectId={1} status="in_progress" />)

    expect(await screen.findByText('1 error · 2 notes in the latest save')).toBeTruthy()
    const groups = [...document.querySelectorAll('details')].map((details) => details.open)
    expect(groups).toEqual([true, false])
    expect(screen.getByText('Sample file not found: kick.wav')).toBeTruthy()
    expect(screen.queryByText('Tracks without clips')).toBeNull() // no issues, no group
  })

  it('says when nothing was found', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond({ version_id: 3, issues: [], rules })))

    render(<Checks projectId={1} status="mixing" />)

    expect(await screen.findByText('No issues found by the 3 checks.')).toBeTruthy()
  })
})
