import { useState, type FormEvent } from 'react'
import { api, BANDS, type RecordingDetail as Detail } from '../api'
import { AcceptedIssues } from '../components/ArtisticChoice'
import { ErrorText, Loading } from '../components/Status'
import { formatClock, formatDate, formatValue } from '../format'
import { links } from '../router'
import { useAsync } from '../useAsync'
import { IssueGroups } from './Checks'

export function RecordingDetail({ id }: { id: number }) {
  const recording = useAsync(() => api.recording(id), `recording:${id}`)
  const [error, setError] = useState<string>()

  async function run(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      recording.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  if (!recording.data) return <Loading state={recording} />
  const data = recording.data
  const m = data.measurements

  return (
    <section>
      <a href={links.recordings} className="back">
        ← Recordings
      </a>
      <header className="page-header">
        <div>
          <h1>Take of {formatDate(data.started_at)}</h1>
          <div className="muted path">{data.file_name}</div>
        </div>
        {data.assignment !== 'reference' && (
          <ProjectPicker
            value={data.project_id}
            onChange={(projectId) => void run(() => api.assignRecording(id, projectId))}
          />
        )}
      </header>
      <p className="muted">
        {data.project_id !== null ? (
          <>
            {data.assignment === 'auto' ? 'Matched to ' : 'Assigned to '}
            <a href={links.project(data.project_id)}>{data.project_name}</a>
            {data.version_saved_at
              ? `, the save of ${formatDate(data.version_saved_at)}.`
              : ', no save before the take.'}
          </>
        ) : data.assignment === 'reference' ? (
          'This take is a reference track.'
        ) : (
          'No project was saved in the hours before this take, so it is unassigned.'
        )}
      </p>
      <ErrorText error={error} />
      {data.dropped_frames > 0 && (
        <p className="message warning">
          {data.dropped_frames} frames were lost while recording, so the take has gaps.
        </p>
      )}
      {data.analysis_status === 'failed' && (
        <p className="message error">Analysis failed: {data.analysis_error}</p>
      )}

      {m && (
        <dl className="facts">
          <Fact label="Length" value={formatClock(m.duration_s)} />
          <Fact label="Integrated" value={formatValue(m.integrated_lufs, 'LUFS')} />
          <Fact label="Short-term max" value={formatValue(m.short_term_max_lufs, 'LUFS')} />
          <Fact label="Loudness range" value={formatValue(m.loudness_range_lu, 'LU')} />
          <Fact label="True peak" value={formatValue(m.true_peak_dbtp, 'dBTP')} />
          <Fact label="Clipped samples" value={String(m.clipped_samples)} />
          <Fact label="Correlation" value={formatValue(m.correlation, '', 2, true)} />
          <Fact label="Low end correlation" value={formatValue(m.low_end_correlation, '', 2, true)} />
          <Fact label="Sample rate" value={`${m.sample_rate / 1000} kHz`} />
        </dl>
      )}

      <div className="columns">
        <div>
          {m && (
            <div className="panel checks">
              <h2>Issues</h2>
              {data.issues.length === 0 ? (
                <p className="muted">No open issues found by the {data.rules.length} checks.</p>
              ) : (
                <IssueGroups
                  rules={data.rules}
                  review={data}
                  source={{ recordingId: id }}
                  onChange={recording.reload}
                />
              )}
              <AcceptedIssues accepted={data.accepted} onChange={recording.reload} />
            </div>
          )}
          {data.assignment !== 'reference' && m?.bands_db && (
            <ReferenceForm onSubmit={(name, genre) => run(() => api.makeReference(id, name, genre))} />
          )}
        </div>
        <div>{m?.bands_db && <Bands detail={data} bands={m.bands_db} />}</div>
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

function Bands({ detail, bands }: { detail: Detail; bands: Record<string, number> }) {
  const reference = detail.reference
  return (
    <div className="panel">
      <h2>Spectral balance</h2>
      <p className="muted changes-note">
        Each band relative to the whole spectrum.{' '}
        {reference
          ? `Compared with the mean of ${reference.count} reference${reference.count === 1 ? '' : 's'} (${reference.genres.join(', ')}).`
          : detail.genres.length === 0
            ? 'Give the project a genre tag and add references to compare.'
            : `No references for ${detail.genres.join(', ')} yet.`}
      </p>
      <table className="compact">
        <thead>
          <tr>
            <th>Band</th>
            <th className="num">This take</th>
            {reference && <th className="num">References</th>}
            {reference && <th className="num">Difference</th>}
          </tr>
        </thead>
        <tbody>
          {BANDS.map(([key, label]) => {
            const value = bands[key] ?? null
            const ref = reference?.bands_db[key] ?? null
            return (
              <tr key={key}>
                <td>{label}</td>
                <td className="num">{formatValue(value, 'dB')}</td>
                {reference && <td className="num">{formatValue(ref, 'dB')}</td>}
                {reference && (
                  <td className="num">
                    {value !== null && ref !== null ? formatValue(value - ref, 'dB', 1, true) : '–'}
                  </td>
                )}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function ProjectPicker({
  value,
  onChange,
}: {
  value: number | null
  onChange: (projectId: number | null) => void
}) {
  const projects = useAsync(() => api.projects(), 'projects:all')
  return (
    <label className="inline-field">
      Project
      <select
        value={value ?? ''}
        onChange={(event) => onChange(event.target.value === '' ? null : Number(event.target.value))}
      >
        <option value="">Unassigned</option>
        {/* Keep the current project selectable even before the list has loaded. */}
        {!projects.data && value !== null && <option value={value}>…</option>}
        {projects.data?.map((project) => (
          <option key={project.id} value={project.id}>
            {project.name}
          </option>
        ))}
      </select>
    </label>
  )
}

function ReferenceForm({ onSubmit }: { onSubmit: (name: string, genre: string) => Promise<void> }) {
  const [name, setName] = useState('')
  const [genre, setGenre] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim() || !genre.trim()) return
    void onSubmit(name, genre)
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2>Use as reference</h2>
      <p className="muted changes-note">
        Keeps this take’s measurements as a reference for a genre and removes it from its project.
      </p>
      <div className="row">
        <input aria-label="Reference name" placeholder="Artist – Title" value={name} onChange={(e) => setName(e.target.value)} />
        <input aria-label="Genre" placeholder="Genre" value={genre} onChange={(e) => setGenre(e.target.value)} />
        <button type="submit" disabled={!name.trim() || !genre.trim()}>
          Save reference
        </button>
      </div>
    </form>
  )
}
