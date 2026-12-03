import { api } from '../api'
import { Loading } from '../components/Status'
import { useAsync } from '../useAsync'

/**
 * Technical fixes for the open problems, written in code (ADR 0013): each from a fixed list of
 * actions, on the tracks whose role and devices make them the likely source.
 */
export function Recommendations({ projectId }: { projectId: number }) {
  // The page remounts this panel when an artistic choice changes the problems.
  const state = useAsync(() => api.recommendations(projectId), `recommendations:${projectId}`)
  const data = state.data
  if (!data) return <Loading state={state} />
  if (data.problems.length === 0) return null

  const byId = new Map(data.problems.map((p) => [p.id, p.issue]))
  return (
    <div className="panel recommendations">
      <h2>Recommendations</h2>
      <p className="muted changes-note">
        Technical fixes for the open problems, from a fixed list of actions. Only the main output
        is measured: tracks are picked by their role and devices.
      </p>
      <ol className="recommendation-items">
        {data.items.map((item, index) => (
          <li key={index}>
            <strong>{item.label}</strong>
            {item.targets.length > 0 && <span className="muted"> · {item.targets.join(', ')}</span>}
            <div>{item.text}</div>
            <details className="muted">
              <summary>Fixes</summary>
              <ul>
                {item.issue_ids.map((id) => (
                  <li key={id}>{byId.get(id)?.message ?? id}</li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ol>
    </div>
  )
}
