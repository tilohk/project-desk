import { api, type TagDecision } from '../api'
import { ErrorText } from '../components/Status'
import { tagSuggestionReason } from '../format'
import { useAsync } from '../useAsync'

/**
 * Tags used on similar projects, worked out in code from my own tags (ADR 0014). Accepting one
 * tags the project; rejecting one hides it for this project. `refresh` changes when the
 * project's tags change, so the list follows tags added or removed by hand too.
 */
export function TagSuggestions({
  projectId,
  refresh,
  onAnswer,
}: {
  projectId: number
  refresh: string
  onAnswer: (tagId: number, decision: TagDecision) => Promise<void>
}) {
  const suggestions = useAsync(() => api.tagSuggestions(projectId), `tag-suggestions:${projectId}:${refresh}`)
  async function answer(tagId: number, decision: TagDecision) {
    await onAnswer(tagId, decision)
    suggestions.reload() // a rejection leaves the tags as they were, so reload here
  }

  if (suggestions.error) return <ErrorText error={suggestions.error} />
  if (!suggestions.data || suggestions.data.length === 0) return null
  return (
    <div className="suggestions">
      <h3>Suggested from similar projects</h3>
      <ul className="plain">
        {suggestions.data.map((s) => (
          <li key={s.tag.id} className="suggestion">
            <span className={`chip chip-${s.tag.category}`}>{s.tag.name}</span>
            <button type="button" onClick={() => void answer(s.tag.id, 'accepted')}>
              Add
            </button>
            <button type="button" className="link" onClick={() => void answer(s.tag.id, 'rejected')}>
              Not this
            </button>
            <span className="muted suggestion-reason">{tagSuggestionReason(s)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
