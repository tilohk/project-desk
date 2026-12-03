import { useState } from 'react'
import { api, type Report as ReportData } from '../api'
import { AcceptIssue } from '../components/ArtisticChoice'
import { ErrorText, Loading } from '../components/Status'
import { formatDate } from '../format'
import { SEVERITY_LABELS } from '../labels'
import { links } from '../router'
import { useAsync } from '../useAsync'

/**
 * The report on the project's open issues: the latest save and the latest take. Issues accepted
 * as artistic choices are never in it. The local model's text is shown only when it passed every
 * check in code; otherwise the issues are listed as they are.
 */
export function Report({ projectId, onChange }: { projectId: number; onChange: () => void }) {
  const state = useAsync(() => api.report(projectId), `report:${projectId}`)
  const [written, setWritten] = useState<ReportData>()
  const [writing, setWriting] = useState(false)
  const [error, setError] = useState<string>()

  async function write() {
    setWriting(true)
    setError(undefined)
    try {
      setWritten(await api.writeReport(projectId))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setWriting(false)
    }
  }

  // The answer to "Write", including why the model's text was rejected. The page remounts this
  // panel when an artistic choice changes the facts.
  const data = written ?? state.data
  if (!data) return <Loading state={state} />

  return (
    <div className="panel report">
      <header className="panel-header">
        <h2>Report</h2>
        {data.can_write && (
          <button type="button" onClick={() => void write()} disabled={writing}>
            {writing ? 'Writing… (up to a minute)' : data.source === 'llm' ? 'Write again' : 'Write with local model'}
          </button>
        )}
      </header>
      <ErrorText error={error} />
      {data.issues.length === 0 ? (
        <p className="muted">No open issues in the latest save or the latest take.</p>
      ) : data.source === 'llm' ? (
        <LlmReport data={data} />
      ) : (
        <PlainReport data={data} projectId={projectId} onChange={onChange} />
      )}
    </div>
  )
}

function LlmReport({ data }: { data: ReportData }) {
  const byId = new Map(data.issues.map((i) => [i.id, i]))
  return (
    <>
      <p className="muted changes-note">
        Written by {data.model} on this machine{data.written_at ? `, ${formatDate(data.written_at)}` : ''}. Every
        number and reference was checked against the measurements.
      </p>
      <ol className="report-items">
        {data.items.map((item, index) => (
          <li key={index}>
            {item.text}
            <details className="muted">
              <summary>Based on</summary>
              <ul>
                {item.issue_ids.map((id) => (
                  <li key={id}>{byId.get(id)?.issue.message ?? id}</li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ol>
    </>
  )
}

const REASON_LABELS: Record<string, string> = {
  'not written yet': 'Not written by the model yet.',
}

function PlainReport({
  data,
  projectId,
  onChange,
}: {
  data: ReportData
  projectId: number
  onChange: () => void
}) {
  const byId = new Map(data.issues.map((i) => [i.id, i]))
  const reasons = data.reasons.map((r) => REASON_LABELS[r] ?? r)
  return (
    <>
      {reasons.length > 0 && (
        <p className="muted changes-note">
          {data.reasons[0] === 'not written yet' ? reasons[0] : `The model’s text is not shown: ${reasons.join('; ')}.`}
        </p>
      )}
      <div className="table-wrap">
        <table className="compact">
          <thead>
            <tr>
              <th>Issue</th>
              <th>From</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {data.items.map((item) =>
              item.issue_ids.map((id) => {
                const entry = byId.get(id)
                if (!entry) return null
                const source =
                  entry.source === 'take' && data.recording_id !== null
                    ? { recordingId: data.recording_id }
                    : { projectId }
                return (
                  <tr key={id}>
                    <td>
                      <span className={`severity severity-${entry.issue.severity}`}>
                        {SEVERITY_LABELS[entry.issue.severity][0]}
                      </span>{' '}
                      {item.text}
                    </td>
                    <td>
                      {entry.source === 'take' && data.recording_id !== null ? (
                        <a href={links.recording(data.recording_id)}>latest take</a>
                      ) : (
                        'latest save'
                      )}
                    </td>
                    <td>
                      <AcceptIssue source={source} issue={entry.issue} onDone={onChange} />
                    </td>
                  </tr>
                )
              }),
            )}
          </tbody>
        </table>
      </div>
    </>
  )
}
