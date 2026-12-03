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
  unit: 'dB',
  fingerprint: 'track_gain_high:7',
}

function report(changes: Partial<ReportData>): ReportData {
  return {
    issues: [
      { source: 'take', issue: clipping, accepted_value: null },
      { source: 'set', issue: fader, accepted_value: null },
    ],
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

  it('lists the open issues with where they come from', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(report({}))))

    render(<Report projectId={1} onChange={() => {}} />)

    expect(await screen.findByText(clipping.message)).toBeTruthy()
    expect(screen.getByText(fader.message)).toBeTruthy()
    expect(screen.getByText('latest take').getAttribute('href')).toBe('#/recordings/5')
    expect(screen.getByText('latest save')).toBeTruthy()
    expect(screen.getAllByText('Artistic choice')).toHaveLength(2)
  })

  it('says when an issue came back worse than accepted', async () => {
    const worse = report({ issues: [{ source: 'take', issue: clipping, accepted_value: 60 }] })
    vi.stubGlobal('fetch', vi.fn(() => respond(worse)))

    render(<Report projectId={1} onChange={() => {}} />)

    expect(await screen.findByText(/Worse than what you accepted \(60 samples\)/)).toBeTruthy()
  })

  it('accepts an issue from the take', async () => {
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST' ? respond({}) : respond(report({})),
    )
    vi.stubGlobal('fetch', fetch)
    const onChange = vi.fn()

    render(<Report projectId={1} onChange={onChange} />)
    const [fromTake] = await screen.findAllByText('Artistic choice')
    fireEvent.click(fromTake as HTMLElement)
    fireEvent.click(screen.getByText('Accept'))

    await vi.waitFor(() => expect(onChange).toHaveBeenCalled())
    const body: unknown = JSON.parse(String(fetch.mock.calls.at(-1)?.[1]?.body))
    expect(body).toMatchObject({ recording_id: 5, fingerprint: 'clipping:main', scope: 'project' })
  })

  it('says when nothing is open', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(report({ issues: [] }))))

    render(<Report projectId={1} onChange={() => {}} />)

    expect(await screen.findByText('No open issues in the latest save or the latest take.')).toBeTruthy()
  })
})
