import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { q } from '@/api/queries'
import { HeatScale, TouchMap } from '@/components/pitch/TouchMap'
import { Segmented } from '@/components/ui/Controls'
import { PositionMark } from '@/components/ui/Marks'
import { Notice, Page, Section } from '@/components/ui/Page'
import { Empty, QueryView, SkeletonRows } from '@/components/ui/States'
import { Meter } from '@/features/players/PercentileBars'
import { PlayerSearch } from '@/features/players/PlayerSearch'
import { cx } from '@/lib/cx'
import { fmtInt, fmtMetric, fmtNum, unitLabel } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { PlayerDetail } from '@/types/api'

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
    <Page
      title="Compare players"
      intro="Up to five players side by side. Percentiles compare each player with others in the same position."
      actions={
        ids.length < MAX && (
          <PlayerSearch
            label={ids.length ? 'Add a player' : 'First player'}
            className="w-full sm:w-72"
            exclude={ids}
            onSelect={(player) => setIds([...ids, player.id])}
          />
        )
      }
    >
      {ids.length === 0 ? (
        <Empty title="Nobody chosen yet">
          Search for a player above, or select several in the{' '}
          <Link to="/players" className="link">
            player list
          </Link>
          .
        </Empty>
      ) : (
        <QueryView query={players} what="these players" skeleton={<SkeletonRows rows={14} />}>
          {(rows) => <Comparison players={rows} onRemove={(id) => setIds(ids.filter((item) => item !== id))} />}
        </QueryView>
      )}
    </Page>
  )
}

function Comparison({ players, onRemove }: { players: PlayerDetail[]; onRemove: (id: number) => void }) {
  const url = useUrlState()
  const all = url.text('measures') === 'all'
  const groups = new Set(players.map((player) => player.position_group))
  // Different positions carry different measures (saves, for example), so take the union in order.
  const metrics = [...new Map(players.flatMap((player) => player.metric_values).map((metric) => [metric.key, metric])).values()].filter(
    (metric) => all || KEY_MEASURES.includes(metric.key),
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
  const head = 'border-b border-line py-2 pr-4 text-left font-normal text-ink-2'

  return (
    <>
      {groups.size > 1 && (
        <div className="mb-5">
          <Notice>These players hold different positions, so equal percentiles do not mean equal output. Compare the values too.</Notice>
        </div>
      )}
      <div className="overflow-x-auto" role="region" aria-label="Comparison" tabIndex={0}>
        <table className="w-full min-w-(--min) table-fixed border-separate border-spacing-0 text-sm" style={{ '--min': `${11 + players.length * 11}rem` } as React.CSSProperties}>
          <caption className="sr-only">Season totals and percentiles of {players.map((player) => player.name).join(', ')}</caption>
          <colgroup>
            <col style={{ width: '11rem' }} />
            {players.map((player) => (
              <col key={player.id} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <td className="border-b border-edge" />
              {players.map((player) => (
                <th key={player.id} scope="col" className="border-b border-edge pr-6 pb-3 text-left align-bottom font-normal">
                  <Link to={`/players/${player.id}`} className="display block text-lg leading-6 hover:underline">
                    {player.name}
                  </Link>
                  <span className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-ink-2">
                    <PositionMark group={player.position_group} /> {player.team.name}
                  </span>
                  <span className="block text-xs text-ink-3">{player.cluster_label ?? 'No style, under 900 minutes'}</span>
                  <button type="button" onClick={() => onRemove(player.id)} className="mt-1 text-xs link">
                    Remove<span className="sr-only"> {player.name}</span>
                  </button>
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
                    <td key={player.id} className={cx('border-b border-line py-2 pr-6 text-base', fact.value(player) === top && 'font-bold')}>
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
                        <td key={players[index]!.id} className="border-b border-line py-2 pr-6">
                          <span className={cx('tnum mb-0.5 block', item?.percentile === top && top !== null && 'font-bold')}>
                            {fmtMetric(item?.value, metric.unit)}
                          </span>
                          <Meter percentile={item?.percentile ?? null} strong={top !== null && item?.percentile === top} />
                        </td>
                      ))}
                    </tr>
                  )
                })}
            </tbody>
          ))}
        </table>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
        <Segmented
          label="Measures"
          value={all ? 'all' : 'key'}
          onChange={(value) => url.set({ measures: value === 'all' ? 'all' : null })}
          options={[
            { value: 'key', label: 'Key measures' },
            { value: 'all', label: 'All measures' },
          ]}
        />
        <p className="text-xs text-ink-3">The bar is the percentile in the position group. Longer is always better. The best of the row is in bold.</p>
      </div>

      <Section title="Where they touch the ball" className="mt-12" note="Attacking from left to right. Each map is scaled to the player's own touches.">
        <div className="grid gap-x-8 gap-y-6 sm:grid-cols-2 xl:grid-cols-3">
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
    </>
  )
}
