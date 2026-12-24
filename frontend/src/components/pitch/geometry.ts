/** Pitch units are 120 x 80. Every team attacks towards x = 120, y runs from the top touchline down. */
export const PITCH = { length: 120, width: 80 } as const

export interface Point {
  x: number
  y: number
}

/** Turns a point through 180 degrees, so that the away side attacks to the left on a shared pitch. */
export const mirror = ({ x, y }: Point): Point => ({ x: PITCH.length - x, y: PITCH.width - y })

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value))
export const toPitch = ({ x, y }: Point): Point => ({ x: clamp(x, 0, PITCH.length), y: clamp(y, 0, PITCH.width) })

/** Area, not radius, is proportional to xG, on top of a minimum that keeps small chances visible. */
export const shotRadius = (xg: number) => Math.sqrt(0.7 + clamp(xg, 0, 1) * 13)

/** Distance to the centre of the goal, in yards (one pitch unit is one yard). */
export const shotDistance = ({ x, y }: Point) => Math.hypot(PITCH.length - x, PITCH.width / 2 - y)

export interface Zone {
  row: number
  column: number
  x: number
  y: number
  width: number
  height: number
  value: number
  /** Share of the busiest zone, 0-1. */
  intensity: number
}

/** grid[row][column]: rows divide the length of the pitch, columns the width. */
export function gridZones(grid: number[][], flip = false): Zone[] {
  const rows = grid.length
  const columns = grid[0]?.length ?? 0
  const peak = Math.max(...grid.flat(), 0)
  const width = PITCH.length / rows
  const height = PITCH.width / columns
  return grid.flatMap((line, row) =>
    line.map((value, column) => ({
      row,
      column,
      x: (flip ? rows - 1 - row : row) * width,
      y: (flip ? columns - 1 - column : column) * height,
      width,
      height,
      value,
      intensity: peak > 0 ? value / peak : 0,
    })),
  )
}

const THIRDS = ['Defensive third', 'Middle third', 'Attacking third'] as const
export function zoneName(zone: Pick<Zone, 'row' | 'column'>, rows = 12, columns = 8): string {
  const third = THIRDS[Math.min(2, Math.floor((zone.row / rows) * 3))]
  const share = (zone.column + 0.5) / columns
  const lane = share < 0.25 ? 'left' : share > 0.75 ? 'right' : 'centre'
  return `${third}, ${lane}`
}

/** A tactical board shows surnames. Keeps particles: "Kevin De Bruyne" becomes "De Bruyne". */
export function shortName(name: string): string {
  const parts = name.trim().split(/\s+/)
  if (parts.length < 2) return name
  const particle = parts.findIndex((part, index) => index > 0 && /^(de|da|di|do|dos|van|von|der|den|ter|el|al|le|la|mc|st\.?)$/i.test(part))
  return particle > 0 ? parts.slice(particle).join(' ') : parts.at(-1)!
}
