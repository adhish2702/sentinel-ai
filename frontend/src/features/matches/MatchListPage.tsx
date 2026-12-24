import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { useReference } from '@/app/preferences'
import { q } from '@/api/queries'
import { Combobox } from '@/components/ui/Combobox'
import { Checkbox, FilterBar, Select } from '@/components/ui/Controls'
import { DataTable, Pagination, type Column } from '@/components/ui/DataTable'
import { Page } from '@/components/ui/Page'
import { Empty, QueryView, SkeletonRows } from '@/components/ui/States'
import { NO_EVENTS, Value } from '@/components/ui/Value'
import { cx } from '@/lib/cx'
import { fmtDate, fmtNum, fmtSeason } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { MatchRow } from '@/types/api'

const PAGE_SIZE = 25

export default function MatchListPage() {
  const url = useUrlState()
  const { filters } = useReference()
  const [teamSearch, setTeamSearch] = useState('')
  const league = url.number('league')
  const season = url.text('season')
  const team = url.number('team')
  const events = url.text('events') === '1'
  const page = Math.max(1, url.number('page') ?? 1)

  const teams = useQuery(q.teams({ competition_id: league, season }))
  const selectedTeam = teams.data?.find((item) => item.id === team)
  const matches = useQuery(
    q.matches({
      competition_id: league,
      season,
      team_id: team,
      has_events: events || undefined,
      page,
      page_size: PAGE_SIZE,
    }),
  )
  const options = (teams.data ?? []).filter((item) => item.name.toLowerCase().includes(teamSearch.trim().toLowerCase()))

  const columns: Column<MatchRow>[] = [
    {
      key: 'match',
      header: 'Match',
      cell: (row) => (
        <Link to={`/matches/${row.id}`} className="inline-flex items-center gap-2.5 rowlink">
          <span className={cx(row.result === 'A' && 'font-normal text-ink-2')}>{row.home_team.name}</span>
          <span className="rounded-sm bg-raise px-1.5 leading-6">
            {row.home_goals}
            <span aria-hidden="true" className="px-1 text-ink-3">–</span>
            <span className="sr-only"> to </span>
            {row.away_goals}
          </span>
          <span className={cx(row.result === 'H' && 'font-normal text-ink-2')}>{row.away_team.name}</span>
        </Link>
      ),
    },
    {
      key: 'xg',
      header: 'xG',
      title: 'Expected goals, home and away',
      align: 'right',
      cell: (row) => (
        <Value missing={row.home_xg === null || row.away_xg === null} reason={NO_EVENTS}>
          {fmtNum(row.home_xg)} <span className="text-ink-3">to</span> {fmtNum(row.away_xg)}
        </Value>
      ),
    },
    { key: 'date', header: 'Date', align: 'right', cell: (row) => <span className="text-ink-2">{fmtDate(row.date)}</span> },
    { key: 'league', header: 'League', cell: (row) => <span className="text-ink-2">{row.competition.name}</span> },
    { key: 'season', header: 'Season', cell: (row) => <span className="text-ink-2">{fmtSeason(row.season)}</span> },
  ]

  return (
    <Page
      title="Match analysis"
      intro="Every result since 2010/11. Matches from 2015/16 in four leagues also carry shots, passes and touches."
    >
      <FilterBar
        onReset={url.params.size > 0 ? () => url.set({ league: null, season: null, team: null, events: null }) : undefined}
      >
        <Select
          label="League"
          className="w-full sm:w-44"
          value={league?.toString() ?? ''}
          onChange={(value) => url.set({ league: value, team: null })}
          options={[
            { value: '', label: 'All leagues' },
            ...(filters?.competitions.map((item) => ({ value: String(item.id), label: item.name })) ?? []),
          ]}
        />
        <Select
          label="Season"
          className="w-full sm:w-40"
          value={season ?? ''}
          onChange={(value) => url.set({ season: value })}
          options={[
            { value: '', label: 'All seasons' },
            ...(filters?.seasons.map((item) => ({ value: item, label: fmtSeason(item) })) ?? []),
          ]}
        />
        <Combobox
          label="Team"
          className="w-full sm:w-60"
          placeholder="Any team"
          selectedText={selectedTeam?.name}
          query={teamSearch}
          onQuery={setTeamSearch}
          items={options.slice(0, 60)}
          itemKey={(item) => item.id}
          renderItem={(item) => (
            <span className="flex justify-between gap-3">
              {item.name} <span className="text-ink-3">{item.country}</span>
            </span>
          )}
          loading={teams.isPending}
          onSelect={(item) => url.set({ team: item.id })}
        />
        <Checkbox label="With event data only" checked={events} onChange={(value) => url.set({ events: value ? 1 : null })} />
      </FilterBar>

      <QueryView
        query={matches}
        what="matches"
        skeleton={<SkeletonRows rows={PAGE_SIZE} />}
        isEmpty={(data) => data.items.length === 0}
        empty={
          <Empty title="No matches fit these filters">
            {events && season && season !== '2015/2016'
              ? 'Event data covers 2015/16 only. Clear the season or the event filter.'
              : 'Clear a filter to see more.'}
          </Empty>
        }
      >
        {(data) => (
          <>
            <DataTable caption="Matches" columns={columns} rows={data.items} rowKey={(row) => row.id} />
            <Pagination page={data.page} pageSize={data.page_size} total={data.total} noun="matches" onPage={(next) => url.set({ page: next })} />
          </>
        )}
      </QueryView>
    </Page>
  )
}
