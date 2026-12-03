import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Issue, Report as ReportData } from '../api'
import { Report } from './Report'

const clipping: Issue = {
  rule: 'clipping',
  severity: 'warning',
  message: '240 clipped samples in 2 places, first at 1:32, highest +0.9 dBFS',
  target: 'main output',
  target_id: 'main',
  value: 240,
  threshold: 0,
  unit: 'samples',
  time_ranges: [],
  fingerprint: 'clipping:main',
}
const fader: Issue = {
  ...clipping,
  rule: 'track_gain_high',
  message: "Fader on 'Bass' is at +4.0 dB.",
  target: "'Bass'",
  target_id: '7',
  fingerprint: 'track_gain_high:7',
}

function report(changes: Partial<ReportData>): ReportData {
  return {
    source: 'code',
    items: [
      { text: clipping.message, issue_ids: ['i1'] },
      { text: fader.message, issue_ids: ['i2'] },
    ],
    issues: [
      { id: 'i1', source: 'take', issue: clipping, accepted_value: null },
      { id: 'i2', source: 'set', issue: fader, accepted_value: null },
    ],
    reasons: ['not written yet'],
    can_write: true,
    model: 'qwen3:8b',
    prompt_version: 'report-v3',
    written_at: null,
    recording_id: 5,
    version_id: 9,
    ...changes,
  }
}

function respond(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status }))
}

describe('Report', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lists the issues until the model has written a report', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(report({}))))

    render(<Report projectId={1} onChange={() => {}} />)

    expect(await screen.findByText('Not written by the model yet.')).toBeTruthy()
    expect(screen.getByText(clipping.message)).toBeTruthy()
    expect(screen.getByText('latest take').getAttribute('href')).toBe('#/recordings/5')
    expect(screen.getByText('latest save')).toBeTruthy()
    expect(screen.getAllByText('Artistic choice')).toHaveLength(2)
  })

  it('shows the checked text the model wrote', async () => {
    const written = report({
      source: 'llm',
      items: [{ text: "Clipping and the fader on 'Bass' are over their limits.", issue_ids: ['i1', 'i2'] }],
      reasons: [],
      written_at: '2026-12-03T10:00:00Z',
    })
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST' ? respond(written) : respond(report({})),
    )
    vi.stubGlobal('fetch', fetch)

    render(<Report projectId={1} onChange={() => {}} />)
    fireEvent.click(await screen.findByText('Write with local model'))

    expect(await screen.findByText("Clipping and the fader on 'Bass' are over their limits.")).toBeTruthy()
    expect(screen.getByText(/Written by qwen3:8b on this machine/)).toBeTruthy()
    expect(screen.getByText('Write again')).toBeTruthy()
    expect(fetch.mock.calls.at(-1)?.[0]).toBe('/api/projects/1/report')
  })

  it('says why the model text is not shown', async () => {
    const rejected = report({ reasons: ['item 1 uses advice or judgment words [\'should\']'] })
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST' ? respond(rejected) : respond(report({})),
    )
    vi.stubGlobal('fetch', fetch)

    render(<Report projectId={1} onChange={() => {}} />)
    fireEvent.click(await screen.findByText('Write with local model'))

    expect(await screen.findByText(/The model’s text is not shown: item 1 uses advice/)).toBeTruthy()
    expect(screen.getByText(fader.message)).toBeTruthy()
  })

  it('has nothing to write without open issues', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(report({ items: [], issues: [], can_write: false }))))

    render(<Report projectId={1} onChange={() => {}} />)

    expect(await screen.findByText('No open issues in the latest save or the latest take.')).toBeTruthy()
    expect(screen.queryByText('Write with local model')).toBeNull()
  })
})
