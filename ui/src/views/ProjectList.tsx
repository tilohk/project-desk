import { useState } from 'react'
import { api, STATUSES, type ProjectStatus } from '../api'
import { Loading } from '../components/Status'
import { TagChip } from '../components/TagChip'
import { formatBytes, formatRelative, formatTempo, STATUS_LABELS } from '../format'
import { links } from '../router'
import { useAsync } from '../useAsync'

export function ProjectList() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState<ProjectStatus | ''>('')
  const [tagId, setTagId] = useState<number | ''>('')
  const [includeMissing, setIncludeMissing] = useState(false)

  const tags = useAsync(() => api.tags(), 'tags')
  const projects = useAsync(
    () =>
      api.projects({
        q: q.trim() || undefined,
        status: status || undefined,
        tagId: tagId === '' ? undefined : tagId,
        includeMissing,
      }),
    JSON.stringify([q, status, tagId, includeMissing]),
  )

  return (
    <section>
      <header className="page-header">
        <h1>Projects</h1>
        {projects.data && <span className="muted">{projects.data.length} sets</span>}
      </header>

      <div className="filters" role="search">
        <input
          type="search"
          placeholder="Search name or folder"
          aria-label="Search projects"
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <select
          aria-label="Filter by status"
          value={status}
          onChange={(event) => setStatus(event.target.value as ProjectStatus | '')}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABELS[s]}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by tag"
          value={tagId}
          onChange={(event) => setTagId(event.target.value === '' ? '' : Number(event.target.value))}
        >
          <option value="">All tags</option>
          {tags.data?.map((tag) => (
            <option key={tag.id} value={tag.id}>
              {tag.category}: {tag.name}
            </option>
          ))}
        </select>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={includeMissing}
            onChange={(event) => setIncludeMissing(event.target.checked)}
          />
          Show missing
        </label>
      </div>

      <Loading state={projects} />
      {projects.data && projects.data.length === 0 && (
        <p className="message muted">No projects match. Check the folders in your settings.</p>
      )}
      {projects.data && projects.data.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th>Last saved</th>
                <th className="num">Tempo</th>
                <th className="num">Tracks</th>
                <th className="num">Versions</th>
                <th className="num">Size</th>
                <th>Tags</th>
              </tr>
            </thead>
            <tbody>
              {projects.data.map((project) => (
                <tr key={project.id} className={project.missing ? 'is-missing' : undefined}>
                  <td>
                    <a href={links.project(project.id)} className="project-link">
                      {project.name}
                    </a>
                    <div className="sub">{project.folder.split('/').pop()}</div>
                  </td>
                  <td>
                    <span className={`status status-${project.status}`}>
                      {STATUS_LABELS[project.status]}
                    </span>
                    {project.missing && <span className="status status-missing">Missing</span>}
                  </td>
                  <td title={project.last_saved_at ?? undefined}>
                    {formatRelative(project.last_saved_at)}
                  </td>
                  <td className="num">{formatTempo(project.tempo_bpm)}</td>
                  <td className="num">{project.track_count ?? '–'}</td>
                  <td className="num">{project.version_count}</td>
                  <td className="num">{formatBytes(project.file_size_bytes)}</td>
                  <td>
                    <div className="chips">
                      {project.tags.map((tag) => (
                        <TagChip key={tag.id} tag={tag} />
                      ))}
                      {project.open_note_count > 0 && (
                        <span className="chip chip-notes">
                          {project.open_note_count} open note{project.open_note_count > 1 ? 's' : ''}
                        </span>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
