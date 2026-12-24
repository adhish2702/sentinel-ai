import { useCallback } from 'react'
import { useSearchParams } from 'react-router'

type Patch = Record<string, string | number | boolean | null | undefined>

/** Filters live in the URL, so every view can be shared, bookmarked and reached with Back. */
export function useUrlState() {
  const [params, setParams] = useSearchParams()

  const set = useCallback(
    (patch: Patch, options: { keepPage?: boolean } = {}) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current)
          for (const [key, value] of Object.entries(patch)) {
            if (value === null || value === undefined || value === '' || value === false) next.delete(key)
            else next.set(key, String(value))
          }
          // A new filter invalidates the page number unless the caller is paging.
          if (!('page' in patch) && !options.keepPage) next.delete('page')
          return next
        },
        { replace: true, preventScrollReset: true },
      )
    },
    [setParams],
  )

  const text = (key: string) => params.get(key) ?? undefined
  const number = (key: string) => {
    const value = params.get(key)
    if (value === null || value.trim() === '') return undefined
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : undefined
  }
  return { params, set, text, number }
}

/** Only same-site paths are accepted as a return address after sign-in. */
export function safeNext(next: string | null): string {
  return next && /^\/(?![/\\])/.test(next) ? next : '/dashboard'
}
