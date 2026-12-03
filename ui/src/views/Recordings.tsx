import { useState } from 'react'
import { api, type Assignment, type Recording, type Severity } from '../api'
import { ErrorText, Loading } from '../components/Status'
import { formatClock, formatDate, formatValue } from '../format'
import { links } from '../router'
import { useAsync } from '../useAsync'
import { count } from '../labels'

const ASSIGNMENT_LABELS: Record<Assignment, string> = {
  auto: 'matched',
  manual: 'assigned',
  unassigned: 'unassigned',
  reference: 'reference',
}

export function IssueCounts({ counts }: { counts: Record<Severity, number> }) {
  const parts = (['error', 'warning', 'info'] as const).filter((s) => counts[s] > 0)
  if (parts.length === 0) return <span className="muted">none</span>
  return (
    <>
      {parts.map((severity, index) => (
        <span key={severity}>
          {index > 0 && ' · '}
          <span className={`severity-${severity}`}>{count(counts[severity], severity)}</span>
        </span>
      ))}
    </>
  )
}

/** Every take from audio_monitor's inbox, newest first, and the reference tracks. */
export function Recordings() {
  const [filter, setFilter] = useState<Assignment | ''>('')
  const recordings = useAsync(
    () => api.recordings(filter ? { assignment: filter } : {}),
    `recordings:${filter}`,
  )

  return (
    <section>
      <header className="page-header">
        <h1>Recordings</h1>
        <label className="inline-field">
          Show
          <select value={filter} onChange={(event) => setFilter(event.target.value as Assignment | '')}>
            <option value="">All takes</option>
            <option value="unassigned">Unassigned</option>
            <option value="reference">References</option>
          </select>
        </label>
      </header>
      <p className="muted">
        Takes recorded with audio_monitor (⌃⌥⌘R) appear here once they are in the inbox. Each one is
        matched to the project saved most recently before it.
      </p>
      {recordings.data ? <RecordingTable recordings={recordings.data} showProject /> : <Loading state={recordings} />}
      <References />
    </section>
  )
}

export function RecordingTable({
  recordings,
  showProject = false,
}: {
  recordings: Recording[]
  showProject?: boolean
}) {
  if (recordings.length === 0) return <p className="message muted">No recordings yet.</p>
  return (
    <div className="table-wrap">
      <table className="compact">
        <thead>
          <tr>
            <th>Recorded</th>
            {showProject && <th>Project</th>}
            <th className="num">Length</th>
            <th className="num">Loudness</th>
            <th className="num">True peak</th>
            <th className="num">Clipped</th>
            <th>Issues</th>
          </tr>
        </thead>
        <tbody>
          {recordings.map((r) => (
            <tr key={r.id}>
              <td>
                <a href={links.recording(r.id)}>{formatDate(r.started_at)}</a>
                {r.dropped_frames > 0 && <span className="severity-warning"> · gaps</span>}
              </td>
              {showProject && (
                <td>
                  {r.project_id !== null ? (
                    <a href={links.project(r.project_id)}>{r.project_name}</a>
                  ) : (
                    <span className="muted">{ASSIGNMENT_LABELS[r.assignment]}</span>
                  )}
                </td>
              )}
              <td className="num">{formatClock(r.duration_s)}</td>
              <td className="num">{formatValue(r.integrated_lufs, 'LUFS')}</td>
              <td className="num">{formatValue(r.true_peak_dbtp, 'dBTP')}</td>
              <td className="num">{r.clipped_samples ?? '–'}</td>
              <td>
                {r.analysis_status === 'failed' ? (
                  <span className="severity-error">analysis failed</span>
                ) : (
                  <IssueCounts counts={r.issue_counts} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function References() {
  const references = useAsync(() => api.references(), 'references')
  const [error, setError] = useState<string>()

  async function remove(id: number) {
    setError(undefined)
    try {
      await api.deleteReference(id)
      references.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  return (
    <div className="panel">
      <h2>References</h2>
      <p className="muted changes-note">
        Tracks I compare my mixes with, per genre. Only their measurements are kept. Record one with
        audio_monitor, then choose “Use as reference” on the take.
      </p>
      <ErrorText error={error} />
      {!references.data ? (
        <Loading state={references} />
      ) : references.data.length === 0 ? (
        <p className="muted">No references yet. Band comparisons (low-mid build-up, harshness) need at least one.</p>
      ) : (
        <ul className="plain">
          {references.data.map((ref) => (
            <li key={ref.id}>
              <span className="chip chip-genre">{ref.genre}</span> {ref.name}{' '}
              <span className="muted">{formatValue(ref.integrated_lufs, 'LUFS')}</span>{' '}
              <button type="button" className="link danger" onClick={() => void remove(ref.id)}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
