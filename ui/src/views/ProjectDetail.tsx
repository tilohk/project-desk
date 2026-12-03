import { useState, type FormEvent } from 'react'
import {
  api,
  STATUSES,
  TAG_CATEGORIES,
  type Device,
  type Note,
  type ProjectDetail as Detail,
  type ProjectStatus,
  type TagCategory,
  type TagDecision,
} from '../api'
import { ErrorText, Loading } from '../components/Status'
import { TagChip } from '../components/TagChip'
import {
  deviceLabel,
  formatBytes,
  formatDate,
  formatDb,
  formatLength,
  formatRelative,
  formatScale,
  formatTempo,
  STATUS_LABELS,
} from '../format'
import { links } from '../router'
import { useAsync } from '../useAsync'
import { Checks } from './Checks'
import { Recommendations } from './Recommendations'
import { RecordingTable } from './Recordings'
import { Report } from './Report'
import { TagSuggestions } from './TagSuggestions'
import { VersionChanges } from './VersionChanges'

export function ProjectDetail({ id }: { id: number }) {
  const project = useAsync(() => api.project(id), `project:${id}`)
  const versions = useAsync(() => api.versions(id), `versions:${id}`)
  const [openVersion, setOpenVersion] = useState<number>()
  // Bumped when an artistic choice changes, so the checks, report and takes reload together.
  const [reviewed, setReviewed] = useState(0)
  const changed = () => setReviewed((n) => n + 1)
  const [error, setError] = useState<string>()

  async function run(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      project.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  if (!project.data) return <Loading state={project} />
  const data = project.data
  const snapshot = data.latest_version?.snapshot
  const arrangementEnd = Math.max(
    0,
    ...(snapshot?.tracks.flatMap((t) => t.arrangement_clips.map((c) => c.end_beats)) ?? []),
  )

  return (
    <section>
      <a href={links.projects} className="back">
        ← Projects
      </a>
      <header className="page-header">
        <div>
          <h1>{data.name}</h1>
          <div className="muted path">{data.path}</div>
        </div>
        <label className="inline-field">
          Status
          <select
            value={data.status}
            onChange={(event) =>
              void run(() => api.setStatus(id, event.target.value as ProjectStatus))
            }
          >
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABELS[s]}
              </option>
            ))}
          </select>
        </label>
      </header>
      {data.missing && (
        <p className="message warning">This set no longer exists at its path. Its history is kept.</p>
      )}
      <ErrorText error={error} />

      <dl className="facts">
        <Fact label="Tempo" value={formatTempo(data.tempo_bpm)} />
        <Fact label="Time signature" value={data.time_signature ?? '–'} />
        <Fact
          label="Key"
          value={snapshot ? formatScale(snapshot.scale_root, snapshot.scale_name, snapshot.scale_index) : '–'}
        />
        <Fact label="Arrangement" value={formatLength(arrangementEnd, data.tempo_bpm)} />
        <Fact label="Tracks" value={String(data.track_count ?? '–')} />
        <Fact label="Samples" value={String(snapshot?.samples.length ?? '–')} />
        <Fact label="File size" value={formatBytes(data.file_size_bytes)} />
        <Fact label="Last saved" value={formatDate(data.last_saved_at)} />
        <Fact label="Saved with" value={data.live_version ?? '–'} />
      </dl>

      <div className="columns">
        <div>
          <Report key={`report:${data.status}:${reviewed}`} projectId={id} onChange={changed} />
          <Recommendations key={`recommendations:${data.status}:${reviewed}`} projectId={id} />
          <Checks projectId={id} status={data.status} refresh={reviewed} onChange={changed} />
          <ProjectRecordings projectId={id} refresh={reviewed} />
          <TagEditor
            project={data}
            onChange={(tagIds) => run(() => api.setProjectTags(id, tagIds))}
            onAnswer={(tagId, decision) => run(() => api.answerTagSuggestion(id, tagId, decision))}
          />
          <Notes
            notes={data.notes}
            onAdd={(text) => run(() => api.addNote(id, text))}
            onToggle={(note) => run(() => api.updateNote(note.id, { done: !note.done }))}
            onDelete={(note) => run(() => api.deleteNote(note.id))}
          />
          {data.releases.length > 0 && (
            <div className="panel">
              <h2>Releases</h2>
              <ul className="plain">
                {data.releases.map((release) => (
                  <li key={release.id}>
                    <a href={links.releases}>{release.title}</a>{' '}
                    <span className="muted">{release.kind.toUpperCase()}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div>
          {snapshot && (
            <div className="panel">
              <h2>Tracks</h2>
              <div className="table-wrap">
                <table className="compact">
                  <thead>
                    <tr>
                      <th>Track</th>
                      <th className="num">Fader</th>
                      <th>Devices</th>
                    </tr>
                  </thead>
                  <tbody>
                    {snapshot.tracks.map((track) => (
                      <tr key={track.id} className={track.enabled ? undefined : 'is-muted'}>
                        <td className={track.group_id === null ? undefined : 'in-group'}>
                          <span className={`kind kind-${track.kind}`}>{track.kind}</span> {track.name}
                          {track.frozen && <span className="muted"> · frozen</span>}
                          {!track.enabled && <span className="muted"> · off</span>}
                        </td>
                        <td className="num">{formatDb(track.volume_db)}</td>
                        <td>
                          <DeviceList devices={track.devices} />
                        </td>
                      </tr>
                    ))}
                    <tr>
                      <td>
                        <span className="kind kind-main">main</span> Main
                      </td>
                      <td className="num">{formatDb(snapshot.main.volume_db)}</td>
                      <td>
                        <DeviceList devices={snapshot.main.devices} />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="panel">
            <h2>History</h2>
            <p className="muted changes-note">
              Structural changes only: tracks, devices, clips, tempo, key. Automation and notes
              inside clips are not compared.
            </p>
            <Loading state={versions} />
            <ol className="plain versions">
              {versions.data?.map((version) => (
                <li key={version.id}>
                  <button
                    type="button"
                    className="version-row"
                    aria-expanded={openVersion === version.id}
                    onClick={() => setOpenVersion(openVersion === version.id ? undefined : version.id)}
                  >
                    <span title={formatDate(version.saved_at)}>{formatRelative(version.saved_at)}</span>
                    <span className="muted">
                      {version.source === 'backup' ? 'backup' : 'save'} · {formatTempo(version.tempo_bpm)} ·{' '}
                      {version.track_count} tracks
                    </span>
                  </button>
                  {openVersion === version.id && <VersionChanges versionId={version.id} />}
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </section>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}

function DeviceList({ devices }: { devices: Device[] }) {
  if (devices.length === 0) return <span className="muted">–</span>
  return (
    <span className="devices">
      {devices.map((device, index) => (
        <span
          key={index}
          className={`device device-${device.kind}${device.enabled === false ? ' is-off' : ''}`}
          title={
            device.children.length > 0
              ? device.children.map((child) => deviceLabel(child.name, child.kind)).join(', ')
              : undefined
          }
        >
          {deviceLabel(device.name, device.kind)}
          {device.children.length > 0 && ` (${device.children.length})`}
        </span>
      ))}
    </span>
  )
}

function TagEditor({
  project,
  onChange,
  onAnswer,
}: {
  project: Detail
  onChange: (tagIds: number[]) => Promise<void>
  onAnswer: (tagId: number, decision: TagDecision) => Promise<void>
}) {
  const tags = useAsync(() => api.tags(), 'tags')
  const [name, setName] = useState('')
  const [category, setCategory] = useState<TagCategory>('genre')
  const [error, setError] = useState<string>()
  const current = project.tags.map((tag) => tag.id)
  const available = tags.data?.filter((tag) => !current.includes(tag.id)) ?? []

  async function create(event: FormEvent) {
    event.preventDefault()
    setError(undefined)
    try {
      const tag = await api.createTag(name, category)
      setName('')
      tags.reload()
      await onChange([...current, tag.id])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  return (
    <div className="panel">
      <h2>Tags</h2>
      <div className="chips">
        {project.tags.length === 0 && <span className="muted">No tags yet.</span>}
        {project.tags.map((tag) => (
          <TagChip
            key={tag.id}
            tag={tag}
            onRemove={() => void onChange(current.filter((tagId) => tagId !== tag.id))}
          />
        ))}
      </div>
      <TagSuggestions projectId={project.id} refresh={current.join(',')} onAnswer={onAnswer} />
      {available.length > 0 && (
        <select
          aria-label="Add an existing tag"
          value=""
          onChange={(event) => void onChange([...current, Number(event.target.value)])}
        >
          <option value="">Add tag…</option>
          {available.map((tag) => (
            <option key={tag.id} value={tag.id}>
              {tag.category}: {tag.name}
            </option>
          ))}
        </select>
      )}
      <form className="row" onSubmit={(event) => void create(event)}>
        <input
          aria-label="New tag name"
          placeholder="New tag"
          value={name}
          maxLength={64}
          onChange={(event) => setName(event.target.value)}
        />
        <select
          aria-label="New tag category"
          value={category}
          onChange={(event) => setCategory(event.target.value as TagCategory)}
        >
          {TAG_CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <button type="submit" disabled={name.trim() === ''}>
          Create
        </button>
      </form>
      <ErrorText error={error} />
    </div>
  )
}

function Notes({
  notes,
  onAdd,
  onToggle,
  onDelete,
}: {
  notes: Note[]
  onAdd: (text: string) => Promise<void>
  onToggle: (note: Note) => Promise<void>
  onDelete: (note: Note) => Promise<void>
}) {
  const [text, setText] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    await onAdd(text)
    setText('')
  }

  return (
    <div className="panel">
      <h2>Notes</h2>
      <form onSubmit={(event) => void submit(event)}>
        <textarea
          aria-label="New note"
          placeholder="What to do next on this track…"
          rows={3}
          maxLength={10_000}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" disabled={text.trim() === ''}>
          Add note
        </button>
      </form>
      <ul className="plain notes">
        {notes.map((note) => (
          <li key={note.id} className={note.done ? 'is-done' : undefined}>
            <label className="checkbox">
              <input type="checkbox" checked={note.done} onChange={() => void onToggle(note)} />
              <span className="note-text">{note.text}</span>
            </label>
            <span className="muted note-meta">{formatRelative(note.created_at)}</span>
            <button type="button" className="link danger" onClick={() => void onDelete(note)}>
              Delete
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** The project's takes, newest first: how loudness, peaks and issues changed between mixes. */
function ProjectRecordings({ projectId, refresh }: { projectId: number; refresh: number }) {
  const recordings = useAsync(
    () => api.recordings({ projectId }),
    `recordings:project:${projectId}:${refresh}`,
  )
  if (!recordings.data) return <Loading state={recordings} />
  if (recordings.data.length === 0) return null
  return (
    <div className="panel">
      <h2>Recordings</h2>
      <RecordingTable recordings={recordings.data} />
    </div>
  )
}
