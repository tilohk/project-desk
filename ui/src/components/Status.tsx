import type { AsyncState } from '../useAsync'

export function Loading({ state }: { state: Pick<AsyncState<unknown>, 'loading' | 'error'> }) {
  if (state.error !== undefined) {
    return (
      <p className="message error" role="alert">
        {state.error}
      </p>
    )
  }
  if (state.loading) return <p className="message muted">Loading…</p>
  return null
}

export function ErrorText({ error }: { error: string | undefined }) {
  if (error === undefined) return null
  return (
    <p className="message error" role="alert">
      {error}
    </p>
  )
}
