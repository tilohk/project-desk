import { useState, type FormEvent } from 'react'
import { api, RELEASE_KINDS, type Release, type ReleaseKind } from '../api'
import { ErrorText, Loading } from '../components/Status'
import { formatTempo } from '../format'
import { links } from '../router'
import { useAsync } from '../useAsync'

export function Releases() {
  const releases = useAsync(() => api.releases(), 'releases')
  const projects = useAsync(() => api.projects(), 'projects')
  const [title, setTitle] = useState('')
  const [kind, setKind] = useState<ReleaseKind>('ep')
  const [date, setDate] = useState('')
  const [error, setError] = useState<string>()

  async function run(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      releases.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault()
    await run(() => api.createRelease(title, kind, date || null))
    setTitle('')
    setDate('')
  }

  return (
    <section>
      <header className="page-header">
        <h1>Releases</h1>
      </header>
      <form className="row panel" onSubmit={(event) => void create(event)}>
        <input
          aria-label="Release title"
          placeholder="Title"
          value={title}
          maxLength={256}
          onChange={(event) => setTitle(event.target.value)}
        />
        <select
          aria-label="Release type"
          value={kind}
          onChange={(event) => setKind(event.target.value as ReleaseKind)}
        >
          {RELEASE_KINDS.map((k) => (
            <option key={k} value={k}>
              {k.toUpperCase()}
            </option>
          ))}
        </select>
        <input
          type="date"
          aria-label="Planned release date"
          value={date}
          onChange={(event) => setDate(event.target.value)}
        />
        <button type="submit" disabled={title.trim() === ''}>
          Create release
        </button>
      </form>
      <ErrorText error={error} />
      <Loading state={releases} />
      {releases.data?.length === 0 && <p className="message muted">No releases yet.</p>}
      {releases.data?.map((release) => (
        <ReleaseCard
          key={release.id}
          release={release}
          projects={projects.data ?? []}
          onTracks={(ids) => run(() => api.setReleaseTracks(release.id, ids))}
          onDelete={() => run(() => api.deleteRelease(release.id))}
        />
      ))}
    </section>
  )
}

function ReleaseCard({
  release,
  projects,
  onTracks,
  onDelete,
}: {
  release: Release
  projects: { id: number; name: string }[]
  onTracks: (ids: number[]) => Promise<void>
  onDelete: () => Promise<void>
}) {
  const ids = release.tracks.map((track) => track.project.id)
  const available = projects.filter((project) => !ids.includes(project.id))

  function move(index: number, offset: number) {
    const next = [...ids]
    const target = index + offset
    const a = next[index]
    const b = next[target]
    if (a === undefined || b === undefined) return
    next[index] = b
    next[target] = a
    void onTracks(next)
  }

  return (
    <article className="panel release">
      <header className="page-header">
        <div>
          <h2>{release.title}</h2>
          <span className="muted">
            {release.kind.toUpperCase()}
            {release.planned_date && ` · planned ${release.planned_date}`}
          </span>
        </div>
        <button
          type="button"
          className="link danger"
          onClick={() => {
            if (window.confirm(`Delete the release "${release.title}"? The projects stay.`)) {
              void onDelete()
            }
          }}
        >
          Delete
        </button>
      </header>
      <ol className="tracklist">
        {release.tracks.map((track, index) => (
          <li key={track.project.id}>
            <a href={links.project(track.project.id)}>{track.project.name}</a>
            <span className="muted">{formatTempo(track.project.tempo_bpm)}</span>
            <span className="actions">
              <button type="button" className="link" disabled={index === 0} onClick={() => move(index, -1)} aria-label={`Move ${track.project.name} up`}>
                ↑
              </button>
              <button type="button" className="link" disabled={index === ids.length - 1} onClick={() => move(index, 1)} aria-label={`Move ${track.project.name} down`}>
                ↓
              </button>
              <button type="button" className="link danger" onClick={() => void onTracks(ids.filter((id) => id !== track.project.id))}>
                Remove
              </button>
            </span>
          </li>
        ))}
      </ol>
      {available.length > 0 && (
        <select
          aria-label={`Add a project to ${release.title}`}
          value=""
          onChange={(event) => void onTracks([...ids, Number(event.target.value)])}
        >
          <option value="">Add project…</option>
          {available.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </select>
      )}
    </article>
  )
}
