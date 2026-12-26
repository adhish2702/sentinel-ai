import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useReference } from '@/app/preferences'
import { q } from '@/api/queries'
import { Button, ButtonLink } from '@/components/ui/Button'
import { FilterBar, Segmented, Select, TextField } from '@/components/ui/Controls'
import { DataTable, Pagination, type Column } from '@/components/ui/DataTable'
import { PositionMark, ScoreMeter } from '@/components/ui/Marks'
import { Page } from '@/components/ui/Page'
import { Empty, QueryView, Skeleton, SkeletonRows } from '@/components/ui/States'
import { NO_SCORE, Value } from '@/components/ui/Value'
import { fmtInt, fmtMetric, fmtNum, unitLabel } from '@/lib/format'
import { useDebounced } from '@/lib/useDebounced'
import { useUrlState } from '@/lib/urlState'
import type { PlayerRow } from '@/types/api'
import { PlayerCard } from './PlayerCard'
import { StyleMap } from './StyleMap'

/** Divides by two, three and four, so that the last row of cards is full. */
const PAGE_SIZE = 24
const MAX_COMPARE = 5

/** What the list can be ranked by besides the measures of the API. */
const SORTS = [
  { value: 'performance_score', label: 'Performance score' },
  { value: 'goals', label: 'Goals' },
  { value: 'xg', label: 'Expected goals' },
  { value: 'assists', label: 'Assists' },
  { value: 'xa', label: 'Expected assists' },
  { value: 'minutes', label: 'Minutes' },
  { value: 'name', label: 'Name' },
]
const VIEWS = ['cards', 'table', 'styles'] as const
type View = (typeof VIEWS)[number]

export default function PlayersPage() {
  const url = useUrlState()
  const view = VIEWS.find((item) => item === url.text('view')) ?? 'cards'
  return (
    <Page
      title="Player Intelligence"
      intro="Every player of the 2015/16 season in England, Spain, Italy and France, measured from event data."
      actions={
        <Segmented<View>
          label="View"
          value={view}
          onChange={(value) => url.set({ view: value === 'cards' ? null : value })}
          options={[
            { value: 'cards', label: 'Cards' },
            { value: 'table', label: 'Table' },
            { value: 'styles', label: 'Playing styles' },
          ]}
        />
      }
    >
      {view === 'styles' ? <StyleMap /> : <PlayerList view={view} />}
    </Page>
  )
}

