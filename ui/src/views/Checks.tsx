import { api, type CheckRule, type Issue, type IssueSource, type Reviewed } from '../api'
import { AcceptedIssues, AcceptIssue, WorseNote } from '../components/ArtisticChoice'
import { Loading } from '../components/Status'
import { formatClock } from '../format'
import { count, SEVERITY_LABELS } from '../labels'
import { useAsync } from '../useAsync'

/** Technical checks on the latest version, grouped by rule. Notes start collapsed. */
export function Checks({
  projectId,
  status,
  refresh = 0,
  onChange,
}: {
  projectId: number
  status: string
  /** Bumped by the page when an artistic choice changes, so every panel reloads. */
  refresh?: number
  onChange?: () => void
}) {
  // The status is part of the key: some rules only apply to projects in mixing or done.
  const state = useAsync(() => api.issues(projectId), `issues:${projectId}:${status}:${refresh}`)
  if (!state.data) return <Loading state={state} />
  const { issues, rules } = state.data
  const changed = onChange ?? state.reload

  const totals = (['error', 'warning', 'info'] as const)
    .map((severity) => [severity, issues.filter((i) => i.severity === severity).length] as const)
    .filter(([, n]) => n > 0)

  return (
    <div className="panel checks">
      <h2>Checks</h2>
      {issues.length === 0 ? (
        <p className="muted">No open issues found by the {rules.length} checks.</p>
      ) : (
        <>
          <p className="muted changes-note">
            {totals.map(([severity, n]) => count(n, severity)).join(' · ')} in the latest save
          </p>
          <IssueGroups rules={rules} review={state.data} source={{ projectId }} onChange={changed} />
        </>
      )}
      <AcceptedIssues accepted={state.data.accepted} onChange={changed} />
    </div>
  )
}

/**
 * Issues grouped by rule, in rule order. Errors and warnings open, notes collapsed. With a
 * source, each issue can be accepted as an artistic choice.
 */
export function IssueGroups({
  rules,
  review,
  source,
  onChange,
}: {
  rules: CheckRule[]
  review: Pick<Reviewed, 'issues' | 'worse'>
  source?: IssueSource
  onChange?: () => void
}) {
  return rules
    .map((rule) => ({ rule, issues: review.issues.filter((issue) => issue.rule === rule.id) }))
    .filter((group) => group.issues.length > 0)
    .map((group) => (
      <IssueGroup
        key={group.rule.id}
        rule={group.rule}
        issues={group.issues}
        worse={review.worse}
        source={source}
        onChange={onChange}
      />
    ))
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

function IssueGroup({
  rule,
  issues,
  worse,
  source,
  onChange,
}: {
  rule: CheckRule
  issues: Issue[]
  worse: Reviewed['worse']
  source?: IssueSource
  onChange?: () => void
}) {
  return (
    <details className="issue-group" open={rule.severity !== 'info'}>
      <summary>
        <span className={`severity severity-${rule.severity}`}>{SEVERITY_LABELS[rule.severity][0]}</span>{' '}
        {rule.title} <span className="muted">({issues.length})</span>
      </summary>
      <p className="muted changes-note">{rule.description}</p>
      <ul>
        {issues.map((issue) => {
          const came = worse.find((w) => w.fingerprint === issue.fingerprint)
          return (
            <li key={issue.fingerprint}>
              {issue.message}{' '}
              {source && onChange && <AcceptIssue source={source} issue={issue} onDone={onChange} />}
              {came && <WorseNote suppression={came.suppression} />}
              <TimeRanges ranges={issue.time_ranges} />
            </li>
          )
        })}
      </ul>
    </details>
  )
}
