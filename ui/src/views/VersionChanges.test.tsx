import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { VersionChanges as Changes } from '../api'
import { VersionChanges } from './VersionChanges'

const base: Changes = {
  version_id: 7,
  previous_version_id: 6,
  changes: ['c1', 'c2'].map((id) => ({ id, kind: 'track_added', track: id, facts: {} })),
  template: ["Added 2 midi tracks: 'a' and 'b'."],
}

function respond(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('VersionChanges', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the grouped sentences', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond(base)))

    render(<VersionChanges versionId={7} />)

    expect(await screen.findByText("Added 2 midi tracks: 'a' and 'b'.")).toBeTruthy()
    expect(screen.queryByText(/AI/)).toBeNull()
  })

  it('says when there is no earlier version', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond({ ...base, previous_version_id: null })))

    render(<VersionChanges versionId={1} />)

    expect(await screen.findByText('First version in the history.')).toBeTruthy()
  })
})
