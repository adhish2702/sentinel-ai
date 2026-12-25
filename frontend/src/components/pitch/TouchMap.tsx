import { useMemo } from 'react'
import { fmtShare } from '@/lib/format'
import { gridZones, PITCH, zoneName, type Zone } from './geometry'
import { PitchStage, type Mark } from './PitchStage'

/** One pixel per zone, scaled up by the browser with smoothing. Returns null where canvas is missing. */
function heatImage(zones: Zone[], rows: number, columns: number, rgb: [number, number, number]): string | null {
  const canvas = document.createElement('canvas')
  canvas.width = rows
  canvas.height = columns
  const context = typeof canvas.getContext === 'function' ? canvas.getContext('2d') : null
  if (!context) return null
  const image = context.createImageData(rows, columns)
  for (const zone of zones) {
    const px = Math.round(zone.x / zone.width)
    const py = Math.round(zone.y / zone.height)
    const offset = (py * rows + px) * 4
    image.data.set([...rgb, Math.round(235 * zone.intensity ** 0.85)], offset)
  }
  context.putImageData(image, 0, 0)
  return canvas.toDataURL()
}

const RGB: Record<string, [number, number, number]> = {
  home: [56, 198, 232],
  away: [240, 130, 74],
  solo: [185, 245, 106],
}

export function TouchMap({
  grid,
  label,
  tone = 'solo',
  noun = 'touches',
  flip,
  directions = { right: 'Attacking' },
}: {
  grid: number[][]
  label: string
  tone?: 'home' | 'away' | 'solo'
  noun?: string
  flip?: boolean
  directions?: { left?: string; right?: string }
}) {
  const rows = grid.length
  const columns = grid[0]?.length ?? 0
  const zones = useMemo(() => gridZones(grid, flip), [grid, flip])
  const total = useMemo(() => zones.reduce((sum, zone) => sum + zone.value, 0), [zones])
  const href = useMemo(() => heatImage(zones, rows, columns, RGB[tone]!), [zones, rows, columns, tone])

  const marks: Mark[] = zones.map((zone) => {
    const share = total > 0 ? zone.value / total : 0
    const name = zoneName(zone, rows, columns)
    return {
      id: `${zone.row}-${zone.column}`,
      x: zone.x + zone.width / 2,
      y: zone.y + zone.height / 2,
      label: `${name}: ${fmtShare(share, 1)} of ${noun}`,
      tip: (
        <>
          <p className="tnum text-sm font-semibold">
            {fmtShare(share, 1)} of {noun}
          </p>
          <p className="text-ink-2">{name}</p>
        </>
      ),
      draw: (active) => (
        <rect
          x={zone.x + 0.3}
          y={zone.y + 0.3}
          width={zone.width - 0.6}
          height={zone.height - 0.6}
          fill="transparent"
          stroke={active ? 'var(--color-accent)' : 'none'}
          strokeWidth="0.5"
        />
      ),
    }
  })

  return (
    <div>
      <PitchStage
        label={label}
        marks={marks}
        rowSize={columns}
        directions={directions}
        surface={
          href ? (
            <image href={href} x="0" y="0" width={PITCH.length} height={PITCH.width} preserveAspectRatio="none" />
          ) : (
            zones.map((zone) => (
              <rect
                key={`${zone.row}-${zone.column}`}
                {...{ x: zone.x, y: zone.y, width: zone.width, height: zone.height }}
                fill={`rgb(${RGB[tone]!.join(' ')})`}
                fillOpacity={zone.intensity * 0.9}
              />
            ))
          )
        }
      />
    </div>
  )
}

export function HeatScale({ tone = 'solo', noun = 'touches' }: { tone?: 'home' | 'away' | 'solo'; noun?: string }) {
  return (
    <div className="flex items-center gap-2 text-xs text-ink-2">
      Fewest {noun}
      <span
        aria-hidden="true"
        className="h-2 w-24 rounded-sm"
        style={{ background: `linear-gradient(90deg, var(--color-pitch), rgb(${RGB[tone]!.join(' ')}))` }}
      />
      Most
    </div>
  )
}
