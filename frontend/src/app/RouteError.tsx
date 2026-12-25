import { isRouteErrorResponse, useRouteError } from 'react-router'
import { ErrorNote } from '@/components/ui/States'
import { ButtonLink } from '@/components/ui/Button'
import { ApiError } from '@/api/error'

/** One boundary per route: a crash in one page leaves the navigation working. */
export function RouteError() {
  const error = useRouteError()
  if (isRouteErrorResponse(error) && error.status === 404) return <NotFound />
  // After a new release, old tabs ask for chunks that no longer exist.
  const stale = error instanceof Error && /dynamically imported module|Importing a module/i.test(error.message)
  return (
    <div className="mx-auto max-w-2xl px-4 py-16">
      <h1 className="mb-4">This page stopped working</h1>
      <ErrorNote
        error={
          stale
            ? new ApiError('network', 0, 'A newer version of the app is available. Reload to continue.')
            : new ApiError('server', 0, 'The page hit an unexpected problem while drawing. Your data is not affected.')
        }
        onRetry={() => window.location.reload()}
      />
      {import.meta.env.DEV && error instanceof Error && (
        <pre className="mt-6 overflow-x-auto rounded-md border border-line bg-sheet p-3 text-xs text-ink-2">{error.stack}</pre>
      )}
    </div>
  )
}

export function NotFound() {
  return (
    <div className="mx-auto max-w-2xl px-4 py-16">
      <h1>No page at this address</h1>
      <p className="mt-2 text-ink-2">The link may be out of date, or the address may be mistyped.</p>
      <ButtonLink to="/dashboard" className="mt-5">
        Go to the dashboard
      </ButtonLink>
    </div>
  )
}
