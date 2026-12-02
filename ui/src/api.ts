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
  summary_headline: string | null
}

export interface Change {
  id: string
  kind: string
  track: string | null
  facts: Record<string, string | number | boolean | null | string[]>
}

export interface SummaryPoint {
  text: string
  change_ids: string[]
}

export interface VersionChanges {
  version_id: number
  previous_version_id: number | null
  changes: Change[]
  template: string[]
  summary: { headline: string; points: SummaryPoint[]; model: string; created_at: string } | null
  reasons: string[]
  llm_enabled: boolean
}

export interface LlmUsage {
  enabled: boolean
  model: string
  runs_today: number
  accepted_today: number
}

/** The AI summarizes diffs in this range; outside it the grouped sentences are used
 * (mirrors MIN_CHANGES_FOR_LLM and MAX_CHANGES_FOR_LLM). */
export const MIN_CHANGES_FOR_AI = 4
export const MAX_CHANGES_FOR_AI = 10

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
  versions: (id: number) => request<VersionSummary[]>('GET', `/projects/${id}/versions`),
  changes: (versionId: number) => request<VersionChanges>('GET', `/versions/${versionId}/changes`),
  summarize: (versionId: number) =>
    request<VersionChanges>('POST', `/versions/${versionId}/summary`),
  llmUsage: () => request<LlmUsage>('GET', '/llm/usage'),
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
}
