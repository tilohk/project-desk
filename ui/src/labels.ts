import type { Severity } from './api'

export const SEVERITY_LABELS: Record<Severity, [string, string]> = {
  error: ['error', 'errors'],
  warning: ['warning', 'warnings'],
  info: ['note', 'notes'],
}

export function count(n: number, severity: Severity) {
  const [one, many] = SEVERITY_LABELS[severity]
  return `${n} ${n === 1 ? one : many}`
}
