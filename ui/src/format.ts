// Shared with the backend so both show the same names (src/project_desk/als/device_names.py).
import deviceNames from '../../src/project_desk/als/device_names.json'
import type { TagSuggestion } from './api'

const DEVICE_NAMES: Record<string, string> = deviceNames

/** Ableton's display name for an internal device type, e.g. Eq8 -> EQ Eight. */
export function deviceLabel(name: string, kind: string): string {
  if (kind !== 'native' && kind !== 'rack') return name
  return DEVICE_NAMES[name] ?? name
}

const PITCH_CLASSES = ['C', 'C♯', 'D', 'E♭', 'E', 'F', 'F♯', 'G', 'A♭', 'A', 'B♭', 'B']

export const STATUS_LABELS = {
  idea: 'Idea',
  in_progress: 'In progress',
  mixing: 'Mixing',
  done: 'Done',
} as const

export function formatDate(iso: string | null): string {
  if (iso === null) return '–'
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatRelative(iso: string | null, now: Date = new Date()): string {
  if (iso === null) return '–'
  const seconds = Math.round((new Date(iso).getTime() - now.getTime()) / 1000)
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ['year', 31_536_000],
    ['month', 2_592_000],
    ['week', 604_800],
    ['day', 86_400],
    ['hour', 3_600],
    ['minute', 60],
  ]
  const format = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return format.format(Math.round(seconds / size), unit)
  }
  return 'just now'
}

export function formatBytes(bytes: number | null): string {
  if (bytes === null) return '–'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`
}

export function formatTempo(bpm: number | null): string {
  if (bpm === null) return '–'
  return `${Number.isInteger(bpm) ? bpm : bpm.toFixed(2)} BPM`
}

export function formatDb(db: number | null): string {
  if (db === null) return '−∞ dB'
  if (db === 0) return '0 dB'
  return `${db > 0 ? '+' : '−'}${Math.abs(db).toFixed(1)} dB`
}

/** Length of an arrangement in m:ss from beats and tempo. */
export function formatLength(beats: number, bpm: number | null): string {
  if (bpm === null || beats <= 0) return '–'
  const total = Math.round((beats * 60) / bpm)
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

/** Older sets store a scale name; newer sets store an index that isn't mapped yet. */
export function formatScale(root: number | null, name: string | null, index: number | null): string {
  if (root === null) return '–'
  const note = PITCH_CLASSES[root] ?? '?'
  if (name !== null) return `${note} ${name}`
  if (index !== null) return `${note} (scale ${index})`
  return note
}

/** Seconds as m:ss. */
export function formatClock(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

/** A measured number with its unit, a real minus sign, and – for "not measurable". */
export function formatValue(value: number | null, unit: string, digits = 1, signed = false): string {
  if (value === null) return '–'
  const sign = value < 0 ? '−' : signed && value > 0 ? '+' : ''
  return `${sign}${Math.abs(value).toFixed(digits)}${unit ? ` ${unit}` : ''}`
}

/** "On 6 of the 10 most similar projects (a, b, c); 19 of 44 tagged projects overall." */
export function tagSuggestionReason(s: TagSuggestion): string {
  const names = s.similar.map((p) => p.name).join(', ')
  const more = s.similar_with_tag > s.similar.length ? ', …' : ''
  return (
    `On ${s.similar_with_tag} of the ${s.similar_count} most similar projects (${names}${more}); ` +
    `${s.library_with_tag} of ${s.library_count} tagged projects overall.`
  )
}
