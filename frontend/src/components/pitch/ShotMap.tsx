import type { Shot } from '@/types/api'
import { fmtNum } from '@/lib/format'
import { mirror, shotDistance, shotRadius, toPitch } from './geometry'
import { PitchStage, type Mark } from './PitchStage'

export interface ShotMapShot extends Shot {
  side: 'home' | 'away' | 'solo'
  flip?: boolean
}

const COLOR = { home: 'var(--color-home)', away: 'var(--color-away)', solo: 'var(--color-accent)' }

export function ShotGlyph({ r, goal, color, active }: { r: number; goal: boolean; color: string; active?: boolean }) {
  return (
    <>
      <circle r={Math.max(r, 2.4)} fill="transparent" />
      <circle
        r={r}
        fill={color}
        fillOpacity={goal ? 1 : 0.16}
        stroke={goal ? 'var(--color-pitch)' : color}
        strokeWidth={goal ? 0.3 : 0.38}
      />
      {/* Goals are solid with a bright outer ring, everything else is a hollow ring. */}
      {goal && <circle r={r + 0.65} fill="none" stroke="var(--color-ink)" strokeWidth="0.42" />}
      {active && <circle r={r + 1.5} fill="none" stroke="var(--color-ink)" strokeWidth="0.55" />}
    </>
  )
}

export function ShotMap({
  shots,
  label,
  crop,
  directions,
  activeId,
  onActive,
  className,
}: {
  shots: ShotMapShot[]
  label: string
  crop?: 'full' | 'attacking-half'
  directions?: { left?: string; right?: string }
  activeId?: string | null
  onActive?: (id: string | null) => void
  className?: string
}) {
  // Big chances first, so that small ones stay reachable on top of them.
  const marks: Mark[] = [...shots]
    .sort((a, b) => b.xg - a.xg)
    .map((shot) => {
      const point = toPitch(shot.flip ? mirror(shot) : shot)
      const detail = `${shot.minute}', ${shot.is_goal ? 'goal' : shot.outcome.toLowerCase()}, ${fmtNum(shot.xg)} xG`
      return {
        id: shot.id,
        ...point,
        label: `${shot.player_name}, ${detail}, ${shot.body_part.toLowerCase()}, ${Math.round(shotDistance(shot))} yards out`,
        draw: (active) => (
          <g transform={`translate(${point.x} ${point.y})`}>
            <ShotGlyph r={shotRadius(shot.xg)} goal={shot.is_goal} color={COLOR[shot.side]} active={active} />
          </g>
        ),
        tip: (
          <>
            <p className="text-sm font-semibold">
              {shot.player_name} <span className="font-normal text-ink-2">{shot.minute}'</span>
            </p>
            <p>
              {shot.is_goal ? 'Goal' : shot.outcome}, {shot.body_part.toLowerCase()}, {shot.play_pattern.toLowerCase()}
            </p>
            <p className="tnum text-ink-2">
              {fmtNum(shot.xg)} xG
              {shot.model_xg !== null && `, ${fmtNum(shot.model_xg)} from our model`}, {Math.round(shotDistance(shot))} yd
            </p>
          </>
        ),
      }
    })
  return (
    <PitchStage
      label={label}
      marks={marks}
      crop={crop}
      directions={directions}
      className={className}
      activeId={activeId}
      onActive={onActive ? (id) => onActive(id === null ? null : String(id)) : undefined}
    />
  )
}

export function ShotLegend({ solo }: { solo?: boolean }) {
  const color = solo ? 'var(--color-accent)' : 'var(--color-ink-2)'
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-ink-2">
      <span className="inline-flex items-center gap-1.5">
        <svg viewBox="-4 -4 8 8" className="size-4" aria-hidden="true">
          <ShotGlyph r={2.2} goal color={color} />
        </svg>
        Goal
      </span>
      <span className="inline-flex items-center gap-1.5">
        <svg viewBox="-4 -4 8 8" className="size-4" aria-hidden="true">
          <ShotGlyph r={2.6} goal={false} color={color} />
        </svg>
        No goal
      </span>
      <span className="inline-flex items-center gap-1.5">
        <svg viewBox="0 -4 24 8" className="h-4 w-12" aria-hidden="true">
          {[0.05, 0.3, 0.8].map((xg, index) => (
            <circle key={xg} cx={3 + index * 8} r={shotRadius(xg)} fill="none" stroke="currentColor" strokeWidth="0.5" />
          ))}
        </svg>
        Area shows xG: 0.05, 0.30, 0.80
      </span>
    </div>
  )
}
