import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { VersionChanges as Changes } from '../api'
import { VersionChanges } from './VersionChanges'

const changes = ['c1', 'c2', 'c3', 'c4'].map((id) => ({ id, kind: 'track_added', track: id, facts: {} }))

const base: Changes = {
  version_id: 7,
  previous_version_id: 6,
  changes,
  template: ['Added midi track a.', 'Added midi track b.', 'Added midi track c.', 'Added midi track d.'],
  summary: null,
  reasons: [],
  llm_enabled: true,
}

function respond(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('VersionChanges', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the AI summary with the full list behind a toggle', async () => {
    const summary = {
      headline: 'Four new tracks',
      points: [{ text: 'Added tracks a to d.', change_ids: ['c1', 'c2', 'c3', 'c4'] }],
      model: 'claude-opus-5-5',
      created_at: '2026-12-01T20:00:00Z',
    }
    vi.stubGlobal('fetch', vi.fn(() => respond({ ...base, summary })))

    render(<VersionChanges versionId={7} onSummarized={() => {}} />)

    expect(await screen.findByText('Four new tracks')).toBeTruthy()
    expect(screen.getByText('AI').getAttribute('title')).toBe(
      'Written by claude-opus-5-5 from the change list',
    )
    expect(screen.getByText('All 4 changes')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Summarize with AI' })).toBeNull()
  })

  it('shows the template and asks for a summary on request', async () => {
    const fetchMock = vi.fn((_url: string, init?: RequestInit) =>
      init?.method === 'POST'
        ? respond({ ...base, reasons: ['changes not covered: [c4]'] })
        : respond(base),
    )
    vi.stubGlobal('fetch', fetchMock)
    const onSummarized = vi.fn()

    render(<VersionChanges versionId={7} onSummarized={onSummarized} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Summarize with AI' }))

    expect(screen.getByText('Added midi track a.')).toBeTruthy()
    expect(await screen.findByText('No AI summary: changes not covered: [c4]')).toBeTruthy()
    expect(fetchMock).toHaveBeenLastCalledWith('/api/versions/7/summary', expect.objectContaining({ method: 'POST' }))
    expect(onSummarized).toHaveBeenCalled()
  })

  it('offers no AI for small diffs, disabled AI or the first version', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond({ ...base, changes: changes.slice(0, 2), template: ['x', 'y'] })))
    const { unmount } = render(<VersionChanges versionId={7} onSummarized={() => {}} />)
    expect(await screen.findByText('x')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Summarize with AI' })).toBeNull()
    unmount()

    vi.stubGlobal('fetch', vi.fn(() => respond({ ...base, previous_version_id: null })))
    render(<VersionChanges versionId={1} onSummarized={() => {}} />)
    expect(await screen.findByText('First version in the history.')).toBeTruthy()
  })
})
