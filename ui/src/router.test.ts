import { describe, expect, it } from 'vitest'
import { parseRoute } from './router'

describe('parseRoute', () => {
  it.each([
    ['', { page: 'projects' }],
    ['#/', { page: 'projects' }],
    ['#/releases', { page: 'releases' }],
    ['#/projects/42', { page: 'project', id: 42 }],
    ['#/projects/abc', { page: 'not-found' }],
    ['#/recordings', { page: 'recordings' }],
    ['#/recordings/7', { page: 'recording', id: 7 }],
    ['#/somewhere', { page: 'not-found' }],
  ])('parses %s', (hash, expected) => {
    expect(parseRoute(hash)).toEqual(expected)
  })
})
