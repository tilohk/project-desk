import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | undefined
  error: string | undefined
  loading: boolean
  reload: () => void
}

interface Result<T> {
  key: string
  data?: T
  error?: string
}

/**
 * Runs `load` whenever `key` changes (or `reload` is called) and keeps the latest result.
 * Loading is derived from whether the stored result belongs to the current request, so no
 * state is set synchronously inside the effect. Responses for outdated keys are ignored.
 */
export function useAsync<T>(load: () => Promise<T>, key: string): AsyncState<T> {
  const loadRef = useRef(load)
  useLayoutEffect(() => {
    loadRef.current = load
  })

  const [version, setVersion] = useState(0)
  const [result, setResult] = useState<Result<T>>()
  const requestKey = `${key}#${version}`

  useEffect(() => {
    let active = true
    loadRef.current().then(
      (data) => {
        if (active) setResult({ key: requestKey, data })
      },
      (reason: unknown) => {
        if (active) {
          setResult({
            key: requestKey,
            error: reason instanceof Error ? reason.message : String(reason),
          })
        }
      },
    )
    return () => {
      active = false
    }
  }, [requestKey])

  const reload = useCallback(() => setVersion((v) => v + 1), [])
  return {
    data: result?.data,
    error: result?.key === requestKey ? result.error : undefined,
    loading: result?.key !== requestKey,
    reload,
  }
}
