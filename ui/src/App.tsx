import { useState } from 'react'
import { api } from './api'
import { links, useRoute } from './router'
import { ProjectDetail } from './views/ProjectDetail'
import { ProjectList } from './views/ProjectList'
import { RecordingDetail } from './views/RecordingDetail'
import { Recordings } from './views/Recordings'
import { Releases } from './views/Releases'

export default function App() {
  const route = useRoute()
  const [scanState, setScanState] = useState<string>()

  async function scan() {
    setScanState('Scanning…')
    try {
      const result = await api.scan()
      setScanState(
        `${result.sets} sets · ${result.created} new · ${result.updated} updated` +
          (result.failed ? ` · ${result.failed} failed` : ''),
      )
    } catch (reason) {
      setScanState(reason instanceof Error ? reason.message : 'Scan failed')
    }
  }

  return (
    <>
      <nav className="topbar">
        <a href={links.projects} className="brand">
          Project desk
        </a>
        <a href={links.projects} aria-current={route.page === 'projects' ? 'page' : undefined}>
          Projects
        </a>
        <a href={links.releases} aria-current={route.page === 'releases' ? 'page' : undefined}>
          Releases
        </a>
        <a
          href={links.recordings}
          aria-current={route.page === 'recordings' || route.page === 'recording' ? 'page' : undefined}
        >
          Recordings
        </a>
        <span className="spacer" />
        {scanState && <span className="muted scan-state">{scanState}</span>}
        <button type="button" onClick={() => void scan()}>
          Rescan
        </button>
      </nav>
      <main>
        {route.page === 'projects' && <ProjectList />}
        {route.page === 'project' && <ProjectDetail key={route.id} id={route.id} />}
        {route.page === 'releases' && <Releases />}
        {route.page === 'recordings' && <Recordings />}
        {route.page === 'recording' && <RecordingDetail key={route.id} id={route.id} />}
        {route.page === 'not-found' && <p className="message">Page not found.</p>}
      </main>
    </>
  )
}
