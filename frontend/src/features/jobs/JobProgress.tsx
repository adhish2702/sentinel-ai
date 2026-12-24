import { useQuery } from '@tanstack/react-query'
import { isFinished, q } from '@/api/queries'
import { ProgressBar } from '@/components/ui/FileDrop'
import { Tag } from '@/components/ui/Marks'
import { fmtDuration, fmtShare, fmtStamp } from '@/lib/format'
import type { Job, JobStatus } from '@/types/api'

const NAME: Record<JobStatus, string> = {
  queued: 'Waiting',
  running: 'Running',
  succeeded: 'Finished',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

export function JobTag({ status }: { status: JobStatus }) {
  return <Tag tone={status === 'succeeded' ? 'good' : status === 'failed' ? 'bad' : 'plain'}>{NAME[status]}</Tag>
}

const seconds = (job: Job<unknown>) =>
  job.started_at && job.finished_at ? (Date.parse(job.finished_at) - Date.parse(job.started_at)) / 1000 : null

/** Where a background job stands: bar and stage while it runs, the reason when it failed, and its log. */
export function JobProgress({ job, log = true }: { job: Job<unknown>; log?: boolean }) {
  const active = !isFinished(job.status)
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <JobTag status={job.status} />
        <span className="font-semibold">{job.title}</span>
        <span className="text-ink-3">
          {fmtStamp(job.created_at)}
          {seconds(job) !== null && `, took ${fmtDuration(seconds(job))}`}
        </span>
      </div>
      {active && (
        <div className="mt-2 max-w-xl">
          <ProgressBar value={job.progress} label={job.title} />
          <p role="status" className="mt-1 text-xs text-ink-2">
            {job.status === 'queued' ? 'Waiting for the worker' : `${job.stage || 'Working'}, ${fmtShare(job.progress)}`}
          </p>
        </div>
      )}
      {job.error && <p className="mt-2 max-w-[80ch] border-l-2 border-loss pl-3 text-sm">{job.error}</p>}
      {log && <JobLog id={job.id} active={active} />}
    </div>
  )
}

function JobLog({ id, active }: { id: string; active: boolean }) {
  const { data } = useQuery(q.jobLogs(id, active))
  if (!data?.length) return null
  return (
    <details className="mt-2 text-sm">
      <summary className="py-1 text-ink-2">Log</summary>
      <ol className="mt-1 max-h-60 overflow-y-auto border-l border-line pl-3 text-xs text-ink-2">
        {data.map((line) => (
          <li key={line.id} className="flex gap-3 py-0.5">
            <time className="tnum shrink-0 text-ink-3">{new Date(line.created_at).toLocaleTimeString('en-GB')}</time>
            <span className={line.level === 'ERROR' ? 'text-ink' : undefined}>{line.message}</span>
          </li>
        ))}
      </ol>
    </details>
  )
}