function PlayerList({ view }: { view: 'cards' | 'table' }) {
  const url = useUrlState()
  const { set } = url
  const { filters } = useReference()
  const inUrl = url.text('q') ?? ''
  const [text, setText] = useState(inUrl)
  const settled = useDebounced(text.trim())
  useEffect(() => {
    if (settled !== inUrl) set({ q: settled })
    // Only typing moves the address, not the other way round.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled])

  const [picked, setPicked] = useState<PlayerRow[]>([])
  const league = url.number('league')
  const position = url.text('position')
  const style = url.text('style')
  const minutes = url.number('minutes') ?? 0
  const metric = url.text('metric')
  const sort = url.text('sort') ?? 'performance_score'
  const order = url.text('order') === 'asc' ? 'asc' : 'desc'
  const page = Math.max(1, url.number('page') ?? 1)
  const info = filters?.metrics.find((item) => item.key === metric)

  const clusters = useQuery(q.clusters())
  const styles = clusters.data?.clusters.filter((item) => !position || item.position_group === position) ?? []
  const players = useQuery(
    q.players({
      search: inUrl || undefined,
      competition_id: league,
      position_group: position,
      cluster: style,
      min_minutes: minutes || undefined,
      metrics: info ? [info.key] : undefined,
      sort,
      order,
      page,
      page_size: PAGE_SIZE,
    }),
  )

  const isPicked = (row: PlayerRow) => picked.some((item) => item.id === row.id)
  const togglePick = (row: PlayerRow) =>
    setPicked((current) => (current.some((item) => item.id === row.id) ? current.filter((item) => item.id !== row.id) : [...current, row]))

  const columns: Column<PlayerRow>[] = [
    {
      key: 'name',
      header: 'Player',
      sortKey: 'name',
      cell: (row) => (
        <span className="flex items-center gap-3">
          <input
            type="checkbox"
            className="check"
            aria-label={`Select ${row.name} for comparison`}
            checked={isPicked(row)}
            disabled={!isPicked(row) && picked.length >= MAX_COMPARE}
            onChange={() => togglePick(row)}
          />
          <Link to={`/players/${row.id}`} className="rowlink">
            {row.name}
          </Link>
        </span>
      ),
    },
    {
      key: 'team',
      header: 'Team',
      sortKey: 'team',
      cell: (row) => (
        <Link to={`/teams/${row.team.id}?season=${encodeURIComponent(row.season)}`} className="text-ink-2 hover:text-ink">
          {row.team.name}
        </Link>
      ),
    },
    { key: 'position', header: 'Pos', title: 'Position group', cell: (row) => <PositionMark group={row.position_group} /> },
    { key: 'style', header: 'Style', cell: (row) => <span className="text-ink-2">{row.cluster_label ?? '–'}</span> },
    { key: 'minutes', header: 'Min', title: 'Minutes', align: 'right', sortKey: 'minutes', cell: (row) => fmtInt(row.minutes) },
    { key: 'goals', header: 'Goals', align: 'right', sortKey: 'goals', cell: (row) => row.goals },
    { key: 'xg', header: 'xG', title: 'Expected goals', align: 'right', sortKey: 'xg', cell: (row) => fmtNum(row.xg, 1) },
    { key: 'assists', header: 'Assists', align: 'right', sortKey: 'assists', cell: (row) => row.assists },
    { key: 'xa', header: 'xA', title: 'Expected assists', align: 'right', sortKey: 'xa', cell: (row) => fmtNum(row.xa, 1) },
    ...(info
      ? [
          {
            key: 'metric',
            header: `${info.label}, ${unitLabel(info.unit)}`,
            title: info.description,
            align: 'right' as const,
            sortKey: info.key,
            cell: (row: PlayerRow) => <span className="font-semibold">{fmtMetric(row.metrics[info.key], info.unit)}</span>,
          },
        ]
      : []),
    {
      key: 'score',
      header: 'Score',
      title: 'Performance score, 0 to 100, against players in the same position',
      align: 'right',
      sortKey: 'performance_score',
      cell: (row) => (
        <Value missing={row.performance_score === null} reason={NO_SCORE}>
          <ScoreMeter value={row.performance_score ?? 0} />
        </Value>
      ),
    },
  ]
  const filtered = !!(inUrl || league || position || style || minutes || metric)
  const pick = (row: PlayerRow) => (
    <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-ink-2 has-checked:text-ink">
      <input
        type="checkbox"
        className="check"
        aria-label={`Select ${row.name} for comparison`}
        checked={isPicked(row)}
        disabled={!isPicked(row) && picked.length >= MAX_COMPARE}
        onChange={() => togglePick(row)}
      />
      Compare
    </label>
  )

  return (
    <>
      <FilterBar
        onReset={
          filtered
            ? () => {
                setText('')
                set({ q: null, league: null, position: null, style: null, minutes: null, metric: null, sort: null, order: null })
              }
            : undefined
        }
      >
        <TextField
          label="Name"
          type="search"
          className="w-full sm:w-44"
          value={text}
          placeholder="Search players"
          onChange={(event) => setText(event.target.value)}
        />
        <Select
          label="League"
          className="w-[calc(50%-0.375rem)] sm:w-36"
          value={league?.toString() ?? ''}
          onChange={(value) => set({ league: value })}
          options={[
            { value: '', label: 'All leagues' },
            ...(filters?.competitions.filter((item) => item.has_event_data).map((item) => ({ value: String(item.id), label: item.name })) ?? []),
          ]}
        />
        <Select
          label="Position"
          className="w-[calc(50%-0.375rem)] sm:w-36"
          value={position ?? ''}
          onChange={(value) => set({ position: value, style: null })}
          options={[
            { value: '', label: 'All positions' },
            { value: 'GK', label: 'Goalkeepers' },
            { value: 'DF', label: 'Defenders' },
            { value: 'MF', label: 'Midfielders' },
            { value: 'FW', label: 'Forwards' },
          ]}
        />
        <Select
          label="Style"
          className="w-full sm:w-44"
          value={style ?? ''}
          onChange={(value) => set({ style: value })}
          options={[{ value: '', label: 'All styles' }, ...styles.map((item) => ({ value: item.label, label: item.label }))]}
        />
        <Select
          label="Minutes"
          className="w-[calc(50%-0.375rem)] sm:w-36"
          value={String(minutes)}
          onChange={(value) => set({ minutes: value === '0' ? null : value })}
          options={[
            { value: '0', label: 'Any' },
            { value: '450', label: '450 or more' },
            { value: '900', label: '900 or more' },
            { value: '1800', label: '1,800 or more' },
            { value: '2700', label: '2,700 or more' },
          ]}
        />
        <Select
          label="Rank by"
          className="w-[calc(50%-0.375rem)] sm:w-48"
          value={sort}
          onChange={(value) => {
            const measure = filters?.metrics.some((item) => item.key === value)
            set({ metric: measure ? value : null, sort: value === 'performance_score' ? null : value, order: value === 'name' ? 'asc' : null })
          }}
          options={[...SORTS, ...(filters?.metrics.map((item) => ({ value: item.key, label: item.label })) ?? [])]}
        />
      </FilterBar>

      {picked.length > 0 && (
        <div className="sticky top-[calc(4.5rem+var(--inset-top))] z-20 mb-4 flex animate-pop flex-wrap items-center gap-x-4 gap-y-2 float py-2.5 pr-2.5 pl-4 text-sm">
          <span className="min-w-0 flex-1">
            {picked.map((item) => item.name).join(', ')}
            {picked.length >= MAX_COMPARE && <span className="text-ink-2"> (five is the most)</span>}
          </span>
          <Button size="sm" variant="quiet" onClick={() => setPicked([])}>
            Clear
          </Button>
          <ButtonLink size="sm" variant="primary" to={`/compare?ids=${picked.map((item) => item.id).join(',')}`}>
            Compare {picked.length === 1 ? 'with others' : picked.length}
          </ButtonLink>
        </div>
      )}

      <QueryView
        query={players}
        what="players"
        skeleton={view === 'cards' ? <CardSkeleton /> : <SkeletonRows rows={PAGE_SIZE} />}
        isEmpty={(data) => data.total === 0}
        empty={<Empty title="No players match">Try fewer filters. The data covers 2015/16 only.</Empty>}
      >
        {(data) => (
          <>
            {view === 'cards' ? (
              <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4" aria-label="Players">
                {data.items.map((row) => (
                  <li key={row.id}>
                    <PlayerCard
                      player={row}
                      highlight={info && { label: `${info.label}, ${unitLabel(info.unit)}`, value: fmtMetric(row.metrics[info.key], info.unit) }}
                      action={pick(row)}
                    />
                  </li>
                ))}
              </ul>
            ) : (
              <div className="panel px-4 py-2 sm:px-5">
                <DataTable
                  caption="Players"
                  columns={columns}
                  rows={data.items}
                  rowKey={(row) => row.id}
                  sort={{ key: sort, order }}
                  onSort={(next) => set({ sort: next.key, order: next.order === 'asc' ? 'asc' : null })}
                  isSelected={isPicked}
                />
              </div>
            )}
            <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} noun="players" onPage={(next) => set({ page: next })} />
          </>
        )}
      </QueryView>
    </>
  )
}

function CardSkeleton() {
  return (
    <div role="status" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
      <span className="sr-only">Loading</span>
      {Array.from({ length: 12 }, (_, index) => (
        <Skeleton key={index} className="h-52 rounded-lg" />
      ))}
    </div>
  )
}
