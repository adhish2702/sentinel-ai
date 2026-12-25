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
import { Score } from './MatchLine'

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
        <Link to={`/matches/${row.id}`} className="rowlink">
          <span className="hidden grid-cols-[minmax(0,11.5rem)_auto_minmax(0,11.5rem)] items-center gap-2.5 md:inline-grid">
            <span className={cx('truncate text-right', row.result !== 'H' && 'font-normal text-ink-2')}>{row.home_team.name}</span>
            <Score home={row.home_goals} away={row.away_goals} />
            <span className={cx('truncate', row.result !== 'A' && 'font-normal text-ink-2')}>{row.away_team.name}</span>
          </span>
          {/* A phone has no room for both names on one line. */}
          <span className="grid w-42 grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-0.5 py-1.5 md:hidden">
            <span className={cx('truncate', row.result !== 'H' && 'font-normal text-ink-2')}>{row.home_team.name}</span>
            <span className="tnum">{row.home_goals}</span>
            <span className={cx('truncate', row.result !== 'A' && 'font-normal text-ink-2')}>{row.away_team.name}</span>
            <span className="tnum">{row.away_goals}</span>
          </span>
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
      title="Match Intelligence"
      intro="Every result since 2010/11. Matches from 2015/16 in four leagues also carry shots, passes and touches."
    >
      <FilterBar
        onReset={url.params.size > 0 ? () => url.set({ league: null, season: null, team: null, events: null }) : undefined}
      >
        <Select
          label="League"
          className="w-[calc(50%-0.375rem)] sm:w-44"
          value={league?.toString() ?? ''}
          onChange={(value) => url.set({ league: value, team: null })}
          options={[
            { value: '', label: 'All leagues' },
            ...(filters?.competitions.map((item) => ({ value: String(item.id), label: item.name })) ?? []),
          ]}
        />
        <Select
          label="Season"
          className="w-[calc(50%-0.375rem)] sm:w-40"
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

      <div className="panel px-4 pt-2 pb-4 sm:px-5">
        <QueryView
          query={matches}
          what="matches"
          skeleton={<SkeletonRows rows={PAGE_SIZE} />}
          isEmpty={(data) => data.items.length === 0}
          empty={
            <Empty icon="matches" title="No matches fit these filters">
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
      </div>
    </Page>
  )
}
