import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { OUTCOME_COLOR } from '@/components/charts/ProbabilityBar'
import { AXIS, CURSOR, GRID, Legend, TooltipBox } from '@/components/charts/theme'
import { fmtInt, fmtPct, fmtSeason } from '@/lib/format'
import { OUTCOMES } from '@/lib/probability'
import { useSeriesMotion } from '@/lib/useMotion'
import type { TrendPoint } from '@/types/api'

const NAMES = { home: 'Home wins', draw: 'Draws', away: 'Away wins' }

/** Shares of home wins, draws and away wins by season. Leagues are weighted by the matches they played. */
export function OutcomeTrend({ points, scope }: { points: TrendPoint[]; scope: string }) {
  const motion = useSeriesMotion()
  const seasons = [...new Set(points.map((point) => point.season))].sort()
  const data = seasons.map((season) => {
    const rows = points.filter((point) => point.season === season)
    const matches = rows.reduce((sum, row) => sum + row.matches, 0)
    const share = (key: 'home_win_pct' | 'draw_pct' | 'away_win_pct') => rows.reduce((sum, row) => sum + row[key] * row.matches, 0) / matches
    return { season: fmtSeason(season), matches, home: share('home_win_pct'), draw: share('draw_pct'), away: share('away_win_pct') }
  })
  return (
    <ChartWithTable
      label={`Share of home wins, draws and away wins by season, ${scope}`}
      columns={['Season', 'Matches', 'Home wins', 'Draws', 'Away wins']}
      rows={data.map((row) => [row.season, fmtInt(row.matches), fmtPct(row.home), fmtPct(row.draw), fmtPct(row.away)])}
      controls={<Legend items={OUTCOMES.map((outcome) => ({ label: NAMES[outcome], color: OUTCOME_COLOR[outcome] }))} />}
    >
      <div className="h-72">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }} accessibilityLayer>
            <CartesianGrid {...GRID} />
            <XAxis dataKey="season" {...AXIS} minTickGap={26} />
            <YAxis {...AXIS} axisLine={false} domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickFormatter={(value: number) => `${value}%`} />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const row = payload?.[0]?.payload as (typeof data)[number] | undefined
                return active && row ? (
                  <TooltipBox
                    title={`${row.season}, ${fmtInt(row.matches)} matches`}
                    rows={OUTCOMES.map((outcome) => ({ label: NAMES[outcome], color: OUTCOME_COLOR[outcome], value: fmtPct(row[outcome]) }))}
                  />
                ) : null
              }}
            />
            {/* Stacked from the bottom: home, draw, away, the order used everywhere. */}
            {OUTCOMES.map((outcome) => (
              <Area
                key={outcome}
                dataKey={outcome}
                stackId="share"
                type="monotone"
                stroke="var(--color-sheet)"
                strokeWidth={2}
                fill={OUTCOME_COLOR[outcome]}
                fillOpacity={outcome === 'draw' ? 0.7 : 0.85}
                activeDot={false}
                {...motion}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
