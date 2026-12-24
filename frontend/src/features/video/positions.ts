import type { TimedPoint, VideoResult, VideoTrack } from '@/types/api'

/** Longest gap between two samples of a path, in seconds, that is drawn as movement. */
const MAX_GAP = 0.6

/** Maps a position to 0-1 shares of the plot, whatever unit the analysis used. */
export function scaler({ x_range: x = [0, 1], y_range: y = [0, 1] }: VideoResult['coordinates']) {
  const share = (value: number, [low, high]: [number, number]) => Math.min(1, Math.max(0, (value - low) / (high - low || 1)))
  return (point: TimedPoint): [number, number] => [share(point[1], x), share(point[2], y)]
}

/** Position of a track at time t, or null when it is not on screen then. */
export function positionAt(path: TimedPoint[], t: number): TimedPoint | null {
  let low = 0
  let high = path.length - 1
  if (high < 0 || t < path[0]![0] - 0.2 || t > path[high]![0] + 0.2) return null
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (path[middle]![0] <= t) low = middle
    else high = middle - 1
  }
  const before = path[low]!
  const after = path[low + 1]
  if (!after || t <= before[0]) return before
  const gap = after[0] - before[0]
  if (gap > MAX_GAP) return t - before[0] <= 0.2 ? before : after[0] - t <= 0.2 ? after : null
  const share = (t - before[0]) / gap
  return [t, before[1] + (after[1] - before[1]) * share, before[2] + (after[2] - before[2]) * share]
}

/** Splits a path where the player was out of sight, so no line is drawn across the gap. */
export function segments(path: TimedPoint[]): TimedPoint[][] {
  const parts: TimedPoint[][] = []
  for (const point of path) {
    const current = parts.at(-1)
    if (current && point[0] - current.at(-1)![0] <= MAX_GAP) current.push(point)
    else parts.push([point])
  }
  return parts
}

export const teamName = (track: Pick<VideoTrack, 'team'>) => (track.team === null ? 'Other' : track.team === 0 ? 'Team A' : track.team === 1 ? 'Team B' : `Team ${track.team + 1}`)
export const teamColor = (team: number | null) => (team === 0 ? 'var(--color-home)' : team === 1 ? 'var(--color-away)' : 'var(--color-ink-3)')
