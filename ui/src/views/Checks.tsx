import { api, type CheckRule, type Issue } from '../api'
import { Loading } from '../components/Status'
import { formatClock } from '../format'
import { count, SEVERITY_LABELS } from '../labels'
import { useAsync } from '../useAsync'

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
          <IssueGroups rules={rules} issues={issues} />
        </>
      )}
    </div>
  )
}

/** Issues grouped by rule, in rule order. Errors and warnings open, notes collapsed. */
export function IssueGroups({ rules, issues }: { rules: CheckRule[]; issues: Issue[] }) {
  return rules
    .map((rule) => ({ rule, issues: issues.filter((issue) => issue.rule === rule.id) }))
    .filter((group) => group.issues.length > 0)
    .map((group) => <IssueGroup key={group.rule.id} rule={group.rule} issues={group.issues} />)
}

const MAX_RANGES = 8

function TimeRanges({ ranges }: { ranges: Issue['time_ranges'] }) {
  if (ranges.length === 0) return null
  const shown = ranges.slice(0, MAX_RANGES).map((r) =>
    r.end_s - r.start_s < 1 ? formatClock(r.start_s) : `${formatClock(r.start_s)}–${formatClock(r.end_s)}`,
  )
  const more = ranges.length > MAX_RANGES ? ` and ${ranges.length - MAX_RANGES} more` : ''
  return <div className="muted time-ranges">At {shown.join(', ')}{more}</div>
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
          <li key={issue.fingerprint}>
            {issue.message}
            <TimeRanges ranges={issue.time_ranges} />
          </li>
        ))}
      </ul>
    </details>
  )
}
