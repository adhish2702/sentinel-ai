import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { isFinished, q } from '@/api/queries'
import { onServer } from '@/api/server'
import { Icon } from '@/app/icons'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, TooltipBox } from '@/components/charts/theme'
import { Button } from '@/components/ui/Button'
import { Segmented } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { ConfirmDialog } from '@/components/ui/Dialog'
import { Page, Points, Problem, Section } from '@/components/ui/Page'
import { Stat } from '@/components/ui/Stat'
import { QueryView } from '@/components/ui/States'
import { JobProgress } from '@/features/jobs/JobProgress'
import { cx } from '@/lib/cx'
import { fmtClock, fmtDuration, fmtInt, fmtNum, fmtPct, fmtStamp, sentence } from '@/lib/format'
import { useSeriesMotion } from '@/lib/useMotion'
import type { VideoAnalysis, VideoResult, VideoTrack } from '@/types/api'
import { positionAt, scaler, segments, teamColor, teamName } from './positions'

export default function VideoPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const video = useQuery(q.video(id))
  const [removing, setRemoving] = useState(false)
  const refresh = () => client.invalidateQueries({ queryKey: q.videos().queryKey })
  const cancel = useMutation({
    mutationFn: () => api.cancelVideo(id),
    onSuccess: (data) => {
      client.setQueryData(q.video(id).queryKey, data)
      void refresh()
    },
  })
  const remove = useMutation({
    mutationFn: () => api.deleteVideo(id),
    onSuccess: async () => {
      void navigate('/video', { replace: true })
      await refresh()
    },
  })
  const job = video.data?.job
  const active = !!job && !isFinished(job.status)

  return (
    <Page
      title={job?.title ?? 'Video Analysis'}
      back={{ to: '/video', label: 'Video Analysis' }}
      intro={job && `Added ${fmtStamp(job.created_at)}`}
      actions={
        job &&
        (active ? (
            <Button busy={cancel.isPending} onClick={() => cancel.mutate()}>
              Cancel
            </Button>
          ) : (
            <Button onClick={() => setRemoving(true)}>
              <Icon name="trash" className="size-4" />
              Delete
            </Button>
          ))
      }
    >
      {cancel.isError && (
        <Problem className="mb-4">{toApiError(cancel.error).message}</Problem>
      )}
      <QueryView query={video} what="this video">
        {(data) => (data.job.status === 'succeeded' && data.job.result ? <Analysis data={data} result={data.job.result} /> : <Unfinished data={data} />)}
      </QueryView>
      {removing && (
        <ConfirmDialog
          title="Delete this video?"
          action="Delete"
          busy={remove.isPending}
          error={remove.isError ? toApiError(remove.error).message : undefined}
          onConfirm={() => remove.mutate()}
          onClose={() => setRemoving(false)}
        >
          The clip, the marked copy and all results will be gone for good.
        </ConfirmDialog>
      )}
    </Page>
  )
}

function Unfinished({ data }: { data: VideoAnalysis }) {
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
      <section className="panel p-4 sm:p-5" aria-label="Processing">
        <JobProgress job={data.job} />
        {!isFinished(data.job.status) && (
          <p className="mt-4 border-t border-line pt-4 text-sm text-ink-2">
            The clip is read frame by frame. You can leave this page: the bell at the top tells you when it is done.
          </p>
        )}
      </section>
      {data.media.source_video_url && (
        <video
          controls
          muted
          preload="metadata"
          src={onServer(data.media.source_video_url)}
          className="aspect-video w-full rounded-lg border border-line bg-black"
          aria-label="Uploaded clip"
        />
      )}
    </div>
  )
}

