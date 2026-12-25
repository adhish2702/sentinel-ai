import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { useReference } from '@/app/preferences'
import { q } from '@/api/queries'
import { Icon } from '@/app/icons'
import { FilterBar, Segmented, Select } from '@/components/ui/Controls'
import { PositionMark } from '@/components/ui/Marks'
import { Page, Section } from '@/components/ui/Page'
import { Dial, Monogram } from '@/components/ui/Stat'
import { Empty, QueryView, Skeleton, SkeletonRows } from '@/components/ui/States'
import { cx } from '@/lib/cx'
import { fmtInt, fmtNum, unitLabel, fmtMetric } from '@/lib/format'
import { useDebounced } from '@/lib/useDebounced'
import { useUrlState } from '@/lib/urlState'
import type { Filters, MetricInfo, PlayerRow, PositionGroup, RankedPlayer } from '@/types/api'
import { decodeWeights, encodeWeights, MAX_WEIGHTS, PROFILES, type Weights } from './profiles'

const POSITIONS = [
  { value: 'GK', label: 'Goalkeepers' },
  { value: 'DF', label: 'Defenders' },
  { value: 'MF', label: 'Midfielders' },
  { value: 'FW', label: 'Forwards' },
]
const LIMIT = 25

export default function ScoutingPage() {
  const url = useUrlState()
  const { filters } = useReference()
  const view = url.text('view') === 'hidden' ? 'hidden' : 'rank'
  return (
    <Page
      title="Scouting Centre"
      intro={
        view === 'rank'
          ? 'Decide what matters and how much. Every player with 900 minutes is ranked by the weighted average of their percentiles.'
          : 'Players whose output is better than the attention they are likely to get.'
      }
      actions={
        <Segmented
          label="View"
          value={view}
          onChange={(value) => url.set({ view: value === 'rank' ? null : value })}
          options={[
            { value: 'rank', label: 'Rank by your criteria' },
            { value: 'hidden', label: 'Hidden value' },
          ]}
        />
      }
    >
      {!filters ? <Skeleton className="h-96 rounded-lg" /> : view === 'rank' ? <Ranking filters={filters} /> : <HiddenValue filters={filters} />}
    </Page>
  )
}

function useScope(fallback?: PositionGroup) {
  const url = useUrlState()
  const position = (url.text('position') ?? fallback) as PositionGroup | undefined
  return { url, position, league: url.number('league') }
}

function LeagueSelect({ filters, value, onChange }: { filters: Filters; value?: number; onChange: (value: string) => void }) {
  return (
    <Select
      label="League"
      className="w-[calc(50%-0.375rem)] sm:w-44"
      value={value?.toString() ?? ''}
      onChange={onChange}
      options={[
        { value: '', label: 'All four leagues' },
        ...filters.competitions.filter((item) => item.has_event_data).map((item) => ({ value: String(item.id), label: item.name })),
      ]}
    />
  )
}

