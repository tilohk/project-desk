import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Issue, Recommendations as Data } from '../api'
import { Recommendations } from './Recommendations'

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
  rule: 'main_above_0db',
  message: 'Main fader is at +2.5 dB.',
  target: 'main',
  unit: 'dB',
  fingerprint: 'main_above_0db:main',
}

const data: Data = {
  items: [
    {
      action: 'lower_main_fader',
      label: 'Lower the Main fader',
      text: 'Lower the Main fader to 0 dB by 2.5 dB; add gain before the limiter instead.',
      issue_ids: ['i2', 'i1'],
      targets: ['Main'],
    },
  ],
  problems: [
    { id: 'i1', source: 'take', issue: clipping },
    { id: 'i2', source: 'set', issue: fader },
  ],
}

function respond(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('Recommendations', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows each fix with the problems it fixes', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(data)))

    render(<Recommendations projectId={1} />)

    expect(await screen.findByText('Lower the Main fader')).toBeTruthy()
    expect(screen.getByText(/by 2.5 dB/)).toBeTruthy()
    expect(screen.getByText(clipping.message)).toBeTruthy()
    expect(screen.getByText(fader.message)).toBeTruthy()
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('is hidden without open problems', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond({ items: [], problems: [] })))

    const { container } = render(<Recommendations projectId={1} />)

    expect(screen.getByText('Loading…')).toBeTruthy()
    await vi.waitFor(() => expect(screen.queryByText('Loading…')).toBeNull())
    expect(container.innerHTML).toBe('')
  })
})
