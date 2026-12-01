import { useEffect, useState } from 'react'

export type Route =
  | { page: 'projects' }
  | { page: 'project'; id: number }
  | { page: 'releases' }
  | { page: 'not-found' }

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, '') || '/'
  if (path === '/') return { page: 'projects' }
  if (path === '/releases') return { page: 'releases' }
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
}
