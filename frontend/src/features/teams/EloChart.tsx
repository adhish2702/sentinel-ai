import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, RING, TooltipBox } from '@/components/charts/theme'
import { fmtDate, fmtInt } from '@/lib/format'
import { useSeriesMotion } from '@/lib/useMotion'
import type { EloPoint } from '@/types/api'

/** The last rating of each season, for the table behind the chart. */
function seasonEnds(points: EloPoint[]) {
  const ends = new Map<string, EloPoint>()
  for (const point of points) {
    const year = Number(point.date.slice(0, 4))
    const start = Number(point.date.slice(5, 7)) >= 8 ? year : year - 1
    ends.set(`${start}/${String(start + 1).slice(2)}`, point)
  }
  return [...ends.entries()]
}

export function EloChart({ points, team }: { points: EloPoint[]; team: string }) {
  const data = points.map((point) => ({ t: Date.parse(point.date), elo: point.elo }))
  const motion = useSeriesMotion()
  const step = 50
  const low = Math.floor(Math.min(...points.map((point) => point.elo)) / step) * step
  const high = Math.ceil(Math.max(...points.map((point) => point.elo)) / step) * step
  const every = high - low > 300 ? 2 * step : step
  const ticks = Array.from({ length: Math.floor((high - low) / every) + 1 }, (_, index) => low + index * every)
  const years = [...new Set(points.map((point) => point.date.slice(0, 4)))].slice(1).map((year) => Date.UTC(Number(year), 0, 1))
  return (
    <ChartWithTable
      label={`Elo rating of ${team} after every league match`}
      columns={['Season', 'Last match', 'Rating']}
      rows={seasonEnds(points).map(([season, point]) => [season, fmtDate(point.date), fmtInt(point.elo)])}
    >
      <div className="h-72 xl:h-88">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -8 }} accessibilityLayer>
            <CartesianGrid {...GRID} />
            <XAxis
              {...AXIS}
              dataKey="t"
              type="number"
              domain={['dataMin', 'dataMax']}
              ticks={years}
              tickFormatter={(value: number) => String(new Date(value).getUTCFullYear())}
              minTickGap={26}
            />
            <YAxis {...AXIS} axisLine={false} domain={[low, high]} ticks={ticks} tickFormatter={(value: number) => fmtInt(value)} />
            <ReferenceLine y={1500} stroke="var(--color-rim)" strokeDasharray="4 4" ifOverflow="hidden" />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as { t: number; elo: number } | undefined
                return active && point ? (
                  <TooltipBox title={fmtDate(new Date(point.t).toISOString())} rows={[{ label: 'Rating', value: fmtInt(point.elo), strong: true }]} />
                ) : null
              }}
            />
            <Line
              dataKey="elo"
              stroke="var(--color-cyan)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 5, fill: 'var(--color-cyan)', ...RING }}
              {...motion}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
