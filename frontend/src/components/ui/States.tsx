import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { type ApiError, toApiError } from '@/api/error'
import { Icon, type IconName } from '@/app/icons'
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
        <div key={index} className="flex h-(--row) items-center gap-4 border-b border-line last:border-b-0">
          <Skeleton className="h-3 w-5" />
          <Skeleton className={cx('h-3', index % 3 === 0 ? 'w-2/5' : index % 3 === 1 ? 'w-1/3' : 'w-1/2')} />
          <Skeleton className="ml-auto h-3 w-10" />
          <Skeleton className="h-3 w-8" />
        </div>
      ))}
    </div>
  )
}

/** Nothing here yet: an empty centre circle, what is missing and what to do about it. */
export function Empty({
  title,
  children,
  action,
  icon = 'matches',
}: {
  title: string
  children?: ReactNode
  action?: ReactNode
  icon?: IconName
}) {
  return (
    <div className="flex flex-col items-center px-4 py-8 text-center">
      <span className="mb-3 grid size-12 place-items-center rounded-full border border-edge bg-raise/60 text-ink-2">
        <Icon name={icon} className="size-5" />
      </span>
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-[52ch] text-sm text-pretty text-ink-2">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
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
    <div role="alert" className={cx('flex gap-3 rounded-md border p-4', untrained ? 'border-warn/35 bg-warn/8' : 'border-loss/40 bg-loss/8')}>
      <Icon name="alert" className={cx('mt-0.5 size-5 shrink-0', untrained ? 'text-warn' : 'text-loss')} />
      <div className="min-w-0">
        <p className="font-semibold">
          {TITLES[problem.kind] ?? (what ? `Could not load ${what}` : 'Something went wrong')}
        </p>
        <p className="mt-1 max-w-[62ch] text-sm text-ink-2">{problem.message}</p>
        {untrained && (
          <p className="mt-1 max-w-[62ch] text-sm text-ink-2">
            This view reads the output of a model that has not been trained on this installation. An administrator can
            train it under Model Intelligence. Nothing is estimated in the meantime.
          </p>
        )}
        {onRetry && problem.kind !== 'invalid' && problem.kind !== 'not_found' && (
          <Button size="sm" className="mt-3" onClick={onRetry}>
            Try again
          </Button>
        )}
      </div>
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
