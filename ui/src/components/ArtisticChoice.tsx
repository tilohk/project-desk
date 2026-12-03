import { useState, type FormEvent } from 'react'
import { api, type Issue, type IssueSource, type Reviewed, type Scope, type Suppression } from '../api'
import { formatValue } from '../format'
import { ErrorText } from './Status'

function message(reason: unknown) {
  return reason instanceof Error ? reason.message : String(reason)
}

function amount(value: number | null, unit: string | null) {
  if (value === null) return '–'
  return formatValue(value, unit ?? '', Number.isInteger(value) ? 0 : 2)
}

/** When an accepted issue comes back, in words. */
function comesBack(s: Suppression) {
  if (s.tolerance_relative) return `comes back above ${Math.round((1 + s.tolerance) * 100) / 100}× that`
  return `comes back when more than ${amount(s.tolerance, s.unit)} worse`
}

/** "Artistic choice": accept one issue, with an optional reason and a scope. */
export function AcceptIssue({
  source,
  issue,
  onDone,
}: {
  source: IssueSource
  issue: Issue
  onDone: () => void
}) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [scope, setScope] = useState<Scope>('project')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(undefined)
    try {
      await api.accept(source, issue.fingerprint, scope, reason)
      setOpen(false)
      setReason('')
      onDone()
    } catch (reason) {
      setError(message(reason))
    } finally {
      setBusy(false)
    }
  }

  if (!open) {
    return (
      <button type="button" className="link" onClick={() => setOpen(true)}>
        Artistic choice
      </button>
    )
  }
  return (
    <form className="accept-form" onSubmit={(event) => void submit(event)}>
      <input
        aria-label="Reason"
        placeholder="Reason (optional), e.g. intended clipping on the drop"
        maxLength={500}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
      <select aria-label="Scope" value={scope} onChange={(event) => setScope(event.target.value as Scope)}>
        <option value="project">This project</option>
        <option value="all">All projects</option>
      </select>
      <button type="submit" disabled={busy}>
        Accept
      </button>
      <button type="button" className="link" onClick={() => setOpen(false)}>
        Cancel
      </button>
      <ErrorText error={error} />
    </form>
  )
}

/** Shown on an issue that came back: clearly worse than the value I accepted. */
export function WorseNote({ suppression }: { suppression: Suppression }) {
  return (
    <div className="severity-warning worse-note">
      Worse than what you accepted ({amount(suppression.accepted_value, suppression.unit)}
      {suppression.reason ? `: ${suppression.reason}` : ''})
    </div>
  )
}

/** The collapsed list of issues accepted as artistic choices, where each rule can be undone. */
export function AcceptedIssues({ accepted, onChange }: { accepted: Reviewed['accepted']; onChange: () => void }) {
  const [error, setError] = useState<string>()

  async function run(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      onChange()
    } catch (reason) {
      setError(message(reason))
    }
  }

  if (accepted.length === 0) return null
  return (
    <details className="accepted">
      <summary>
        Accepted as artistic choices <span className="muted">({accepted.length})</span>
      </summary>
      <ErrorText error={error} />
      <ul>
        {accepted.map(({ issue, suppression }) => (
          <li key={`${issue.fingerprint}:${suppression.id}`}>
            {issue.message}
            <div className="muted">
              {suppression.reason ? `“${suppression.reason}” · ` : ''}
              {suppression.scope === 'all' ? 'all projects' : 'this project'}
              {suppression.accepted_value !== null &&
                ` · accepted at ${amount(suppression.accepted_value, suppression.unit)}, ${comesBack(suppression)}`}{' '}
              <ToleranceEditor suppression={suppression} onSave={(value) => run(() => api.updateSuppression(suppression.id, { tolerance: value }))} />{' '}
              <button type="button" className="link danger" onClick={() => void run(() => api.deleteSuppression(suppression.id))}>
                Undo
              </button>
            </div>
          </li>
        ))}
      </ul>
    </details>
  )
}

function ToleranceEditor({
  suppression,
  onSave,
}: {
  suppression: Suppression
  onSave: (value: number | null) => Promise<void>
}) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState(String(suppression.tolerance))
  if (suppression.accepted_value === null) return null
  if (!editing) {
    return (
      <button type="button" className="link" onClick={() => setEditing(true)}>
        Tolerance
      </button>
    )
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const number = Number(value)
    if (value.trim() === '' || !Number.isFinite(number) || number < 0) return
    void onSave(number).then(() => setEditing(false))
  }

  return (
    <form className="inline-form" onSubmit={submit}>
      <input
        aria-label="Tolerance"
        type="number"
        min="0"
        step="any"
        value={value}
        onChange={(event) => setValue(event.target.value)}
      />
      <span className="muted">{suppression.tolerance_relative ? '(1 = twice as many)' : suppression.unit}</span>
      <button type="submit">Save</button>
      {!suppression.tolerance_is_default && (
        <button type="button" className="link" onClick={() => void onSave(null).then(() => setEditing(false))}>
          Default
        </button>
      )}
    </form>
  )
}
