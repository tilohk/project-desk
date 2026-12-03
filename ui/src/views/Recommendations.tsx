import { useState } from 'react'
import { api, type Recommendations as Data } from '../api'
import { ErrorText, Loading } from '../components/Status'
import { formatDate } from '../format'
import { useAsync } from '../useAsync'

const REASON_LABELS: Record<string, string> = {
  'not asked yet': 'Fixes written in code, one per problem.',
}

/**
 * Technical fixes for the open problems (ADR 0013): the baseline written in code, or the local
 * model's recommendations once they passed every check in code.
 */
export function Recommendations({ projectId }: { projectId: number }) {
  const state = useAsync(() => api.recommendations(projectId), `recommendations:${projectId}`)
  const [asked, setAsked] = useState<Data>()
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState<string>()

  async function ask() {
    setAsking(true)
    setError(undefined)
    try {
      setAsked(await api.askForRecommendations(projectId))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setAsking(false)
    }
  }

  // The page remounts this panel when an artistic choice changes the problems.
  const data = asked ?? state.data
  if (!data) return <Loading state={state} />
  if (data.problems.length === 0) return null

  const byId = new Map(data.problems.map((p) => [p.id, p.issue]))
  const note =
    data.source === 'llm'
      ? `Recommended by ${data.model} on this machine${data.written_at ? `, ${formatDate(data.written_at)}` : ''}. Every action, target and number was checked against the facts.`
      : data.reasons[0] === 'not asked yet'
        ? REASON_LABELS['not asked yet']
        : `The model’s recommendations are not shown: ${data.reasons.join('; ')}.`

  return (
    <div className="panel recommendations">
      <header className="panel-header">
        <h2>Recommendations</h2>
        {data.can_ask && (
          <button type="button" onClick={() => void ask()} disabled={asking}>
            {asking
              ? 'Asking… (up to a few minutes)'
              : data.source === 'llm'
                ? 'Ask again'
                : 'Ask the local model'}
          </button>
        )}
      </header>
      <ErrorText error={error} />
      <p className="muted changes-note">{note}</p>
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
