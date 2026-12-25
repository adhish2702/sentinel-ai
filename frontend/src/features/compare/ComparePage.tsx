import { useQuery } from '@tanstack/react-query'
import { q } from '@/api/queries'
import { ProfileRadar } from '@/components/charts/ProfileRadar'
import { HeatScale, TouchMap } from '@/components/pitch/TouchMap'
import { ButtonLink } from '@/components/ui/Button'
import { Segmented } from '@/components/ui/Controls'
import { Notice, Page, Section } from '@/components/ui/Page'
import { Empty, QueryView, Skeleton } from '@/components/ui/States'
import { Meter } from '@/features/players/PercentileBars'
import { PointList } from '@/features/players/PointList'
import { cx } from '@/lib/cx'
import { fmtInt, fmtMetric, fmtNum, unitLabel } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { PlayerDetail } from '@/types/api'
import { Gaps, PAIR_COLORS } from './Gaps'
import { Slots } from './Slots'

const MAX = 5
/** What a reader asks first, one or two measures from every group. The full list is one click away. */
const KEY_MEASURES = [
  'np_goals_p90', 'npxg_p90', 'shots_p90', 'xa_p90', 'key_passes_p90', 'progressive_passes_p90', 'progressive_carries_p90',
  'dribbles_completed_p90', 'pass_accuracy_pct', 'turnovers_p90', 'tackles_won_p90', 'interceptions_p90', 'pressures_p90', 'aerials_won_p90',
  'save_pct', 'goals_prevented_p90',
]

const parseIds = (text?: string) =>
  [...new Set((text ?? '').split(',').map(Number).filter((id) => Number.isInteger(id) && id > 0))].slice(0, MAX)

export default function ComparePage() {
  const url = useUrlState()
  const ids = parseIds(url.text('ids'))
  const setIds = (next: number[]) => url.set({ ids: next.join(',') })
  const players = useQuery({ ...q.compare(ids), enabled: ids.length > 0 })

  return (
    <Page title="Player Comparison" intro="Up to five players side by side. Percentiles compare each player with others in the same position.">
      <Slots ids={ids} players={players.data ?? []} max={MAX} onChange={setIds} />
      {ids.length === 0 ? (
        <div className="panel py-8">
          <Empty icon="compare" title="Nobody chosen yet" action={<ButtonLink to="/players">Open the player list</ButtonLink>}>
            Search for two players above, or tick several in the player list.
          </Empty>
        </div>
      ) : (
        <QueryView query={players} what="these players" skeleton={<CompareSkeleton />}>
          {(rows) => <Comparison players={rows} />}
        </QueryView>
      )}
    </Page>
  )
}

function CompareSkeleton() {
  return (
    <div role="status" className="space-y-4">
      <span className="sr-only">Loading</span>
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-96 rounded-lg" />
        <Skeleton className="h-96 rounded-lg" />
      </div>
      <Skeleton className="h-96 rounded-lg" />
    </div>
  )
}

/** One radar for two players of the same position, otherwise one each: the spokes differ by position. */
function Profiles({ players }: { players: PlayerDetail[] }) {
  const rated = players.filter((player) => player.performance_score !== null)
  const [first, second] = rated
  if (!first) return null
  if (rated.length === 2 && first.position_group === second!.position_group)
    return (
      <Section title="Profiles" note="Percentiles in the position group. Further out is better.">
        <ProfileRadar
          group={first.position_group}
          className="h-72 sm:h-96"
          subjects={rated.map((player, index) => ({ name: player.name, color: PAIR_COLORS[index]!, metrics: player.metric_values }))}
        />
      </Section>
    )
  return (
    <Section title="Profiles" note="Percentiles in the position group. Further out is better.">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-x-6 gap-y-8">
        {rated.map((player) => (
          <div key={player.id} className="min-w-0">
            <h3 className="mb-1">{player.name}</h3>
            <ProfileRadar
              group={player.position_group}
              className="h-72"
              subjects={[{ name: player.name, color: 'var(--color-accent)', metrics: player.metric_values }]}
            />
          </div>
        ))}
      </div>
    </Section>
  )
}

function Verdicts({ players }: { players: PlayerDetail[] }) {
  if (players.every((player) => player.performance_score === null)) return null
  return (
    <Section title="Strengths and weaknesses" note="Against others in the same position.">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,14rem),1fr))] gap-x-6 gap-y-6">
        {players.map((player) => (
          <div key={player.id}>
            <h3 className="mb-3">{player.name}</h3>
            <PointList good lines={player.strengths.slice(0, 3)} empty="Nothing stands out above the position group." />
            <div className="mt-3">
              <PointList lines={player.weaknesses.slice(0, 3)} empty="Nothing stands out below the position group." />
            </div>
          </div>
        ))}
      </div>
    </Section>
  )
}

