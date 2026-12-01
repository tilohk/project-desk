import type { Tag } from '../api'

export function TagChip({ tag, onRemove }: { tag: Tag; onRemove?: () => void }) {
  return (
    <span className={`chip chip-${tag.category}`}>
      {tag.name}
      {onRemove && (
        <button type="button" className="chip-remove" onClick={onRemove} aria-label={`Remove ${tag.name}`}>
          ×
        </button>
      )}
    </span>
  )
}
