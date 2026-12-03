// Typed client for the backend API. Types mirror src/project_desk/api/schemas.py.

export type ProjectStatus = 'idea' | 'in_progress' | 'mixing' | 'done'
export type TagCategory = 'genre' | 'mood' | 'custom'
export type ReleaseKind = 'single' | 'ep' | 'album'
export type TrackKind = 'midi' | 'audio' | 'group' | 'return'
export type DeviceKind = 'native' | 'plugin' | 'max_for_live' | 'rack'

export const STATUSES: ProjectStatus[] = ['idea', 'in_progress', 'mixing', 'done']
export const TAG_CATEGORIES: TagCategory[] = ['genre', 'mood', 'custom']
export const RELEASE_KINDS: ReleaseKind[] = ['single', 'ep', 'album']

export interface Tag {
  id: number
  name: string
  category: TagCategory
}

export type TagDecision = 'accepted' | 'rejected'

export interface TagSuggestion {
  tag: Tag
  lift: number
  /** The most similar projects that have the tag (at most three). */
  similar: { id: number; name: string }[]
  similar_with_tag: number
  similar_count: number
  library_with_tag: number
  library_count: number
}

export interface ProjectTag extends Tag {
  source: 'manual' | 'ai_suggestion'
}

export interface ProjectSummary {
  id: number
  name: string
  folder: string
  status: ProjectStatus
  missing: boolean
  last_saved_at: string | null
  tempo_bpm: number | null
  time_signature: string | null
  track_count: number | null
  file_size_bytes: number | null
  live_version: string | null
  version_count: number
  open_note_count: number
  tags: ProjectTag[]
}

export interface Device {
  kind: DeviceKind
  name: string
  plugin_format: string | null
  enabled: boolean | null
  children: Device[]
}

export interface Clip {
  name: string
  start_beats: number
  end_beats: number
}

export interface Track {
  id: string
  kind: TrackKind
  name: string
  group_id: string | null
  enabled: boolean
  volume_db: number | null
  frozen: boolean
  devices: Device[]
  arrangement_clips: Clip[]
  session_clip_count: number
}

export interface Snapshot {
  creator: string | null
  tempo_bpm: number | null
  time_signature: { numerator: number; denominator: number } | null
  scale_root: number | null
  scale_index: number | null
  scale_name: string | null
  in_key: boolean | null
  tracks: Track[]
  main: { volume_db: number | null; devices: Device[] }
  samples: { path: string; relative_path: string | null; original_size_bytes: number | null }[]
  locators: { name: string; time_beats: number }[]
  warnings: string[]
}

export interface VersionSummary {
  id: number
  saved_at: string
  source: 'save' | 'backup'
  file_size_bytes: number
  tempo_bpm: number | null
  track_count: number
}

export interface Change {
  id: string
  kind: string
  track: string | null
  facts: Record<string, string | number | boolean | null | string[]>
}

export interface VersionChanges {
  version_id: number
  previous_version_id: number | null
  changes: Change[]
  template: string[]
}

export interface VersionDetail extends VersionSummary {
  project_id: number
  snapshot: Snapshot
}

export interface Note {
  id: number
  project_id: number
  text: string
  done: boolean
  version_id: number | null
  created_at: string
  updated_at: string
}

export interface ReleaseRef {
  id: number
  title: string
  kind: ReleaseKind
}

export interface ProjectDetail extends ProjectSummary {
  path: string
  latest_version: VersionDetail | null
  notes: Note[]
  releases: ReleaseRef[]
}

export interface Release extends ReleaseRef {
  planned_date: string | null
  created_at: string
  tracks: { position: number; project: ProjectSummary }[]
}

