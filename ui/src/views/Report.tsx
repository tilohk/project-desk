import { api, type Report as ReportData } from '../api'
import { AcceptIssue } from '../components/ArtisticChoice'
import { Loading } from '../components/Status'
import { formatValue } from '../format'
import { SEVERITY_LABELS } from '../labels'
import { links } from '../router'
import { useAsync } from '../useAsync'

/**
 * The report on the project's open issues: the latest save and the latest take in one list, most
 * severe first. Issues accepted as artistic choices are never in it.
 */
export function Report({ projectId, onChange }: { projectId: number; onChange: () => void }) {
  const state = useAsync(() => api.report(projectId), `report:${projectId}`)
  if (!state.data) return <Loading state={state} />
  return (
    <div className="panel report">
      <h2>Report</h2>
      {state.data.issues.length === 0 ? (
        <p className="muted">No open issues in the latest save or the latest take.</p>
      ) : (
        <ReportTable data={state.data} projectId={projectId} onChange={onChange} />
      )}
    </div>
  )
}

function accepted(value: number, unit: string | null) {
  return formatValue(value, unit ?? '', Number.isInteger(value) ? 0 : 2)
}

function ReportTable({ data, projectId, onChange }: { data: ReportData; projectId: number; onChange: () => void }) {
  const recordingId = data.recording_id
  return (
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
          {data.issues.map(({ source, issue, accepted_value }) => {
            const take = source === 'take' && recordingId !== null ? recordingId : null
            return (
              <tr key={`${source}:${issue.fingerprint}`}>
                <td>
                  <span className={`severity severity-${issue.severity}`}>{SEVERITY_LABELS[issue.severity][0]}</span>{' '}
                  {issue.message}
                  {accepted_value !== null && (
                    <div className="severity-warning worse-note">
                      Worse than what you accepted ({accepted(accepted_value, issue.unit)})
                    </div>
                  )}
                </td>
                <td>{take !== null ? <a href={links.recording(take)}>latest take</a> : 'latest save'}</td>
                <td>
                  <AcceptIssue
                    source={take !== null ? { recordingId: take } : { projectId }}
                    issue={issue}
                    onDone={onChange}
                  />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
