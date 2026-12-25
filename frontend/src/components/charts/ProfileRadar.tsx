import { PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ResponsiveContainer, Tooltip } from 'recharts'
import { fmtNum } from '@/lib/format'
import { useSeriesMotion } from '@/lib/useMotion'
import type { MetricValue, PositionGroup } from '@/types/api'
import { ChartWithTable } from './ChartWithTable'
import { Legend, TooltipBox } from './theme'

/** Six to eight measures that describe the job of each position. Labels are short enough to sit around a circle. */
const SPOKES: Record<PositionGroup, [key: string, label: string][]> = {
  FW: [
    ['npxg_p90', 'Chances'],
    ['np_goals_p90', 'Goals'],
    ['xa_p90', 'Creating'],
    ['dribbles_completed_p90', 'Dribbling'],
    ['progressive_carries_p90', 'Carrying'],
    ['pass_accuracy_pct', 'Passing'],
    ['pressures_p90', 'Pressing'],
    ['aerials_won_p90', 'In the air'],
  ],
  MF: [
    ['progressive_passes_p90', 'Progressing'],
    ['xa_p90', 'Creating'],
    ['npxg_p90', 'Chances'],
    ['dribbles_completed_p90', 'Dribbling'],
    ['pass_accuracy_pct', 'Passing'],
    ['pressures_p90', 'Pressing'],
    ['tackles_won_p90', 'Tackling'],
    ['interceptions_p90', 'Reading play'],
  ],
  DF: [
    ['interceptions_p90', 'Reading play'],
    ['tackles_won_p90', 'Tackling'],
    ['aerials_won_p90', 'In the air'],
    ['clearances_p90', 'Clearing'],
    ['pass_accuracy_pct', 'Passing'],
    ['progressive_passes_p90', 'Progressing'],
    ['progressive_carries_p90', 'Carrying'],
    ['xa_p90', 'Creating'],
  ],
  GK: [
    ['goals_prevented_p90', 'Goals prevented'],
    ['save_pct', 'Saves'],
    ['pass_accuracy_pct', 'Passing'],
    ['long_ball_accuracy_pct', 'Long balls'],
    ['ball_recoveries_p90', 'Recoveries'],
    ['turnovers_p90', 'Keeping the ball'],
  ],
}

export interface RadarSubject {
  name: string
  color: string
  metrics: MetricValue[]
}

/** The percentiles of one or two players around a circle. The dashed ring is the middle of the position group. */
export function ProfileRadar({ subjects, group, className = 'h-80' }: { subjects: RadarSubject[]; group: PositionGroup; className?: string }) {
  const motion = useSeriesMotion()
  const rows = SPOKES[group]
    .map(([key, label]) => {
      const metrics = subjects.map((subject) => subject.metrics.find((metric) => metric.key === key))
      return { key, label, full: metrics.find(Boolean)?.label ?? label, middle: 50, values: metrics.map((metric) => metric?.percentile ?? null) }
    })
    .filter((row) => row.values.some((value) => value !== null))
  if (rows.length < 3) return null
  const data = rows.map((row) => ({ ...row, ...Object.fromEntries(row.values.map((value, index) => [`s${index}`, value ?? 0])) }))
  const names = subjects.map((subject) => subject.name)
  return (
    <ChartWithTable
      label={`Percentiles of ${names.join(' and ')} in ${rows.map((row) => row.full.toLowerCase()).join(', ')}`}
      columns={['Measure', ...names]}
      rows={rows.map((row) => [row.full, ...row.values.map((value) => fmtNum(value, 0))])}
      controls={
        <Legend items={[...subjects.map(({ name, color }) => ({ label: name, color })), { label: 'Middle of the position', color: 'var(--color-ink-3)', dashed: true }]} />
      }
    >
      <div className={className}>
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart data={data} outerRadius="70%" accessibilityLayer>
            <PolarGrid stroke="var(--color-edge)" strokeOpacity={0.7} />
            <PolarAngleAxis dataKey="label" tick={{ fill: 'var(--color-ink-2)', fontSize: 12, fontFamily: 'var(--font-sans)' }} />
            <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} tickCount={5} />
            <Radar dataKey="middle" stroke="var(--color-ink-3)" strokeDasharray="4 4" strokeWidth={1.25} fill="none" isAnimationActive={false} />
            {subjects.map((subject, index) => (
              <Radar
                key={subject.name}
                dataKey={`s${index}`}
                name={subject.name}
                stroke={subject.color}
                strokeWidth={2.25}
                fill={subject.color}
                fillOpacity={subjects.length > 1 ? 0.14 : 0.2}
                dot={{ r: 3, fill: subject.color, fillOpacity: 1, stroke: 'var(--color-sheet)', strokeWidth: 1.5 }}
                {...motion}
              />
            ))}
            <Tooltip
              isAnimationActive={false}
              content={({ active, payload }) => {
                const row = payload?.[0]?.payload as (typeof rows)[number] | undefined
                return active && row ? (
                  <TooltipBox
                    title={row.full}
                    rows={subjects.map((subject, index) => ({ label: subject.name, color: subject.color, value: `percentile ${fmtNum(row.values[index], 0)}` }))}
                  />
                ) : null
              }}
            />
          </RadarChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
