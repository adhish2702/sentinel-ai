import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, TooltipBox } from '@/components/charts/theme'
import { Select } from '@/components/ui/Controls'
import { cx } from '@/lib/cx'
import { fmtNum, fmtPct, fmtSeason } from '@/lib/format'
import type { TrendPoint } from '@/types/api'

const METRICS = {
  goals_per_match: { label: 'Goals per match', format: (value: number) => fmtNum(value) },
  home_win_pct: { label: 'Home wins', format: (value: number) => fmtPct(value) },
  draw_pct: { label: 'Draws', format: (value: number) => fmtPct(value) },
  away_win_pct: { label: 'Away wins', format: (value: number) => fmtPct(value) },
  both_scored_pct: { label: 'Both teams scored', format: (value: number) => fmtPct(value) },
  over_2_5_pct: { label: 'Three goals or more', format: (value: number) => fmtPct(value) },
} as const
type Metric = keyof typeof METRICS

/** One line per league in grey, the league in question in full ink. Identity comes from labels, not hues. */
export function TrendChart({
  points,
  highlighted,
  metric,
  onMetric,
  note,
}: {
  points: TrendPoint[]
  highlighted?: number
  metric: string
  onMetric: (metric: string) => void
  note?: string
}) {
  const key: Metric = metric in METRICS ? (metric as Metric) : 'goals_per_match'
  const [picked, setPicked] = useState<number | undefined>()
  const leagues = [...new Map(points.map((point) => [point.competition_id, point.competition])).entries()]
  const lead = picked ?? highlighted ?? leagues[0]?.[0]
  const seasons = [...new Set(points.map((point) => point.season))].sort()
  const data = seasons.map((season) => {
    const row: Record<string, string | number> = { season: fmtSeason(season) }
    for (const point of points) if (point.season === season) row[point.competition_id] = point[key]
    return row
  })
  const { format, label } = METRICS[key]

  return (
    <ChartWithTable
      label={`${label} by season for ${leagues.map(([, name]) => name).join(', ')}`}
      columns={['Season', ...leagues.map(([, name]) => name)]}
      rows={data.map((row) => [row.season!, ...leagues.map(([id]) => (typeof row[id] === 'number' ? format(row[id]) : '–'))])}
      controls={
        <div className="flex flex-wrap gap-x-4 gap-y-1" role="group" aria-label="League to emphasise">
          {leagues.map(([id, name]) => (
            <button
              key={id}
              type="button"
              aria-pressed={id === lead}
              onClick={() => setPicked(id)}
              className={cx('inline-flex items-center gap-2 py-1 text-xs', id === lead ? 'font-semibold text-ink' : 'text-ink-2 hover:text-ink')}
            >
              <span aria-hidden="true" className={cx('w-4 rounded-full', id === lead ? 'h-[3px] bg-ink' : 'h-0.5 bg-edge')} />
              {name}
            </button>
          ))}
        </div>
      }
    >
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <Select
          label="Trend measure"
          hideLabel
          className="w-52"
          value={key}
          onChange={onMetric}
          options={Object.entries(METRICS).map(([value, { label: text }]) => ({ value, label: text }))}
        />
        {note && <p className="text-xs text-ink-3">{note}</p>}
      </div>
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -14 }} accessibilityLayer>
            <CartesianGrid {...GRID} />
            <XAxis dataKey="season" {...AXIS} minTickGap={26} />
            <YAxis
              {...AXIS}
              axisLine={false}
              domain={['auto', 'auto']}
              tickFormatter={(value: number) => (key === 'goals_per_match' ? value.toFixed(1) : `${Math.round(value)}%`)}
            />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload, label: season }) =>
                active && payload?.length ? (
                  <TooltipBox
                    title={`${label}, ${season}`}
                    rows={leagues
                      .map(([id, name]) => ({ id, name, value: payload.find((item) => item.dataKey === String(id))?.value }))
                      .filter((item) => typeof item.value === 'number')
                      .sort((a, b) => Number(b.value) - Number(a.value))
                      .map((item) => ({ label: item.name, value: format(Number(item.value)), strong: item.id === lead }))}
                  />
                ) : null
              }
            />
            {[...leagues]
              .sort(([a], [b]) => Number(a === lead) - Number(b === lead))
              .map(([id, name]) => (
                <Line
                  key={id}
                  dataKey={String(id)}
                  name={name}
                  stroke={id === lead ? 'var(--color-ink)' : 'var(--color-edge)'}
                  strokeWidth={id === lead ? 2.5 : 1.5}
                  dot={false}
                  activeDot={id === lead ? { r: 4.5, fill: 'var(--color-ink)', stroke: 'var(--color-night)', strokeWidth: 2 } : false}
                  isAnimationActive={false}
                  connectNulls
                />
              ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
