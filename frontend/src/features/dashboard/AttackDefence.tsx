import { useNavigate } from 'react-router'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, type ScatterShapeProps } from 'recharts'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, Legend, TooltipBox } from '@/components/charts/theme'
import { fmtNum } from '@/lib/format'
import { useSeriesMotion } from '@/lib/useMotion'
import type { StandingRow } from '@/types/api'

interface Dot {
  id: number
  name: string
  scored: number
  conceded: number
  position: number
  points: number
  leader: boolean
  label: boolean
}

/** Every team by goals scored and conceded per match. Up and to the right is better on both counts. */
export function AttackDefence({ tables, season, scope }: { tables: StandingRow[][]; season: string; scope: string }) {
  const navigate = useNavigate()
  const motion = useSeriesMotion()
  const single = tables.length === 1
  const dots: Dot[] = tables.flatMap((rows) =>
    rows
      .filter((row) => row.played > 0)
      .map((row) => ({
        id: row.team.id,
        name: row.team.name,
        scored: row.goals_for / row.played,
        conceded: row.goals_against / row.played,
        position: row.position,
        points: row.points,
        leader: row.position === 1,
        label: row.position === 1 || (single && (row.position <= 3 || row.position === rows.length)),
      })),
  )
  if (dots.length === 0) return null
  const mean = (key: 'scored' | 'conceded') => dots.reduce((sum, dot) => sum + dot[key], 0) / dots.length
  const bounds = (key: 'scored' | 'conceded'): [number, number] => {
    const values = dots.map((dot) => dot[key])
    return [Math.floor((Math.min(...values) - 0.1) * 2) / 2, Math.ceil((Math.max(...values) + 0.1) * 2) / 2]
  }
  const x = bounds('scored')
  const y = bounds('conceded')
  const ticks = ([low, high]: [number, number]) => Array.from({ length: Math.round((high - low) * 2) + 1 }, (_, index) => low + index / 2)

  // Names that would lie on top of a more important one are left to the tooltip.
  const placed: { x: number; y: number }[] = []
  for (const dot of [...dots].sort((a, b) => a.position - b.position)) {
    if (!dot.label) continue
    const spot = { x: ((dot.scored - x[0]) / (x[1] - x[0])) * 460, y: ((dot.conceded - y[0]) / (y[1] - y[0])) * 210 }
    if (placed.some((other) => Math.abs(other.x - spot.x) < 190 && Math.abs(other.y - spot.y) < 15)) dot.label = false
    else placed.push(spot)
  }

  const shape = ({ cx, cy, payload }: ScatterShapeProps) => {
    const dot = payload as unknown as Dot
    const px = Number(cx)
    const right = dot.scored > (x[0] + x[1]) / 2
    return (
      <g className="cursor-pointer">
        <circle cx={px} cy={cy} r="12" fill="transparent" />
        <circle cx={px} cy={cy} r={dot.leader ? 6 : 4.5} fill={dot.leader ? 'var(--color-accent)' : 'var(--color-cyan)'} fillOpacity={dot.leader ? 1 : 0.6} stroke="var(--color-sheet)" strokeWidth="2" />
        {dot.label && (
          <text x={px + (right ? -10 : 10)} y={Number(cy) + 4} textAnchor={right ? 'end' : 'start'} fontSize="11.5" fontWeight="600" fill="var(--color-ink)" stroke="var(--color-sheet)" strokeWidth="3" paintOrder="stroke">
            {dot.name}
          </text>
        )}
      </g>
    )
  }

  return (
    <ChartWithTable
      label={`Goals scored and conceded per match by team, ${scope}`}
      columns={['Team', 'Scored per match', 'Conceded per match', 'Points']}
      rows={[...dots].sort((a, b) => b.scored - b.conceded - (a.scored - a.conceded)).map((dot) => [dot.name, fmtNum(dot.scored), fmtNum(dot.conceded), dot.points])}
      controls={
        <Legend
          items={[
            { label: single ? 'Top of the table' : 'Top of their league', color: 'var(--color-accent)' },
            { label: 'Other teams', color: 'var(--color-cyan)' },
            { label: 'Average', color: 'var(--color-rim)', dashed: true },
          ]}
        />
      }
    >
      <div className="h-72">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 12, bottom: 16, left: -8 }} accessibilityLayer>
            <CartesianGrid stroke="var(--color-line)" />
            <XAxis {...AXIS} type="number" dataKey="scored" domain={x} ticks={ticks(x)} tickFormatter={(value: number) => value.toFixed(1)} label={{ value: 'Scored per match', position: 'insideBottom', offset: -12, fill: 'var(--color-ink-3)', fontSize: 11.5 }} />
            <YAxis {...AXIS} type="number" dataKey="conceded" domain={y} ticks={ticks(y)} reversed axisLine={false} tickFormatter={(value: number) => value.toFixed(1)} label={{ value: 'Conceded per match', angle: -90, position: 'insideLeft', offset: 18, style: { textAnchor: 'middle' }, fill: 'var(--color-ink-3)', fontSize: 11.5 }} />
            <ReferenceLine x={mean('scored')} stroke="var(--color-rim)" strokeDasharray="4 4" />
            <ReferenceLine y={mean('conceded')} stroke="var(--color-rim)" strokeDasharray="4 4" />
            <Tooltip
              cursor={false}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const dot = payload?.[0]?.payload as Dot | undefined
                return active && dot ? (
                  <TooltipBox
                    title={dot.name}
                    rows={[
                      { label: 'Scored per match', value: fmtNum(dot.scored) },
                      { label: 'Conceded per match', value: fmtNum(dot.conceded) },
                      { label: 'League position', value: String(dot.position) },
                    ]}
                  />
                ) : null
              }}
            />
            <Scatter
              data={dots}
              shape={shape}
              onClick={(point) => {
                const dot = (point as { payload?: Dot }).payload
                if (dot) void navigate(`/teams/${dot.id}?season=${encodeURIComponent(season)}`)
              }}
              {...motion}
            />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