function Comparison({ players }: { players: PlayerDetail[] }) {
  const url = useUrlState()
  const all = url.text('measures') === 'all'
  const groups = new Set(players.map((player) => player.position_group))
  // Different positions carry different measures (saves, for example), so take the union in order.
  const metrics = [...new Map(players.flatMap((player) => player.metric_values).map((metric) => [metric.key, metric])).values()].filter(
    (metric) =>
      (all || KEY_MEASURES.includes(metric.key)) &&
      players.some((player) => player.metric_values.some((item) => item.key === metric.key && item.value !== null)),
  )
  const sections = [...new Set(metrics.map((metric) => metric.group))]
  const best = (values: (number | null | undefined)[]) => {
    const known = values.filter((value): value is number => typeof value === 'number')
    return known.length > 1 ? Math.max(...known) : null
  }
  const facts: { label: string; title?: string; value: (player: PlayerDetail) => number | null; format: (value: number | null) => string }[] = [
    { label: 'Performance score', value: (p) => p.performance_score, format: (v) => fmtNum(v, 0) },
    { label: 'Minutes', value: (p) => p.minutes, format: fmtInt },
    { label: 'Goals', value: (p) => p.goals, format: fmtInt },
    { label: 'Expected goals', value: (p) => p.xg, format: (v) => fmtNum(v, 1) },
    { label: 'Assists', value: (p) => p.assists, format: fmtInt },
    { label: 'Expected assists', value: (p) => p.xa, format: (v) => fmtNum(v, 1) },
  ]
  const pair = players.length === 2 && players.every((player) => player.performance_score !== null) ? (players as [PlayerDetail, PlayerDetail]) : null
  const head = 'border-b border-line py-2 pr-4 text-left font-normal text-ink-2'

  return (
    <div className="space-y-4">
      {groups.size > 1 && (
        <Notice>These players hold different positions, so equal percentiles do not mean equal output. Compare the values too.</Notice>
      )}
      <div className={cx('grid gap-4', pair && 'xl:grid-cols-2')}>
        <div className="grid content-start gap-4">
          <Profiles players={players} />
          <Verdicts players={players} />
        </div>
        {pair && (
          <Section title="Who is ahead, and by how much" note="Bars show the gap in percentile points. The figures at the side are the values.">
            <Gaps players={pair} metrics={metrics} />
          </Section>
        )}
      </div>

      <Section
        title="All the numbers"
        note="The bar is the percentile in the position group. Longer is always better. The best of the row is in bold."
        actions={
          <Segmented
            label="Measures"
            value={all ? 'all' : 'key'}
            onChange={(value) => url.set({ measures: value === 'all' ? 'all' : null })}
            options={[
              { value: 'key', label: 'Key measures' },
              { value: 'all', label: 'All measures' },
            ]}
          />
        }
      >
        <div className="overflow-x-auto" role="region" aria-label="Comparison" tabIndex={0}>
          <table className="w-full min-w-(--min) table-fixed border-separate border-spacing-0 text-sm" style={{ '--min': `${6.5 + players.length * 6.9}rem` } as React.CSSProperties}>
            <caption className="sr-only">Season totals and percentiles of {players.map((player) => player.name).join(', ')}</caption>
            <colgroup>
              <col className="w-26 sm:w-44" />
              {players.map((player) => (
                <col key={player.id} />
              ))}
            </colgroup>
            <thead>
              <tr>
                <td className="border-b border-edge" />
                {players.map((player) => (
                  <th key={player.id} scope="col" className="border-b border-edge pr-3 sm:pr-6 pb-2.5 text-left align-bottom font-semibold">
                    {player.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {facts.map((fact) => {
                const top = best(players.map(fact.value))
                return (
                  <tr key={fact.label}>
                    <th scope="row" className={head}>{fact.label}</th>
                    {players.map((player) => (
                      <td key={player.id} className={cx('border-b border-line py-2 pr-3 sm:pr-6 text-base', fact.value(player) === top && 'font-bold')}>
                        {fact.format(fact.value(player))}
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
            {sections.map((section) => (
              <tbody key={section}>
                <tr>
                  <th scope="rowgroup" colSpan={players.length + 1} className="border-b border-edge pt-6 pb-1.5 text-left font-semibold">
                    {section}
                  </th>
                </tr>
                {metrics
                  .filter((metric) => metric.group === section)
                  .map((metric) => {
                    const cells = players.map((player) => player.metric_values.find((item) => item.key === metric.key))
                    const top = best(cells.map((item) => item?.percentile))
                    return (
                      <tr key={metric.key}>
                        <th scope="row" className={head}>
                          {metric.label}
                          <span className="block text-xs text-ink-3">{unitLabel(metric.unit)}</span>
                        </th>
                        {cells.map((item, index) => (
                          <td key={players[index]!.id} className="border-b border-line py-2 pr-3 sm:pr-6">
                            <span className={cx('tnum mb-0.5 block', item?.percentile === top && top !== null && 'font-bold')}>
                              {fmtMetric(item?.value, metric.unit)}
                            </span>
                            <Meter percentile={item?.percentile ?? null} />
                          </td>
                        ))}
                      </tr>
                    )
                  })}
              </tbody>
            ))}
          </table>
        </div>
      </Section>

      <Section title="Where they touch the ball" note="Attacking from left to right. Each map is scaled to the player's own touches.">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-x-6 gap-y-6">
          {players.map((player) => (
            <div key={player.id}>
              <h3 className="mb-1.5">{player.name}</h3>
              {player.touch_grid ? <TouchMap grid={player.touch_grid} label={`Touches of ${player.name} by pitch zone`} /> : <p className="text-sm text-ink-2">No touches recorded.</p>}
            </div>
          ))}
        </div>
        <div className="mt-3">
          <HeatScale />
        </div>
      </Section>
    </div>
  )
}
