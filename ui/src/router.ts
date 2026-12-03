import { useEffect, useState } from 'react'

export type Route =
  | { page: 'projects' }
  | { page: 'project'; id: number }
  | { page: 'releases' }
  | { page: 'recordings' }
  | { page: 'recording'; id: number }
  | { page: 'not-found' }

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, '') || '/'
  if (path === '/') return { page: 'projects' }
  if (path === '/releases') return { page: 'releases' }
  if (path === '/recordings') return { page: 'recordings' }
  const recording = /^\/recordings\/(\d+)$/.exec(path)
  if (recording?.[1] !== undefined) return { page: 'recording', id: Number(recording[1]) }
  const match = /^\/projects\/(\d+)$/.exec(path)
  if (match?.[1] !== undefined) return { page: 'project', id: Number(match[1]) }
  return { page: 'not-found' }
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  useEffect(() => {
    const update = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return route
}

export const links = {
  projects: '#/',
  project: (id: number) => `#/projects/${id}`,
  releases: '#/releases',
  recordings: '#/recordings',
  recording: (id: number) => `#/recordings/${id}`,
}
