import type { Shot } from '@/types/api'

export interface TimelinePoint {
  shot: Shot
  /** Match clock in minutes. Stoppage time of the first half is kept before the break. */
  clock: number
  total: number
}

const PERIOD_START = [0, 0, 45, 90, 105, 120]

/** Cumulative xG for one team, in playing order. */
export function cumulativeXg(shots: Shot[], teamId: number): TimelinePoint[] {
  let total = 0
  return shots
    .filter((shot) => shot.team_id === teamId && shot.period <= 4)
    .sort((a, b) => a.period - b.period || a.minute * 60 + a.second - (b.minute * 60 + b.second))
    .map((shot) => {
      total += shot.xg
      return { shot, clock: Math.max(PERIOD_START[shot.period] ?? 0, shot.minute + shot.second / 60), total }
    })
}

/** Step path in chart coordinates: flat until a shot, then straight up by its xG. */
export function stepPath(points: TimelinePoint[], end: number, x: (clock: number) => number, y: (xg: number) => number) {
  let path = `M${x(0)} ${y(0)}`
  for (const point of points) path += `H${x(point.clock).toFixed(1)}V${y(point.total).toFixed(1)}`
  return `${path}H${x(end)}`
}