function Ranking({ filters }: { filters: Filters }) {
  const { url, position = 'MF', league } = useScope('MF')
  const { set } = url
  const known = (key: string) => filters.metrics.some((metric) => metric.key === key)
  const profile = PROFILES.find((item) => item.position === position)!
  const fromUrl = decodeWeights(url.text('w'), known)
  // Sliders answer at once; the address and the request follow when the hand stops.
  const [weights, setWeights] = useState<Weights>(fromUrl ?? profile.weights)
  const settled = useDebounced(weights, 300)
  const minutes = url.number('minutes') ?? 900
  const active = Object.fromEntries(Object.entries(settled).filter(([key, weight]) => weight > 0 && known(key)))
  const ranked = useQuery({
    ...q.rank({
      weights: active,
      filters: { position_groups: [position], competition_ids: league ? [league] : [], min_minutes: minutes, cluster_labels: [] },
      limit: LIMIT,
    }),
    enabled: Object.keys(active).length > 0,
  })

  function change(next: Weights) {
    setWeights(next)
    set({ w: encodeWeights(next) })
  }
  const chosen = Object.keys(weights)
    .map((key) => filters.metrics.find((metric) => metric.key === key))
    .filter((metric): metric is MetricInfo => !!metric)
  const available = filters.metrics.filter((metric) => !(metric.key in weights))

  return (
    <>
      <FilterBar>
        <Select
          label="Position"
          className="w-full sm:w-44"
          value={position}
          onChange={(value) => {
            const next = PROFILES.find((item) => item.position === value)!
            setWeights(next.weights)
            set({ position: value, w: null })
          }}
          options={POSITIONS}
        />
        <Select
          label="Start from"
          className="w-full sm:w-56"
          value={PROFILES.find((item) => item.position === position && encodeWeights(item.weights) === encodeWeights(weights))?.name ?? ''}
          onChange={(value) => {
            const next = PROFILES.find((item) => item.name === value)
            if (next) change(next.weights)
          }}
          options={[
            { value: '', label: 'Your own criteria' },
            ...PROFILES.filter((item) => item.position === position).map((item) => ({ value: item.name, label: item.name })),
          ]}
        />
        <LeagueSelect filters={filters} value={league} onChange={(value) => set({ league: value })} />
        <Select
          label="Minutes"
          className="w-[calc(50%-0.375rem)] sm:w-40"
          value={String(minutes)}
          onChange={(value) => set({ minutes: value === '900' ? null : value })}
          options={[
            { value: '900', label: '900 or more' },
            { value: '1800', label: '1,800 or more' },
            { value: '2700', label: '2,700 or more' },
          ]}
        />
      </FilterBar>

      <div className="grid items-start gap-4 lg:grid-cols-[19rem_minmax(0,1fr)]">
        <Section title="What matters" className="lg:sticky lg:top-20" note="0 ignores a measure, 5 counts most. Fewer turnovers or fouls count as better.">
          <ul className="space-y-3.5">
            {chosen.map((metric) => (
              <WeightSlider
                key={metric.key}
                metric={metric}
                value={weights[metric.key] ?? 0}
                onChange={(value) => change({ ...weights, [metric.key]: value })}
                onRemove={() => change(Object.fromEntries(Object.entries(weights).filter(([key]) => key !== metric.key)))}
              />
            ))}
          </ul>
          {chosen.length < MAX_WEIGHTS ? (
            <Select
              label="Add a measure"
              className="mt-4"
              value=""
              onChange={(value) => value && change({ ...weights, [value]: 3 })}
              options={[
                { value: '', label: 'Choose a measure' },
                ...available.map((metric) => ({ value: metric.key, label: `${metric.label} (${metric.group.toLowerCase()})` })),
              ]}
            />
          ) : (
            <p className="mt-4 text-xs text-ink-3">Twelve measures are the most. Remove one to add another.</p>
          )}
        </Section>

        <Section title="Ranking" note="The bar shows where the points come from. Select a player to see each part.">
          {Object.keys(active).length === 0 ? (
            <Empty title="Nothing to rank by">Give at least one measure a weight above 0.</Empty>
          ) : (
            <QueryView
              query={ranked}
              what="the ranking"
              skeleton={<SkeletonRows rows={14} />}
              isEmpty={(rows) => rows.length === 0}
              empty={<Empty title="No players match">Try fewer minutes or all leagues.</Empty>}
            >
              {(rows) => <RankedList rows={rows} metrics={filters.metrics} />}
            </QueryView>
          )}
        </Section>
      </div>
    </>
  )
}

function WeightSlider({
  metric,
  value,
  onChange,
  onRemove,
}: {
  metric: MetricInfo
  value: number
  onChange: (value: number) => void
  onRemove: () => void
}) {
  return (
    <li>
      <div className="flex items-center justify-between gap-3 text-sm">
        <span title={metric.description}>{metric.label}</span>
        <span className="flex items-center gap-1.5">
          <span className={cx('tnum w-7 text-right font-semibold', value > 0 ? 'text-accent' : 'text-ink-3')}>{value}</span>
          <button
            type="button"
            onClick={onRemove}
            aria-label={`Remove ${metric.label}`}
            title="Remove"
            className="grid size-6 place-items-center rounded-md text-ink-3 transition-colors hover:bg-raise hover:text-ink"
          >
            <Icon name="close" className="size-3.5" />
          </button>
        </span>
      </div>
      <input
        type="range"
        className="slider w-full"
        min={0}
        max={5}
        step={0.5}
        value={value}
        style={{ '--fill': `${(value / 5) * 100}%` } as React.CSSProperties}
        aria-label={`Weight of ${metric.label}`}
        onChange={(event) => onChange(Number(event.target.value))}
      />
    </li>
  )
}

function PlayerLine({ player }: { player: PlayerRow }) {
  return (
    <span className="min-w-0">
      <Link to={`/players/${player.id}`} className="rowlink">
        {player.name}
      </Link>
      <span className="flex flex-wrap items-center gap-x-2 text-xs text-ink-2">
        <PositionMark group={player.position_group} /> {player.team.name}
        {player.cluster_label && <span className="text-ink-3">{player.cluster_label}</span>}
      </span>
    </span>
  )
}

