import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { q } from '@/api/queries'
import { Tip } from '@/components/pitch/PitchStage'
import { Segmented } from '@/components/ui/Controls'
import { POSITION_NAME } from '@/components/ui/Marks'
import { Notice, Section } from '@/components/ui/Page'
import { QueryView, Skeleton } from '@/components/ui/States'
import { cx } from '@/lib/cx'
import { fmtInt, fmtNum, fmtShare, fmtSigned } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { ClusterMap, PositionGroup } from '@/types/api'

const GROUPS: PositionGroup[] = ['DF', 'MF', 'FW', 'GK']
const W = 720
const H = 460
const PAD = 26

export function StyleMap() {
  const clusters = useQuery(q.clusters())
  return (
    <QueryView query={clusters} what="playing styles" skeleton={<Skeleton className="h-[30rem] w-full" />}>
      {(map) => <StyleMapView map={map} />}
    </QueryView>
  )
}

function StyleMapView({ map }: { map: ClusterMap }) {
  const url = useUrlState()
  const groupParam = url.text('group') as PositionGroup | undefined
  const group = groupParam && GROUPS.includes(groupParam) ? groupParam : 'MF'
  const styles = map.clusters.filter((item) => item.position_group === group)
  const style = styles.find((item) => item.id === url.number('style')) ?? styles[0]
  const points = map.points.filter((item) => item.position_group === group)

  return (
    <Section
      title="Playing styles"
      note={`Players grouped by what they do on the ball and off it, not by reputation. ${fmtInt(map.points.length)} players with at least 900 minutes in 2015/16.`}
      actions={
        <Segmented
          label="Position"
          value={group}
          onChange={(value) => url.set({ group: value, style: null })}
          options={GROUPS.map((value) => ({ value, label: `${POSITION_NAME[value]}s` }))}
        />
      }
    >
      <div className="grid gap-x-6 gap-y-6 lg:grid-cols-[minmax(13rem,1fr)_minmax(0,3.2fr)]">
        <ul className="space-y-px" aria-label="Styles">
          {styles.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                aria-pressed={item.id === style?.id}
                onClick={() => url.set({ style: item.id })}
                className={cx(
                  'flex w-full items-baseline justify-between gap-3 rounded-md px-3 py-2 text-left text-sm transition-colors',
                  item.id === style?.id ? 'bg-accent-dim font-semibold text-ink' : 'text-ink-2 hover:bg-raise hover:text-ink',
                )}
              >
                {item.label}
                <span className="tnum text-xs font-normal text-ink-3">{item.size}</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="min-w-0">
          {group === 'GK' ? (
            <Notice>
              Goalkeepers are grouped by their own measures and have no place on the map, which compares outfield players.
            </Notice>
          ) : (
            <Scatter points={points} all={map.points} highlighted={style?.id} label={style?.label ?? ''} />
          )}
          {style && (
            <div className="mt-6 grid gap-x-10 gap-y-6 md:grid-cols-2">
              <div>
                <h3>{style.label}</h3>
                <p className="mt-1 text-sm text-ink-2">{style.description}</p>
                <ul className="mt-3 text-sm">
                  {style.defining_traits.map((trait) => (
                    <li key={trait.metric} className="flex justify-between gap-4 border-b border-line py-1">
                      <span>{trait.label}</span>
                      <span className="tnum text-ink-2" title="Distance from the average of the position group, in standard deviations">
                        {fmtSigned(trait.z, 1)} sd
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
              <Examples map={map} id={style.id} />
            </div>
          )}
          <p className="mt-5 text-xs text-ink-3">
            Styles overlap: the silhouette score is {fmtNum(map.silhouette)} on a scale from −1 to 1, so read them as tendencies. The map
            keeps {fmtShare(map.explained_variance.reduce((sum, value) => sum + value, 0))} of the variation in the data.
          </p>
        </div>
      </div>
    </Section>
  )
}

function Examples({ map, id }: { map: ClusterMap; id: number }) {
  const navigate = useNavigate()
  const examples = map.clusters.find((item) => item.id === id)?.examples ?? []
  return (
    <div>
      <h3>Typical players</h3>
      <ul className="mt-1 text-sm">
        {examples.map((player) => (
          <li key={player.id} className="border-b border-line">
            <button type="button" onClick={() => void navigate(`/players/${player.id}`)} className="flex w-full justify-between gap-4 py-1.5 text-left transition-colors hover:text-accent">
              <span className="font-medium">{player.name}</span>
              <span className="text-ink-2">{player.team.name}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** One style in lime, the rest of the position group in grey. Two tones stay readable where seven hues would not. */
function Scatter({
  points,
  all,
  highlighted,
  label,
}: {
  points: ClusterMap['points']
  all: ClusterMap['points']
  highlighted?: number
  label: string
}) {
  const navigate = useNavigate()
  const [hover, setHover] = useState<number | null>(null)
  const outfield = all.filter((item) => item.position_group !== 'GK')
  const xs = outfield.map((item) => item.x)
  const ys = outfield.map((item) => item.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const px = (x: number) => PAD + ((x - x0) / (x1 - x0)) * (W - 2 * PAD)
  const py = (y: number) => H - PAD - ((y - y0) / (y1 - y0)) * (H - 2 * PAD)
  const ordered = [...points].sort((a, b) => Number(a.cluster_id === highlighted) - Number(b.cluster_id === highlighted))
  const shown = points.find((item) => item.id === hover)

  function nearest(event: React.PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const x = ((event.clientX - box.left) / box.width) * W
    const y = ((event.clientY - box.top) / box.height) * H
    let best: { id: number; distance: number } | null = null
    for (const point of points) {
      const distance = Math.hypot(px(point.x) - x, py(point.y) - y)
      if (distance < 18 && (!best || distance < best.distance)) best = { id: point.id, distance }
    }
    setHover(best?.id ?? null)
  }

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className={cx('w-full rounded-md border border-line bg-deck', shown && 'cursor-pointer')}
        role="img"
        aria-label={`Map of playing styles. ${label} players are highlighted. Players close together play alike.`}
        onPointerMove={nearest}
        onPointerLeave={() => setHover(null)}
        onClick={() => shown && void navigate(`/players/${shown.id}`)}
      >
        {ordered.map((point) => {
          const on = point.cluster_id === highlighted
          return (
            <circle
              key={point.id}
              cx={px(point.x)}
              cy={py(point.y)}
              r={point.id === hover ? 7 : on ? 5 : 3.5}
              fill={on ? 'var(--color-accent)' : 'var(--color-edge)'}
              stroke={point.id === hover ? 'var(--color-ink)' : 'var(--color-deck)'}
              strokeWidth={point.id === hover ? 2.5 : 1}
            />
          )
        })}
      </svg>
      {shown && (
        <Tip x={px(shown.x) / W} y={py(shown.y) / H}>
          <p className="text-sm font-semibold">{shown.name}</p>
          <p className="text-ink-2">{shown.team}</p>
          <p className="tnum">Performance score {fmtNum(shown.performance_score, 0)}</p>
        </Tip>
      )}
      <p className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-2">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-full bg-accent" /> {label}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2 rounded-full bg-edge" /> Other styles in this position
        </span>
        <span>Players close together play alike. Select a point to open the player.</span>
      </p>
    </div>
  )
}