function Analysis({ data, result }: { data: VideoAnalysis; result: VideoResult }) {
  const player = useRef<HTMLVideoElement>(null)
  const [shown, setShown] = useState<'annotated' | 'source'>(data.media.annotated_video_url ? 'annotated' : 'source')
  const [time, setTime] = useState(0)
  const [picked, setPicked] = useState<number | null>(null)
  const { summary, processing, video } = result
  const clip = shown === 'annotated' ? data.media.annotated_video_url : data.media.source_video_url

  // Smooth marker movement while playing: timeupdate alone fires only about four times a second.
  useEffect(() => {
    const element = player.current
    if (!element) return
    let frame = 0
    const tick = () => {
      setTime(element.currentTime)
      if (!element.paused && !element.ended) frame = requestAnimationFrame(tick)
    }
    const start = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(tick)
    }
    element.addEventListener('play', start)
    element.addEventListener('seeked', start)
    return () => {
      cancelAnimationFrame(frame)
      element.removeEventListener('play', start)
      element.removeEventListener('seeked', start)
    }
  }, [])

  function seek(seconds: number) {
    if (player.current) player.current.currentTime = Math.min(video.duration_seconds, Math.max(0, seconds))
    setTime(seconds)
  }
  function swap(next: 'annotated' | 'source') {
    const at = player.current?.currentTime ?? 0
    setShown(next)
    // The element keeps its place across the change of source.
    player.current?.addEventListener('loadedmetadata', () => seek(at), { once: true })
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]">
        <section className="panel p-3 sm:p-4" aria-label="Clip">
          <video
            ref={player}
            controls
            muted
            playsInline
            preload="metadata"
            poster={data.media.thumbnail_url ? onServer(data.media.thumbnail_url) : undefined}
            src={clip ? onServer(clip) : undefined}
            className="aspect-video w-full rounded-md bg-black"
            aria-label={shown === 'annotated' ? 'Clip with players and ball marked' : 'Original clip'}
          />
          {data.media.annotated_video_url && data.media.source_video_url && (
            <Segmented
              className="mt-3"
              label="Version of the clip"
              value={shown}
              onChange={swap}
              options={[
                { value: 'annotated', label: 'With marks' },
                { value: 'source', label: 'Original' },
              ]}
            />
          )}
        </section>
        <Section title="What was found">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-5">
            <Stat value={fmtNum(summary.mean_players_per_frame, 1)} label="People in the average frame" />
            <Stat value={fmtPct(summary.ball_detected_pct, 0)} label="Frames with the ball found" />
            <Stat value={fmtInt(summary.tracks)} label="Tracks" note="Not the same as players: see below" />
            <Stat value={fmtDuration(video.duration_seconds)} label="Length" note={`${video.width} × ${video.height}, ${fmtNum(video.fps, 0)} frames a second`} />
          </dl>
          <div className="mt-6 border-t border-line pt-4">
            <h3>Teams by kit colour</h3>
            <ul className="mt-2 space-y-1.5 text-sm">
              {result.teams.map((team) => (
                <li key={team.id} className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-2.5 rounded-full" style={{ background: teamColor(team.id) }} />
                  {teamName({ team: team.id })}
                  <span className="inline-flex items-center gap-1.5 text-ink-2">
                    kit
                    <span className="size-4 rounded-sm border border-edge" style={{ background: team.color }} title={team.color} />
                  </span>
                  <span className="ml-auto text-ink-2">{team.tracks} tracks</span>
                </li>
              ))}
            </ul>
          </div>
          <p className="mt-4 text-xs text-ink-3">
            {processing.model.replace('.pt', '')} with {processing.tracker}, {fmtInt(processing.frames_processed)} frames in {fmtDuration(processing.seconds)} on the{' '}
            {processing.device.startsWith('cuda') ? 'GPU' : 'CPU'}.
          </p>
        </Section>
      </div>

      <Section
        title="Positions"
        note={
          result.coordinates.space === 'pitch'
            ? result.coordinates.note
            : 'The part of the picture where players moved, with camera movement taken out. This is the view of the camera, not a map of the pitch.'
        }
      >
        <Positions result={result} time={time} picked={picked} />
      </Section>

      <Section title="People in view" note="Select a moment to jump to it in the clip.">
        <Timeline result={result} time={time} onSeek={seek} />
      </Section>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Section
          title="Tracks"
          note={`Each track follows one person for as long as they stay in sight. Select one to draw its path. Distances are in ${result.coordinates.distance_units ?? result.coordinates.units}.`}
        >
          <Tracks
            tracks={result.tracks}
            picked={picked}
            onPick={(track) => {
              const next = track.id === picked ? null : track.id
              setPicked(next)
              if (next !== null) seek(track.first_seconds)
            }}
          />
        </Section>
        <div className="space-y-4">
          {result.teams.map((team) => {
            const grid = result.team_heatmaps[String(team.id)]
            return (
              grid && (
                <Section key={team.id} title={`Where ${teamName({ team: team.id })} was`} note="Share of time in each part of the same view.">
                  <HeatGrid grid={grid} color={teamColor(team.id)} label={`Share of time of ${teamName({ team: team.id })} in each part of the view`} />
                </Section>
              )
            )
          })}
        </div>
      </div>

      <Section title="What this cannot tell you">
        <Points lines={result.limitations} />
      </Section>
    </div>
  )
}

