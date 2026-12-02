import { api, type CheckRule, type Issue, type Severity } from '../api'
import { Loading } from '../components/Status'
import { useAsync } from '../useAsync'

const SEVERITY_LABELS: Record<Severity, [string, string]> = {
  error: ['error', 'errors'],
  warning: ['warning', 'warnings'],
  info: ['note', 'notes'],
}

function count(n: number, severity: Severity) {
  const [one, many] = SEVERITY_LABELS[severity]
  return `${n} ${n === 1 ? one : many}`
}

/** Technical checks on the latest version, grouped by rule. Notes start collapsed. */
export function Checks({ projectId, status }: { projectId: number; status: string }) {
  // The status is part of the key: some rules only apply to projects in mixing or done.
  const state = useAsync(() => api.issues(projectId), `issues:${projectId}:${status}`)
  if (!state.data) return <Loading state={state} />
  const { issues, rules } = state.data

  const groups = rules
    .map((rule) => ({ rule, issues: issues.filter((issue) => issue.rule === rule.id) }))
    .filter((group) => group.issues.length > 0)
  const totals = (['error', 'warning', 'info'] as const)
    .map((severity) => [severity, issues.filter((i) => i.severity === severity).length] as const)
    .filter(([, n]) => n > 0)

  return (
    <div className="panel checks">
      <h2>Checks</h2>
      {groups.length === 0 ? (
        <p className="muted">No issues found by the {rules.length} checks.</p>
      ) : (
        <>
          <p className="muted changes-note">
            {totals.map(([severity, n]) => count(n, severity)).join(' · ')} in the latest save
          </p>
          {groups.map((group) => (
            <IssueGroup key={group.rule.id} rule={group.rule} issues={group.issues} />
          ))}
        </>
      )}
    </div>
  )
}

function IssueGroup({ rule, issues }: { rule: CheckRule; issues: Issue[] }) {
  return (
    <details className="issue-group" open={rule.severity !== 'info'}>
      <summary>
        <span className={`severity severity-${rule.severity}`}>{SEVERITY_LABELS[rule.severity][0]}</span>{' '}
        {rule.title} <span className="muted">({issues.length})</span>
      </summary>
      <p className="muted changes-note">{rule.description}</p>
      <ul>
        {issues.map((issue) => (
          <li key={issue.fingerprint}>{issue.message}</li>
        ))}
      </ul>
    </details>
  )
}
