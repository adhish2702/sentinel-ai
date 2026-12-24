import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { isFinished, q } from '@/api/queries'
import { Button } from '@/components/ui/Button'
import { FileDrop, ProgressBar } from '@/components/ui/FileDrop'
import { Page, Section } from '@/components/ui/Page'
import { Empty, QueryView } from '@/components/ui/States'
import { JobTag } from '@/features/jobs/JobProgress'
import { fmtNum, fmtPct, fmtShare, fmtStamp, plural } from '@/lib/format'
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
      title="Video analysis"
      intro="Finds the players and the ball in match footage, follows them from frame to frame and sorts them into teams by kit colour."
    >
      <FileDrop
        title="Analyse a clip"
        hint="MP4, MOV, AVI, MKV or WebM, up to 500 MB. Short clips from one wide camera work best."
        accept=".mp4,.mov,.avi,.mkv,.webm"
        maxBytes={MAX_BYTES}
        progress={progress}
        error={upload.isError && !stopped ? toApiError(upload.error).message : undefined}
        onFile={(file) => upload.mutate(file)}
        onCancel={() => {
          setStopped(true)
          abort.current?.abort()
        }}
      />
      <p className="mt-3 flex flex-wrap items-center gap-3 text-sm text-ink-2">
        No footage at hand?
        <Button size="sm" busy={sample.isPending} onClick={() => sample.mutate()}>
          Analyse the sample clip
        </Button>
        {sample.isError && <span role="alert">{toApiError(sample.error).message}</span>}
      </p>

      <Section title="Your analyses" className="mt-10">
        <QueryView query={videos} what="your analyses">
          {(items) =>
            items.length === 0 ? (
              <Empty title="Nothing analysed yet">Upload a clip or start with the sample.</Empty>
            ) : (
              <ul>
                {items.map((item) => (
                  <VideoRow key={item.job.id} item={item} />
                ))}
              </ul>
            )
          }
        </QueryView>
      </Section>
    </Page>
  )
}

function VideoRow({ item }: { item: VideoAnalysis<VideoSummary> }) {
  const { job, media } = item
  const result = job.result
  return (
    <li className="grid grid-cols-[7rem_minmax(0,1fr)] items-center gap-4 border-b border-line py-3 sm:grid-cols-[10rem_minmax(0,1fr)]">
      <Link to={`/video/${job.id}`} tabIndex={-1} aria-hidden="true" className="block aspect-video overflow-hidden rounded-md bg-sheet">
        {media.thumbnail_url && <img src={media.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" />}
      </Link>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Link to={`/video/${job.id}`} className="truncate font-semibold hover:underline">
            {job.title}
          </Link>
          <JobTag status={job.status} />
        </div>
        <p className="mt-0.5 text-xs text-ink-3">{fmtStamp(job.created_at)}</p>
        {result && (
          <p className="mt-1 text-sm text-ink-2">
            {fmtNum(result.video.duration_seconds, 0)} seconds, {plural(result.summary.tracks, 'track')},{' '}
            {fmtNum(result.summary.mean_players_per_frame, 1)} people in the average frame, ball found in {fmtPct(result.summary.ball_detected_pct, 0)} of frames
          </p>
        )}
        {!isFinished(job.status) && (
          <div className="mt-2 max-w-md">
            <ProgressBar value={job.progress} label={job.title} />
            <p className="mt-1 text-xs text-ink-2">
              {job.status === 'queued' ? 'Waiting for the worker' : `${job.stage}, ${fmtShare(job.progress)}`}
            </p>
          </div>
        )}
        {job.error && <p className="mt-1 text-sm text-ink-2">{job.error}</p>}
      </div>
    </li>
  )
}
