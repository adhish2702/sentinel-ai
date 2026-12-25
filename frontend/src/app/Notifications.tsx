import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { isFinished, q } from '@/api/queries'
import { Popover } from '@/components/ui/Popover'
import { ProgressBar } from '@/components/ui/FileDrop'
import { useToast } from '@/components/ui/Toast'
import { cx } from '@/lib/cx'
import { fmtAgo } from '@/lib/format'
import type { Job, JobStatus } from '@/types/api'
import { Icon, type IconName } from './icons'

const SEEN_KEY = 'sentinel.seen'

const KIND: Record<string, { icon: IconName; to: (job: Job) => string }> = {
  video: { icon: 'video', to: (job) => `/video/${job.id}` },
  training: { icon: 'models', to: () => '/models?view=training' },
  ingestion: { icon: 'datasets', to: () => '/datasets' },
  drift: { icon: 'monitoring', to: () => '/monitoring' },
}
const OTHER = { icon: 'clock', to: () => '/dashboard' } as const

const STATE: Record<JobStatus, string> = {
  queued: 'Waiting for the worker',
  running: 'Running',
  succeeded: 'Finished',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

/** Background work reports here: video analyses, training runs, imports and drift checks. */
export function Notifications() {
  const toast = useToast()
  const jobs = useQuery({
    ...q.jobs(),
    refetchInterval: (query) => (query.state.data?.some((job) => !isFinished(job.status)) ? 4000 : 30_000),
  })
  const [seen, setSeen] = useState(() => localStorage.getItem(SEEN_KEY) ?? '')
  const items = jobs.data?.slice(0, 8) ?? []
  const news = items.filter((job) => job.finished_at && job.finished_at > seen).length

  // Says once, on whatever page the reader is, that something they waited for is done.
  const before = useRef(new Map<string, JobStatus>())
  useEffect(() => {
    for (const job of jobs.data ?? []) {
      const last = before.current.get(job.id)
      if (last && !isFinished(last) && isFinished(job.status) && job.status !== 'cancelled') {
        toast(job.status === 'succeeded' ? `${job.title} is finished.` : `${job.title} failed.`, job.status === 'succeeded' ? 'good' : 'bad')
      }
      before.current.set(job.id, job.status)
    }
  }, [jobs.data, toast])

  function markSeen() {
    const latest = items.map((job) => job.finished_at ?? '').reduce((a, b) => (a > b ? a : b), seen)
    localStorage.setItem(SEEN_KEY, latest)
    // The dots stay while the panel is open, so that it shows what was new.
    window.setTimeout(() => setSeen(latest), 2500)
  }

  return (
    <Popover
      label={news ? `Notifications, ${news} new` : 'Notifications'}
      onOpen={markSeen}
      triggerClassName="relative grid size-10 place-items-center rounded-md text-ink-2 transition-colors hover:bg-raise hover:text-ink"
      className="w-[min(92vw,23rem)] max-sm:-right-14"
      trigger={
        <>
          <Icon name="bell" className="size-4.5" />
          {news > 0 && (
            <span className="absolute top-1.5 right-1 grid h-4 min-w-4 place-items-center rounded-full bg-accent px-1 text-[0.65rem] leading-none font-bold text-night tnum">
              {news}
            </span>
          )}
        </>
      }
    >
      <p className="border-b border-edge/60 px-4 py-3 text-sm font-semibold">Notifications</p>
      {items.length === 0 ? (
        <p className="px-4 py-6 text-sm text-ink-2">
          {jobs.isError ? 'Notifications could not be loaded.' : 'Nothing has run yet. Video analyses, training runs and imports report here.'}
        </p>
      ) : (
        <ul className="max-h-[60dvh] overflow-y-auto p-1.5">
          {items.map((job) => {
            const kind = KIND[job.kind] ?? OTHER
            const active = !isFinished(job.status)
            return (
              <li key={job.id}>
                <Link to={kind.to(job)} className="flex items-start gap-3 rounded-md px-2.5 py-2.5 transition-colors hover:bg-edge/45">
                  <span className={cx('mt-0.5', job.status === 'failed' ? 'text-loss' : active ? 'text-cyan' : 'text-ink-2')}>
                    <Icon name={kind.icon} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{job.title}</span>
                    <span className="block text-xs text-ink-2">
                      {active && job.stage ? job.stage : STATE[job.status]}, {fmtAgo(job.finished_at ?? job.created_at)}
                    </span>
                    {active && (
                      <span className="mt-2 block">
                        <ProgressBar value={job.progress} label={job.title} />
                      </span>
                    )}
                  </span>
                  {job.finished_at && job.finished_at > seen && <span aria-label="New" className="mt-1.5 size-2 shrink-0 rounded-full bg-accent" />}
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </Popover>
  )
}
