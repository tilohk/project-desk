import { api } from '../api'
import { Loading } from '../components/Status'
import { useAsync } from '../useAsync'

/** What changed in one version, as grouped sentences written by the backend. */
export function VersionChanges({ versionId }: { versionId: number }) {
  const state = useAsync(() => api.changes(versionId), `changes:${versionId}`)
  const data = state.data

  if (!data) return <Loading state={state} />
  if (data.previous_version_id === null) {
    return <p className="muted changes-note">First version in the history.</p>
  }

  return (
    <div className="changes">
      <ul className="template">
        {data.template.map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </div>
  )
}