const W = 1000

/** Everyone in sight at the current moment of the clip, plus the whole path of the selected track. */
function Positions({ result, time, picked }: { result: VideoResult; time: number; picked: number | null }) {
  const place = useMemo(() => scaler(result.coordinates), [result.coordinates])
  const onPitch = result.coordinates.space === 'pitch'
  // Distances in a camera view are not to scale, so a flat strip may be drawn taller to stay readable.
  const height = W / (onPitch ? 105 / 68 : Math.min(3, Math.max(1.5, result.coordinates.aspect ?? 2)))
  const at = (point: [number, number]) => ({ cx: 14 + point[0] * (W - 28), cy: 14 + point[1] * (height - 28) })
  const seen = result.tracks.flatMap((track) => {
    const point = positionAt(track.path, time)
    return point ? [{ track, ...at(place(point)) }] : []
  })
  const ball = positionAt(result.ball_path, time)
  const chosen = result.tracks.find((track) => track.id === picked)
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${height}`} className="w-full rounded-md border border-line bg-pitch" role="img" aria-label={`${seen.length} people in view at ${fmtClock(time)}`}>
        {onPitch && <path d={`M${W / 2} 0V${height}`} stroke="var(--color-edge)" strokeWidth="2" />}
        {chosen &&
          segments(chosen.path).map((part, index) => {
            const points = part.map((point) => at(place(point)))
            return points.length > 1 ? (
              <polyline key={index} points={points.map((p) => `${p.cx},${p.cy}`).join(' ')} fill="none" stroke="var(--color-accent)" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
            ) : null
          })}
        {seen.map(({ track, cx: x, cy: y }) => (
          <g key={track.id}>
            <circle cx={x} cy={y} r={track.id === picked ? 13 : 10} fill={teamColor(track.team)} stroke={track.id === picked ? 'var(--color-accent)' : 'var(--color-pitch)'} strokeWidth="3" />
            <text x={x} y={y - 16} textAnchor="middle" fontSize="15" className="hidden fill-ink-2 sm:block">
              {track.id}
            </text>
          </g>
        ))}
        {ball && <circle {...at(place(ball))} r="6" fill="var(--color-ink)" stroke="var(--color-night)" strokeWidth="2.5" />}
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-2">
        <span className="tnum">At {fmtClock(time)}</span>
        {result.teams.map((team) => (
          <Key key={team.id} color={teamColor(team.id)}>
            {teamName({ team: team.id })}
          </Key>
        ))}
        <Key color={teamColor(null)}>Other people</Key>
        <Key color="var(--color-ink)">Ball, when found</Key>
        {chosen && <Key color="var(--color-accent)">Path of track {chosen.id}</Key>}
      </figcaption>
    </figure>
  )
}

function Key({ color, children }: { color: string; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden="true" className="size-2.5 rounded-full" style={{ background: color }} />
      {children}
    </span>
  )
}

function Timeline({ result, time, onSeek }: { result: VideoResult; time: number; onSeek: (t: number) => void }) {
  const data = result.detections_timeline
  const motion = useSeriesMotion()
  return (
    <ChartWithTable
      label="Number of people found in each moment of the clip"
      columns={['Time', 'People', 'Ball found']}
      rows={data.filter((_, index) => index % Math.max(1, Math.round(data.length / 60)) === 0).map((point) => [`${fmtNum(point.t, 1)} s`, point.players, point.ball ? 'yes' : 'no'])}
      controls={<span className="text-xs text-ink-2">The marks under the chart show when the ball was found.</span>}
    >
      <div className="h-44">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={data}
            margin={{ top: 8, right: 12, bottom: 0, left: -22 }}
            accessibilityLayer
            className="cursor-pointer"
            onClick={(state) => {
              if (state.activeLabel !== undefined) onSeek(Number(state.activeLabel))
            }}
          >
            <CartesianGrid {...GRID} />
            <XAxis {...AXIS} dataKey="t" type="number" domain={[0, result.video.duration_seconds]} tickFormatter={fmtClock} tickCount={8} />
            <YAxis {...AXIS} axisLine={false} allowDecimals={false} domain={[0, 'auto']} />
            <ReferenceLine x={time} stroke="var(--color-accent)" strokeWidth={2} />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as (typeof data)[number] | undefined
                return active && point ? (
                  <TooltipBox
                    title={`${fmtNum(point.t, 1)} s`}
                    rows={[
                      { label: 'People', value: String(point.players), strong: true },
                      { label: 'Ball', value: point.ball ? 'found' : 'not found' },
                    ]}
                  />
                ) : null
              }}
            />
            <Line dataKey="players" stroke="var(--color-cyan)" strokeWidth={2} dot={false} type="linear" {...motion} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <svg viewBox="0 0 1000 8" preserveAspectRatio="none" className="mt-1 h-2 w-full pr-3 pl-[38px]" aria-hidden="true">
        <rect width="1000" height="8" fill="var(--color-line)" opacity="0.5" />
        {data.map((point, index) =>
          point.ball ? (
            <rect key={point.t} x={(point.t / result.video.duration_seconds) * 1000} width={(((data[index + 1]?.t ?? point.t + 0.08) - point.t) / result.video.duration_seconds) * 1000 + 0.5} height="8" fill="var(--color-ink)" />
          ) : null,
        )}
      </svg>
    </ChartWithTable>
  )
}

function Tracks({ tracks, picked, onPick }: { tracks: VideoTrack[]; picked: number | null; onPick: (track: VideoTrack) => void }) {
  const columns: Column<VideoTrack>[] = [
    {
      key: 'id',
      header: 'Track',
      sort: (row) => row.id,
      cell: (row) => (
        <button type="button" aria-pressed={row.id === picked} onClick={() => onPick(row)} className={cx('py-1.5 pr-3 font-medium hover:text-accent', row.id === picked && 'text-accent')}>
          {row.id}
        </button>
      ),
    },
    {
      key: 'team',
      header: 'Team',
      sort: (row) => row.team ?? 99,
      cell: (row) => <Key color={teamColor(row.team)}>{teamName(row)}</Key>,
    },
    { key: 'from', header: 'In view', align: 'right', sort: (row) => row.first_seconds, cell: (row) => `${fmtNum(row.first_seconds, 1)} to ${fmtNum(row.last_seconds, 1)} s` },
    { key: 'frames', header: 'Frames', align: 'right', sort: (row) => row.frames, cell: (row) => fmtInt(row.frames) },
    { key: 'distance', header: 'Distance', align: 'right', sort: (row) => row.distance, cell: (row) => fmtNum(row.distance, 2) },
    { key: 'confidence', header: 'Certainty', title: 'Mean confidence of the detector', align: 'right', sort: (row) => row.mean_confidence, cell: (row) => fmtPct(row.mean_confidence * 100, 0) },
  ]
  return (
    <DataTable
      caption={sentence('tracks in the clip')}
      columns={columns}
      rows={tracks}
      rowKey={(row) => row.id}
      initialSort={{ key: 'frames', order: 'desc' }}
      isSelected={(row) => row.id === picked}
      maxHeight="30rem"
    />
  )
}

/** The grid is indexed [x][y], like the touch maps, but the view is a camera picture and gets no pitch lines. */
function HeatGrid({ grid, color, label }: { grid: number[][]; color: string; label: string }) {
  const peak = Math.max(...grid.flat(), 1e-9)
  const total = grid.flat().reduce((sum, value) => sum + value, 0) || 1
  const rows = grid[0]?.length ?? 0
  return (
    <div role="img" aria-label={label} className="grid gap-px overflow-hidden rounded-md border border-line bg-line" style={{ gridTemplateColumns: `repeat(${grid.length}, minmax(0, 1fr))` }}>
      {Array.from({ length: rows }, (_, y) =>
        grid.map((column, x) => {
          const value = column[y] ?? 0
          return (
            <span key={`${x}-${y}`} title={`${((value / total) * 100).toFixed(1)}% of the time`} className="h-5 bg-deck sm:h-6">
              <span className="block size-full" style={{ background: color, opacity: (value / peak) ** 0.8 }} />
            </span>
          )
        }),
      )}
    </div>
  )
}
