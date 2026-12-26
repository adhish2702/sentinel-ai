import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { isFinished, q } from '@/api/queries'
import { onServer } from '@/api/server'
import { Icon } from '@/app/icons'
import { Button } from '@/components/ui/Button'
import { FileDrop, ProgressBar } from '@/components/ui/FileDrop'
import { Page, Problem, Section } from '@/components/ui/Page'
import { Empty, QueryView, Skeleton } from '@/components/ui/States'
import { JobTag } from '@/features/jobs/JobProgress'
import { phoneSystem } from '@/lib/device'
import { fmtClock, fmtInt, fmtNum, fmtPct, fmtShare, fmtStamp } from '@/lib/format'
import type { VideoAnalysis, VideoSummary } from '@/types/api'

const MAX_BYTES = 500 * 1024 * 1024

export default function VideoListPage() {
  const navigate = useNavigate()
  const client = useQueryClient()
  const videos = useQuery(q.videos())
  const [progress, setProgress] = useState<number | null>(null)
  const [stopped, setStopped] = useState(false)
  const abort = useRef<AbortController | null>(null)

  const open = (analysis: VideoAnalysis<unknown>) => {
    void client.invalidateQueries({ queryKey: q.videos().queryKey })
    void navigate(`/video/${analysis.job.id}`)
  }
  const upload = useMutation({
    mutationFn: (file: File) => {
      abort.current = new AbortController()
      setProgress(0)
      setStopped(false)
      return api.uploadVideo(file, setProgress, abort.current.signal)
    },
    onSuccess: open,
    onSettled: () => setProgress(null),
  })
  const sample = useMutation({ mutationFn: api.sampleVideo, onSuccess: open })

  return (
    <Page
      title="Video Analysis"
      intro="Finds the players and the ball in match footage, follows them from frame to frame and sorts them into teams by kit colour."
    >
      <FileDrop
        title={phoneSystem() ? 'Choose a match clip' : 'Drop a match clip here'}
        hint="MP4, MOV, AVI, MKV or WebM, up to 500 MB. Short clips from one wide camera work best."
        accept=".mp4,.mov,.avi,.mkv,.webm"
        maxBytes={MAX_BYTES}
        progress={progress}
        error={upload.isError && !stopped ? toApiError(upload.error).message : undefined}
        extra={
          <Button busy={sample.isPending} onClick={() => sample.mutate()}>
            Analyse the sample clip
          </Button>
        }
        onFile={(file) => upload.mutate(file)}
        onCancel={() => {
          setStopped(true)
          abort.current?.abort()
        }}
      />
      {sample.isError && <Problem className="mt-3">{toApiError(sample.error).message}</Problem>}

      <Section title="Your analyses" className="mt-8" bare>
        <QueryView query={videos} what="your analyses" skeleton={<CardSkeleton />}>
          {(items) =>
            items.length === 0 ? (
              <div className="panel py-8">
                <Empty icon="video" title="Nothing analysed yet">
                  Upload a clip, or start with the sample to see what comes out.
                </Empty>
              </div>
            ) : (
              <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {items.map((item) => (
                  <VideoCard key={item.job.id} item={item} />
                ))}
              </ul>
            )
          }
        </QueryView>
      </Section>
    </Page>
  )
}

function CardSkeleton() {
  return (
    <div role="status" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      <span className="sr-only">Loading</span>
      {[0, 1, 2].map((item) => (
        <Skeleton key={item} className="h-72 rounded-lg" />
      ))}
    </div>
  )
}

function VideoCard({ item }: { item: VideoAnalysis<VideoSummary> }) {
  const { job, media } = item
  const result = job.result
  return (
    <li className="group relative flex flex-col overflow-hidden panel panel-link">
      <div className="relative aspect-video overflow-hidden bg-deck">
        {media.thumbnail_url ? (
          <img
            src={onServer(media.thumbnail_url)}
            alt=""
            loading="lazy"
            className="size-full object-cover opacity-90 transition-[opacity,transform] duration-300 group-hover:scale-[1.025] group-hover:opacity-100"
          />
        ) : (
          <span className="grid size-full place-items-center text-ink-3">
            <Icon name="video" className="size-8" />
          </span>
        )}
        {result && (
          <span className="absolute right-2 bottom-2 tnum rounded-md bg-night/85 px-1.5 py-0.5 text-xs font-semibold">
            {fmtClock(result.video.duration_seconds)}
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div>
          <h3 className="truncate">
            <Link to={`/video/${job.id}`} className="after:absolute after:inset-0" title={job.title}>
              {job.title}
            </Link>
          </h3>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-3">
            <JobTag status={job.status} />
            {fmtStamp(job.created_at)}
          </p>
        </div>
        {result && (
          <dl className="mt-auto grid grid-cols-3 gap-2 border-t border-line pt-3">
            <Small label="Tracks" value={fmtInt(result.summary.tracks)} />
            <Small label="In the frame" value={fmtNum(result.summary.mean_players_per_frame, 1)} />
            <Small label="Ball found" value={fmtPct(result.summary.ball_detected_pct, 0)} />
          </dl>
        )}
        {!isFinished(job.status) && (
          <div className="mt-auto">
            <ProgressBar value={job.progress} label={job.title} />
            <p className="mt-1.5 text-xs text-ink-2">
              {job.status === 'queued' ? 'Waiting for the worker' : `${job.stage}, ${fmtShare(job.progress)}`}
            </p>
          </div>
        )}
        {job.error && <p className="line-clamp-3 text-sm text-ink-2">{job.error}</p>}
      </div>
    </li>
  )
}

function Small({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-ink-3">{label}</dt>
      <dd className="order-first tnum font-semibold">{value}</dd>
    </div>
  )
}