function RankedList({ rows, metrics }: { rows: RankedPlayer[]; metrics: MetricInfo[] }) {
  const [open, setOpen] = useState<number | null>(null)
  return (
    <ol>
      {rows.map((row) => {
        const parts = [...row.contributions].sort((a, b) => b.contribution - a.contribution)
        const expanded = open === row.player.id
        return (
          <li key={row.player.id} className="border-b border-line py-2 last:border-b-0">
            <div className="grid grid-cols-[1.5rem_minmax(0,1.3fr)_minmax(0,1fr)_3rem] items-center gap-3 text-sm sm:grid-cols-[1.75rem_2.5rem_minmax(0,1.1fr)_minmax(0,1.3fr)_3.25rem]">
              <span className={cx('display text-right text-base tnum', row.rank <= 3 ? 'text-accent' : 'text-ink-3')}>{row.rank}</span>
              <Monogram name={row.player.name} className="size-10 text-sm max-sm:hidden" />
              <PlayerLine player={row.player} />
              <button
                type="button"
                aria-expanded={expanded}
                aria-label={`Parts of the score of ${row.player.name}`}
                onClick={() => setOpen(expanded ? null : row.player.id)}
                className="group flex h-9 items-center gap-2 rounded-md"
              >
                <span className="flex h-3 flex-1 gap-[2px] overflow-hidden rounded-[4px] bg-raise">
                  {parts.map((part, index) => (
                    <span
                      key={part.metric}
                      title={`${part.label}: percentile ${fmtNum(part.percentile, 0)}, ${fmtNum(part.contribution, 1)} points`}
                      className={cx('h-full transition-colors group-hover:bg-cyan', index % 2 ? 'bg-home/70' : 'bg-home')}
                      style={{ width: `${Math.max(0, part.contribution)}%` }}
                    />
                  ))}
                </span>
                <Icon name="down" className={cx('size-3.5 shrink-0 text-ink-3 transition-transform group-hover:text-ink', expanded && 'rotate-180')} />
              </button>
              <span className="display text-right text-lg tnum">{fmtNum(row.score, 1)}</span>
            </div>
            {expanded && (
              <table className="mt-2 mb-2 ml-8 w-[calc(100%-2rem)] text-sm sm:ml-13 sm:w-[calc(100%-3.25rem)]">
                <caption className="sr-only">Parts of the score of {row.player.name}</caption>
                <thead>
                  <tr className="text-xs text-ink-2">
                    <th scope="col" className="py-1 text-left font-medium">Measure</th>
                    <th scope="col" className="py-1 text-right font-medium">Value</th>
                    <th scope="col" className="py-1 text-right font-medium">Percentile</th>
                    <th scope="col" className="py-1 text-right font-medium">Weight</th>
                    <th scope="col" className="py-1 text-right font-medium">Points</th>
                  </tr>
                </thead>
                <tbody>
                  {parts.map((part) => {
                    const info = metrics.find((metric) => metric.key === part.metric)
                    return (
                      <tr key={part.metric} className="border-t border-line">
                        <th scope="row" className="py-1 text-left font-normal">{part.label}</th>
                        <td className="py-1 text-right text-ink-2">
                          {info && `${fmtMetric(row.player.metrics[part.metric], info.unit)}${info.unit === 'per90' ? ` ${unitLabel(info.unit)}` : ''}`}
                        </td>
                        <td className="py-1 text-right">{fmtNum(part.percentile, 0)}</td>
                        <td className="py-1 text-right text-ink-2">{part.weight}</td>
                        <td className="py-1 text-right font-semibold">{fmtNum(part.contribution, 1)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
          </li>
        )
      })}
    </ol>
  )
}

function HiddenValue({ filters }: { filters: Filters }) {
  const { url, position, league } = useScope()
  const players = useQuery(q.hiddenValue({ position_group: position, competition_id: league, limit: LIMIT }))
  return (
    <>
      <FilterBar>
        <Select
          label="Position"
          className="w-[calc(50%-0.375rem)] sm:w-44"
          value={position ?? ''}
          onChange={(value) => url.set({ position: value, w: null })}
          options={[{ value: '', label: 'All positions' }, ...POSITIONS]}
        />
        <LeagueSelect filters={filters} value={league} onChange={(value) => url.set({ league: value })} />
      </FilterBar>
      <Section
        title="Hidden value index"
        note="Combines output with signs of low attention: a weaker team, fewer minutes, results that lag behind chances. It is not a price: the data holds no transfer fees or wages."
      >
        <QueryView
          query={players}
          what="hidden value"
          skeleton={<SkeletonRows rows={14} />}
          isEmpty={(rows) => rows.length === 0}
          empty={<Empty title="No players match" />}
        >
          {(rows) => (
            <ol className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
              {rows.map((row, index) => (
                <li key={row.player.id} className="flex flex-col gap-3 rounded-md border border-line bg-deck/60 p-4 text-sm">
                  <div className="flex items-start gap-3">
                    <span className={cx('display w-6 pt-0.5 text-right text-base tnum', index < 3 ? 'text-accent' : 'text-ink-3')}>{index + 1}</span>
                    <div className="min-w-0 flex-1">
                      <PlayerLine player={row.player} />
                      <p className="mt-0.5 tnum text-xs text-ink-3">
                        Performance score {fmtNum(row.player.performance_score, 0)} in {fmtInt(row.player.minutes)} minutes
                      </p>
                    </div>
                    <Dial className="size-14 text-base" value={row.index / 100} label={`Hidden value ${fmtNum(row.index, 0)} of 100`} text={fmtNum(row.index, 0)} />
                  </div>
                  <ul className="space-y-1.5 border-t border-line pt-3 text-xs text-ink-2">
                    {row.reasons.slice(0, 3).map((reason) => (
                      <li key={reason} className="flex gap-2">
                        <Icon name="insight" className="mt-px size-3.5 shrink-0 text-cyan" />
                        {reason}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          )}
        </QueryView>
      </Section>
    </>
  )
}
