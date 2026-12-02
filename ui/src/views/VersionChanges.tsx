import { useState } from 'react'
import { api, MAX_CHANGES_FOR_AI, MIN_CHANGES_FOR_AI, type VersionChanges as Changes } from '../api'
import { ErrorText, Loading } from '../components/Status'
import { useAsync } from '../useAsync'

/** What changed in one version: the AI summary when there is one, otherwise the plain list. */
export function VersionChanges({ versionId, onSummarized }: { versionId: number; onSummarized: () => void }) {
  const state = useAsync(() => api.changes(versionId), `changes:${versionId}`)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [result, setResult] = useState<Changes>()
  const data = result ?? state.data

  async function summarize() {
    setBusy(true)
    setError(undefined)
    try {
      setResult(await api.summarize(versionId))
      onSummarized()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setBusy(false)
    }
  }

  if (!data) return <Loading state={state} />
  if (data.previous_version_id === null) {
    return <p className="muted changes-note">First version in the history.</p>
  }

  const canSummarize =
    data.llm_enabled &&
    data.summary === null &&
    data.changes.length >= MIN_CHANGES_FOR_AI &&
    data.changes.length <= MAX_CHANGES_FOR_AI

  return (
    <div className="changes">
      {data.summary ? (
        <div className="ai-summary">
          <p className="ai-headline">
            <span className="badge" title={`Written on this Mac by ${data.summary.model} from the change list`}>
              AI
            </span>{' '}
            {data.summary.headline}
          </p>
          <ul>
            {data.summary.points.map((point, index) => (
              <li key={index}>{point.text}</li>
            ))}
          </ul>
          <details>
            <summary className="muted">All {data.changes.length} changes</summary>
            <ul className="template">
              {data.template.map((line, index) => (
                <li key={index}>{line}</li>
              ))}
            </ul>
          </details>
        </div>
      ) : (
        <ul className="template">
          {data.template.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      )}
      {canSummarize && (
        <button type="button" className="secondary" disabled={busy} onClick={() => void summarize()}>
          {busy ? 'Summarizing…' : 'Summarize with AI'}
        </button>
      )}
      {result && result.summary === null && result.reasons.length > 0 && (
        <p className="muted changes-note">No AI summary: {result.reasons.join('; ')}</p>
      )}
      <ErrorText error={error} />
    </div>
  )
}