export interface ScanResult {
  sets: number
  created: number
  updated: number
  failed: number
  marked_missing: number
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    let detail = response.statusText
    try {
      const data: unknown = await response.json()
      if (typeof data === 'object' && data !== null && 'detail' in data) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      }
    } catch {
      // Not JSON; keep the status text.
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export interface ProjectFilter {
  q?: string
  status?: ProjectStatus
  tagId?: number
  includeMissing?: boolean
}

export type Severity = 'error' | 'warning' | 'info'

export interface Issue {
  rule: string
  severity: Severity
  message: string
  target: string | null
  target_id: string | null
  value: number | null
  threshold: number | null
  unit: string | null
  /** Audio issues: where in the take, in seconds. Empty for the whole take. */
  time_ranges: { start_s: number; end_s: number }[]
  fingerprint: string
}

export interface CheckRule {
  id: string
  severity: Severity
  title: string
  description: string
}

export type Scope = 'project' | 'all'

/** An artistic choice (ADR 0012): matching issues are taken out before anything is reported. */
export interface Suppression {
  id: number
  scope: Scope
  project_id: number | null
  project_name: string | null
  rule: string
  target_id: string | null
  target: string | null
  accepted_value: number | null
  unit: string | null
  tolerance: number
  /** The tolerance is a share of the accepted value (1 = twice as many). */
  tolerance_relative: boolean
  tolerance_is_default: boolean
  reason: string | null
  created_at: string
}

/** Issues after the artistic choices: shown, came back worse, and accepted. */
export interface Reviewed {
  issues: Issue[]
  worse: { fingerprint: string; suppression: Suppression }[]
  accepted: { issue: Issue; suppression: Suppression }[]
}

export interface ProjectIssues extends Reviewed {
  version_id: number | null
  rules: CheckRule[]
}

/** Where an issue comes from, to accept it: the project's latest save or a take. */
export type IssueSource = { projectId: number } | { recordingId: number }

/** The project's open issues: the latest save and the latest take, most severe first. */
export interface Report {
  issues: { source: 'set' | 'take'; issue: Issue; accepted_value: number | null }[]
  recording_id: number | null
  version_id: number | null
}

/** A technical fix (ADR 0013): an action from a fixed list, for open problems by id. */
export interface Recommendation {
  action: string
  label: string
  text: string
  issue_ids: string[]
  /** "Main", track names or sample names. */
  targets: string[]
}

export interface Recommendations {
  items: Recommendation[]
  problems: { id: string; source: 'set' | 'take'; issue: Issue }[]
}

export type Assignment = 'auto' | 'manual' | 'unassigned' | 'reference'
export interface Recording {
  id: number
  started_at: string
  duration_s: number
  dropped_frames: number
  source: string
  file_name: string
  project_id: number | null
  project_name: string | null
  version_id: number | null
  version_saved_at: string | null
  assignment: Assignment
  analysis_status: 'done' | 'failed'
  analysis_error: string | null
  integrated_lufs: number | null
  true_peak_dbtp: number | null
  clipped_samples: number | null
  issue_counts: Record<Severity, number>
}
export interface Measurements {
  duration_s: number
  sample_rate: number
  integrated_lufs: number | null
  short_term_max_lufs: number | null
  loudness_range_lu: number | null
  sample_peak_dbfs: number | null
  true_peak_dbtp: number | null
  clipped_samples: number
  bands_db: Record<string, number> | null
  low_end_correlation: number | null
  low_end_side_to_mid_db: number | null
  correlation: number | null
}
export interface RecordingDetail extends Recording, Reviewed {
  live_metrics: Record<string, unknown>
  measurements: Measurements | null
  genres: string[]
  reference: { genres: string[]; count: number; bands_db: Record<string, number> } | null
  rules: CheckRule[]
}
export interface Reference {
  id: number
  name: string
  genre: string
  recording_id: number | null
  created_at: string
  integrated_lufs: number | null
  bands_db: Record<string, number> | null
}
/** Same bands as src/project_desk/analysis/models.py, in order. */
export const BANDS: [string, string][] = [
  ['sub', '20–60 Hz'],
  ['bass', '60–200 Hz'],
  ['low_mid', '200–500 Hz'],
  ['mid', '500 Hz–2 kHz'],
  ['high_mid', '2–5 kHz'],
  ['air', '5–20 kHz'],
]
export const api = {
  projects(filter: ProjectFilter = {}): Promise<ProjectSummary[]> {
    const params = new URLSearchParams()
    if (filter.q) params.set('q', filter.q)
    if (filter.status) params.set('status', filter.status)
    if (filter.tagId !== undefined) params.set('tag_id', String(filter.tagId))
    if (filter.includeMissing) params.set('include_missing', 'true')
    const query = params.toString()
    return request('GET', `/projects${query ? `?${query}` : ''}`)
  },
  project: (id: number) => request<ProjectDetail>('GET', `/projects/${id}`),
  setStatus: (id: number, status: ProjectStatus) =>
    request<ProjectSummary>('PATCH', `/projects/${id}`, { status }),
  setProjectTags: (id: number, tagIds: number[]) =>
    request<ProjectSummary>('PUT', `/projects/${id}/tags`, { tag_ids: tagIds }),
  tagSuggestions: (id: number) => request<TagSuggestion[]>('GET', `/projects/${id}/tag-suggestions`),
  answerTagSuggestion: (id: number, tagId: number, decision: TagDecision) =>
    request<void>('POST', `/projects/${id}/tag-suggestions/${tagId}`, { decision }),
  versions: (id: number) => request<VersionSummary[]>('GET', `/projects/${id}/versions`),
  changes: (versionId: number) => request<VersionChanges>('GET', `/versions/${versionId}/changes`),
  issues: (projectId: number) => request<ProjectIssues>('GET', `/projects/${projectId}/issues`),
  addNote: (projectId: number, text: string) =>
    request<Note>('POST', `/projects/${projectId}/notes`, { text }),
  updateNote: (id: number, changes: { text?: string; done?: boolean }) =>
    request<Note>('PATCH', `/notes/${id}`, changes),
  deleteNote: (id: number) => request<void>('DELETE', `/notes/${id}`),
  tags: () => request<Tag[]>('GET', '/tags'),
  createTag: (name: string, category: TagCategory) =>
    request<Tag>('POST', '/tags', { name, category }),
  releases: () => request<Release[]>('GET', '/releases'),
  createRelease: (title: string, kind: ReleaseKind, plannedDate: string | null) =>
    request<Release>('POST', '/releases', { title, kind, planned_date: plannedDate }),
  updateRelease: (
    id: number,
    changes: { title?: string; kind?: ReleaseKind; planned_date?: string | null },
  ) => request<Release>('PATCH', `/releases/${id}`, changes),
  setReleaseTracks: (id: number, projectIds: number[]) =>
    request<Release>('PUT', `/releases/${id}/tracks`, { project_ids: projectIds }),
  deleteRelease: (id: number) => request<void>('DELETE', `/releases/${id}`),
  scan: () => request<ScanResult>('POST', '/scan'),
  recordings: (filter: { projectId?: number; assignment?: Assignment } = {}) => {
    const params = new URLSearchParams()
    if (filter.projectId !== undefined) params.set('project_id', String(filter.projectId))
    if (filter.assignment) params.set('assignment', filter.assignment)
    const query = params.toString()
    return request<Recording[]>('GET', `/recordings${query ? `?${query}` : ''}`)
  },
  recording: (id: number) => request<RecordingDetail>('GET', `/recordings/${id}`),
  assignRecording: (id: number, projectId: number | null) =>
    request<RecordingDetail>('PATCH', `/recordings/${id}`, { project_id: projectId }),
  makeReference: (id: number, name: string, genre: string) =>
    request<Reference>('POST', `/recordings/${id}/reference`, { name, genre }),
  references: () => request<Reference[]>('GET', '/references'),
  deleteReference: (id: number) => request<void>('DELETE', `/references/${id}`),
  suppressions: (projectId?: number) =>
    request<Suppression[]>('GET', `/suppressions${projectId === undefined ? '' : `?project_id=${projectId}`}`),
  accept: (source: IssueSource, fingerprint: string, scope: Scope, reason: string) =>
    request<Suppression>('POST', '/suppressions', {
      ...('projectId' in source ? { project_id: source.projectId } : { recording_id: source.recordingId }),
      fingerprint,
      scope,
      reason: reason.trim() || null,
    }),
  updateSuppression: (id: number, changes: { reason?: string | null; tolerance?: number | null }) =>
    request<Suppression>('PATCH', `/suppressions/${id}`, changes),
  deleteSuppression: (id: number) => request<void>('DELETE', `/suppressions/${id}`),
  report: (projectId: number) => request<Report>('GET', `/projects/${projectId}/report`),
  recommendations: (projectId: number) =>
    request<Recommendations>('GET', `/projects/${projectId}/recommendations`),
}
