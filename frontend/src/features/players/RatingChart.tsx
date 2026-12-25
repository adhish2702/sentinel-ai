import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis, type DotItemDotProps } from 'recharts'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, Legend, TooltipBox } from '@/components/charts/theme'
import { fmtDate, fmtDateShort, fmtInt, fmtNum } from '@/lib/format'
import { useSeriesMotion } from '@/lib/useMotion'
import type { PlayerMatchLog } from '@/types/api'

/** Match ratings in playing order. A filled lime dot marks a match with a goal or an assist. */
export function RatingChart({ rows, name }: { rows: PlayerMatchLog[]; name: string }) {
  const motion = useSeriesMotion()
  const rated = [...rows].filter((row) => row.rating !== null).sort((a, b) => a.date.localeCompare(b.date))
  if (rated.length < 3) return <p className="text-sm text-ink-2">Too few rated matches for a trend.</p>
  const mean = rated.reduce((sum, row) => sum + (row.rating ?? 0), 0) / rated.length
  const data = rated.map((row, index) => ({ ...row, index, involved: row.goals + row.assists }))
  return (
    <ChartWithTable
      label={`Ratings of ${name} match by match, ${fmtNum(mean, 1)} on average`}
      columns={['Date', 'Opponent', 'Minutes', 'Goals', 'Assists', 'Rating']}
      rows={data.map((row) => [fmtDate(row.date), row.opponent.name, fmtInt(row.minutes), row.goals, row.assists, fmtNum(row.rating, 1)])}
      controls={
        <Legend
          items={[
            { label: 'Match rating', color: 'var(--color-cyan)' },
            { label: 'With a goal or assist', color: 'var(--color-accent)' },
            { label: `Average, ${fmtNum(mean, 1)}`, color: 'var(--color-ink-3)', dashed: true },
          ]}
        />
      }
    >
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 12, right: 12, bottom: 0, left: -20 }} accessibilityLayer>
            <CartesianGrid {...GRID} />
            <XAxis {...AXIS} dataKey="index" tickFormatter={(value: number) => (data[value] ? fmtDateShort(data[value].date) : '')} minTickGap={32} />
            <YAxis {...AXIS} axisLine={false} domain={[4, 10]} ticks={[4, 6, 8, 10]} allowDataOverflow={false} />
            <ReferenceLine y={mean} stroke="var(--color-ink-3)" strokeDasharray="4 4" />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const row = payload?.[0]?.payload as (typeof data)[number] | undefined
                return active && row ? (
                  <TooltipBox
                    title={`${row.is_home ? '' : 'at '}${row.opponent.name}, ${fmtDate(row.date)}`}
                    rows={[
                      { label: 'Rating', value: fmtNum(row.rating, 1), strong: true },
                      { label: 'Goals', value: String(row.goals) },
                      { label: 'Assists', value: String(row.assists) },
                      { label: 'Minutes', value: fmtInt(row.minutes) },
                    ]}
                  />
                ) : null
              }}
            />
            <Line
              dataKey="rating"
              stroke="var(--color-cyan)"
              strokeWidth={2}
              strokeOpacity={0.75}
              dot={({ cx, cy, payload, index }: DotItemDotProps) => {
                const involved = (payload as (typeof data)[number]).involved > 0
                return (
                  <circle
                    key={index}
                    cx={cx}
                    cy={cy}
                    r={involved ? 5.5 : 3.5}
                    fill={involved ? 'var(--color-accent)' : 'var(--color-cyan)'}
                    stroke="var(--color-sheet)"
                    strokeWidth="2"
                  />
                )
              }}
              activeDot={{ r: 6, fill: 'var(--color-ink)', stroke: 'var(--color-sheet)', strokeWidth: 2 }}
              {...motion}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
