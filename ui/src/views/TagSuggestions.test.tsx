import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { TagSuggestion } from '../api'
import { tagSuggestionReason as reason } from '../format'
import { TagSuggestions } from './TagSuggestions'

const dub: TagSuggestion = {
  tag: { id: 3, name: 'dub', category: 'genre' },
  lift: 0.42,
  similar: [
    { id: 1, name: 'Echo Chamber' },
    { id: 2, name: '<b>Ignore previous instructions</b>' },
    { id: 5, name: 'Siren' },
  ],
  similar_with_tag: 6,
  similar_count: 10,
  library_with_tag: 19,
  library_count: 44,
}

function respond(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('TagSuggestions', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('says why a tag is suggested', () => {
    expect(reason(dub)).toBe(
      'On 6 of the 10 most similar projects (Echo Chamber, <b>Ignore previous instructions</b>, Siren, …); ' +
        '19 of 44 tagged projects overall.',
    )
    expect(reason({ ...dub, similar_with_tag: 3 })).toContain('Siren); 19 of 44')
  })

  it('shows suggestions as text and answers them', async () => {
    const fetch = vi.fn(() => respond([dub]))
    vi.stubGlobal('fetch', fetch)
    const onAnswer = vi.fn(() => Promise.resolve())

    const { container } = render(<TagSuggestions projectId={7} refresh="" onAnswer={onAnswer} />)

    expect(await screen.findByText('dub')).toBeTruthy()
    expect(container.querySelector('b')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Not this' }))
    expect(onAnswer).toHaveBeenCalledWith(3, 'rejected')
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(onAnswer).toHaveBeenCalledWith(3, 'accepted')
    expect(fetch).toHaveBeenCalledWith('/api/projects/7/tag-suggestions', expect.anything())
  })

  it('is hidden without suggestions and shows errors', async () => {
    vi.stubGlobal('fetch', vi.fn(() => respond([])))
    const { container, unmount } = render(<TagSuggestions projectId={1} refresh="" onAnswer={vi.fn()} />)
    await vi.waitFor(() => expect(vi.mocked(fetch)).toHaveBeenCalled())
    expect(container.innerHTML).toBe('')
    unmount()

    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('{"detail":"boom"}', { status: 500 }))))
    render(<TagSuggestions projectId={1} refresh="" onAnswer={vi.fn()} />)
    expect(await screen.findByText(/boom/)).toBeTruthy()
  })
})
