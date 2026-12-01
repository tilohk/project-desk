import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ProjectSummary } from '../api'
import { ProjectList } from './ProjectList'

const project: ProjectSummary = {
  id: 1,
  name: 'dub techno',
  folder: '/music/Dub Project',
  status: 'mixing',
  missing: false,
  last_saved_at: '2026-11-30T22:00:00Z',
  tempo_bpm: 124,
  time_signature: '4/4',
  track_count: 12,
  file_size_bytes: 446_620,
  live_version: 'Ableton Live 12.4.6',
  version_count: 7,
  open_note_count: 2,
  tags: [{ id: 3, name: 'dub', category: 'genre', source: 'manual' }],
}

function respond(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('ProjectList', () => {
  const fetchMock = vi.fn((input: string) =>
    respond(input.startsWith('/api/tags') ? [] : [project]),
  )

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    fetchMock.mockClear()
  })

  it('shows projects with their metadata', async () => {
    render(<ProjectList />)

    expect(await screen.findByRole('link', { name: 'dub techno' })).toHaveProperty(
      'hash',
      '#/projects/1',
    )
    const table = within(screen.getByRole('table'))
    expect(table.getByText('Mixing')).toBeTruthy()
    expect(table.getByText('124 BPM')).toBeTruthy()
    expect(table.getByText('436 KB')).toBeTruthy()
    expect(table.getByText('dub')).toBeTruthy()
    expect(table.getByText('2 open notes')).toBeTruthy()
    expect(table.getByText('Dub Project')).toBeTruthy()
  })

  it('passes search and filters to the API', async () => {
    render(<ProjectList />)
    await screen.findByText('dub techno')

    await userEvent.type(screen.getByLabelText('Search projects'), 'dub')
    await userEvent.selectOptions(screen.getByLabelText('Filter by status'), 'done')
    await userEvent.click(screen.getByLabelText('Show missing'))

    await waitFor(() => {
      expect(fetchMock).toHaveBeenLastCalledWith(
        '/api/projects?q=dub&status=done&include_missing=true',
        expect.objectContaining({ method: 'GET' }),
      )
    })
  })

  it('shows API errors', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify({ detail: 'host not allowed' }), { status: 403 })),
    )

    render(<ProjectList />)

    expect((await screen.findAllByRole('alert'))[0]?.textContent).toBe('host not allowed')
  })
})
