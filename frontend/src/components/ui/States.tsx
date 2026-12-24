import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { type ApiError, toApiError } from '@/api/error'
import { cx } from '@/lib/cx'
import { Button } from './Button'

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton', className)} aria-hidden="true" />
}

export function SkeletonRows({ rows = 8, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" className={className}>
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="flex h-(--row) items-center gap-4 border-b border-line">
          <Skeleton className="h-3 w-5" />
          <Skeleton className={cx('h-3', index % 3 === 0 ? 'w-2/5' : index % 3 === 1 ? 'w-1/3' : 'w-1/2')} />
          <Skeleton className="ml-auto h-3 w-10" />
          <Skeleton className="h-3 w-8" />
        </div>
      ))}
    </div>
  )
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="border-l-2 border-edge py-2 pl-4">
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-[62ch] text-sm text-ink-2">{children}</div>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  )
}

const TITLES: Partial<Record<ApiError['kind'], string>> = {
  network: 'No connection to the server',
  unavailable: 'Not ready yet',
  not_found: 'Not found',
  forbidden: 'No access',
}

export function ErrorNote({ error, onRetry, what }: { error: unknown; onRetry?: () => void; what?: string }) {
  const problem = toApiError(error)
  const untrained = problem.kind === 'unavailable'
  return (
    <div role="alert" className={cx('border-l-2 py-2 pl-4', untrained ? 'border-flag' : 'border-loss')}>
      <p className="font-semibold">
        {TITLES[problem.kind] ?? (what ? `Could not load ${what}` : 'Something went wrong')}
      </p>
      <p className="mt-1 max-w-[62ch] text-sm text-ink-2">{problem.message}</p>
      {untrained && (
        <p className="mt-1 max-w-[62ch] text-sm text-ink-2">
          This view reads the output of a model that has not been trained on this installation. An administrator can
          train it under Models. Nothing is estimated in the meantime.
        </p>
      )}
      {onRetry && (
        <Button size="sm" className="mt-3" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

/** One place that decides between skeleton, error, empty and content. Refetches keep the old view, dimmed. */
export function QueryView<T>({
  query,
  skeleton,
  what,
  isEmpty,
  empty,
  children,
}: {
  query: UseQueryResult<T>
  skeleton?: ReactNode
  what?: string
  isEmpty?: (data: T) => boolean
  empty?: ReactNode
  children: (data: T) => ReactNode
}) {
  if (query.data !== undefined) {
    if (isEmpty?.(query.data)) return <>{empty}</>
    return (
      <div className={cx('transition-opacity', query.isPlaceholderData && 'opacity-55')} aria-busy={query.isPlaceholderData}>
        {children(query.data)}
      </div>
    )
  }
  if (query.isError) return <ErrorNote error={query.error} what={what} onRetry={() => void query.refetch()} />
  return <>{skeleton ?? <SkeletonRows />}</>
}
