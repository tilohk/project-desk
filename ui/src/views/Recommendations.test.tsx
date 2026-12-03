import { fireEvent, render, screen } from '@testing-library/react'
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

function data(changes: Partial<Data>): Data {
  return {
    source: 'code',
    items: [
      {
        action: 'lower_main_fader',
        label: 'Lower the Main fader',
        text: 'Lower the level into Main until no samples reach 0 dBFS.',
        issue_ids: ['i1'],
        targets: ['Main'],
      },
      {
        action: 'lower_main_fader',
        label: 'Lower the Main fader',
        text: 'Lower the Main fader to 0 dB by 2.5 dB.',
        issue_ids: ['i2'],
        targets: ['Main'],
      },
    ],
    problems: [
      { id: 'i1', source: 'take', issue: clipping },
      { id: 'i2', source: 'set', issue: fader },
    ],
    reasons: ['not asked yet'],
    can_ask: true,
    model: 'qwen3:8b',
    prompt_version: 'recommend-v2',
    written_at: null,
    ...changes,
  }
}

function respond(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status }))
}

describe('Recommendations', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the fixes written in code until the model is asked', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(data({}))))

    render(<Recommendations projectId={1} />)

    expect(await screen.findByText('Fixes written in code, one per problem.')).toBeTruthy()
    expect(screen.getAllByText('Lower the Main fader')).toHaveLength(2)
    expect(screen.getByText(clipping.message)).toBeTruthy()
    expect(screen.getByText('Ask the local model')).toBeTruthy()
  })

  it('shows the checked recommendations of the model', async () => {
    const answered = data({
      source: 'llm',
      items: [
        {
          action: 'lower_main_fader',
          label: 'Lower the Main fader',
          text: 'The Main fader at +2.5 dB comes after the limiter and causes the clipping.',
          issue_ids: ['i1', 'i2'],
          targets: ['Main'],
        },
      ],
      reasons: [],
      written_at: '2026-12-03T10:00:00Z',
    })
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST' ? respond(answered) : respond(data({})),
    )
    vi.stubGlobal('fetch', fetch)

    render(<Recommendations projectId={1} />)
    fireEvent.click(await screen.findByText('Ask the local model'))

    expect(await screen.findByText(/comes after the limiter and causes the clipping/)).toBeTruthy()
    expect(screen.getByText(/Recommended by qwen3:8b on this machine/)).toBeTruthy()
    expect(screen.getByText('Ask again')).toBeTruthy()
    expect(fetch.mock.calls.at(-1)?.[0]).toBe('/api/projects/1/recommendations')
  })

  it('says why the model’s recommendations are not shown', async () => {
    const rejected = data({ reasons: ["recommendation 1 uses taste or style words ['warm']"] })
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST' ? respond(rejected) : respond(data({})),
    )
    vi.stubGlobal('fetch', fetch)

    render(<Recommendations projectId={1} />)
    fireEvent.click(await screen.findByText('Ask the local model'))

    expect(await screen.findByText(/not shown: recommendation 1 uses taste/)).toBeTruthy()
  })

  it('is hidden without open problems', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(data({ items: [], problems: [], can_ask: false }))))

    const { container } = render(<Recommendations projectId={1} />)

    expect(screen.getByText('Loading…')).toBeTruthy()
    await vi.waitFor(() => expect(screen.queryByText('Loading…')).toBeNull())
    expect(container.innerHTML).toBe('')
  })
})
