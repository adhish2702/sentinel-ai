import { useQueries, useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Icon } from '@/app/icons'
import { useReference } from '@/app/preferences'
import { q } from '@/api/queries'
import { PitchBar } from '@/components/charts/ProbabilityBar'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { PositionMark } from '@/components/ui/Marks'
import { Page, Section } from '@/components/ui/Page'
import { Stat } from '@/components/ui/Stat'
import { Empty, ErrorNote, QueryView, Skeleton, SkeletonRows } from '@/components/ui/States'
import { fmtDate, fmtInt, fmtMetric, fmtNum, fmtPct, fmtSeason, unitLabel } from '@/lib/format'
import { isPartialSeason } from '@/lib/season'
import { useUrlState } from '@/lib/urlState'
import { MatchLine } from '@/features/matches/MatchLine'
import type { Competition, DashboardSummary, Filters, PlayerRow } from '@/types/api'
import { Activity } from './Activity'
import { AttackDefence } from './AttackDefence'
import { Contributors } from './Contributors'
import { Headline, Welcome } from './Headline'
import { Insights } from './Insights'
import { LeagueTable } from './LeagueTable'
import { ModelSummary } from './ModelSummary'
import { OutcomeTrend } from './OutcomeTrend'
import { StandingsTable } from './StandingsTable'
import { TrendChart } from './TrendChart'

const ALL = 'all'
const DEFAULT_METRIC = 'npxg_p90'
const ATTACK_NOTE = 'Goals scored and conceded per match. Up and to the right is better on both counts.'

function useDashboardScope() {
  const url = useUrlState()
  const reference = useReference()
  const leagueParam = url.text('league')
  const seasonParam = url.text('season')
  const competitionId =
    leagueParam === ALL ? undefined : (url.number('league') ?? (leagueParam ? undefined : reference.defaultCompetition))
  const season = seasonParam === ALL ? undefined : (seasonParam ?? reference.defaultSeason)
  return { ...reference, url, competitionId, season, isAllSeasons: seasonParam === ALL }
}

export default function DashboardPage() {
  const { filters, error, refetch, url, competitionId, season, isAllSeasons, eventSeason } = useDashboardScope()
  const league = filters?.competitions.find((item) => item.id === competitionId)
  const scope = { competition_id: competitionId, season }
  const ready = !!filters

  const summary = useQuery({ ...q.summary(scope), enabled: ready })
  const recent = useQuery({ ...q.recentMatches({ ...scope, limit: 10 }), enabled: ready })
  const comparison = useQuery({ ...q.leagueComparison(season), enabled: ready })
  const trends = useQuery(q.trends())

  if (error && !filters)
    return (
      <Page title="Overview">
        <ErrorNote error={error} what="the dashboard" onRetry={() => void refetch()} />
      </Page>
    )

  const partial = season && filters ? isPartialSeason(season, filters.data_through) : false
  const partialSeasons = filters?.seasons.filter((item) => isPartialSeason(item, filters.data_through)) ?? []
  const scopeName = `${league?.name ?? 'Five leagues'}, ${season ? fmtSeason(season) : 'every season since 2010/11'}`
  const whole = trends.data?.filter((point) => !partialSeasons.includes(point.season))
  const leftOut = partialSeasons[0] && `${fmtSeason(partialSeasons[0])} is left out: it has only just begun.`

  const latest = (
    <Section
      title="Latest matches"
      note={scopeName}
      actions={
        <Link
          to={`/matches?${new URLSearchParams({ ...(league && { league: String(league.id) }), ...(season && { season }) })}`}
          className="text-sm link"
        >
          All matches
        </Link>
      }
    >
      <QueryView
        query={recent}
        what="recent matches"
        skeleton={<SkeletonRows rows={10} />}
        isEmpty={(rows) => rows.length === 0}
        empty={<Empty title="No matches in this scope">Pick another season or league.</Empty>}
      >
        {(rows) => rows.map((match) => <MatchLine key={match.id} match={match} showYear={!season} />)}
      </QueryView>
    </Section>
  )

  return (
    <Page title="Overview" heading={false}>
      <Welcome />
      <div className="space-y-4">
        <Headline />

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.75fr)_minmax(0,1fr)]">
          <Section
            title="Match outcomes"
            note={filters && `${scopeName}${partial ? ', in progress' : ''}. Results to ${fmtDate(filters.data_through)}.`}
            actions={
              <div className="flex w-full gap-2.5 sm:w-auto">
                <Select
                  label="League"
                  hideLabel
                  className="min-w-0 flex-1 sm:w-40"
                  value={competitionId?.toString() ?? ALL}
                  onChange={(value) => url.set({ league: value })}
                  options={[
                    { value: ALL, label: 'All leagues' },
                    ...(filters?.competitions.map((item) => ({ value: String(item.id), label: item.name })) ?? []),
                  ]}
                />
                <Select
                  label="Season"
                  hideLabel
                  className="min-w-0 flex-1 sm:w-40"
                  value={season ?? ALL}
                  onChange={(value) => url.set({ season: value })}
                  options={[
                    { value: ALL, label: 'All seasons' },
                    ...(filters?.seasons.map((item) => ({
                      value: item,
                      label: `${fmtSeason(item)}${partialSeasons.includes(item) ? ' (in progress)' : ''}`,
                    })) ?? []),
                  ]}
                />
              </div>
            }
          >
            <QueryView query={summary} what="the summary" skeleton={<SummarySkeleton />}>
              {(data) => (
                <Summary
                  data={data}
                  eventSeason={eventSeason}
                  onEventSeason={() => url.set({ season: eventSeason, league: league?.has_event_data === false ? ALL : url.text('league') })}
                />
              )}
            </QueryView>
          </Section>
          <Insights />
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Section title="Outcome trends" note={`${league?.name ?? 'Five leagues together'}, season by season. ${leftOut ?? ''}`}>
            <QueryView query={trends} what="season trends" skeleton={<Skeleton className="h-80 w-full" />}>
              {() => (
                <OutcomeTrend
                  points={(whole ?? []).filter((point) => competitionId === undefined || point.competition_id === competitionId)}
                  scope={league?.name ?? 'five leagues'}
                />
              )}
            </QueryView>
          </Section>
          <Contributors league={league} />
        </div>

        {league && season ? (
          <LeagueStandings league={league} season={season}>
            {latest}
          </LeagueStandings>
        ) : (
          <>
            <TopOfTables filters={filters} season={season} league={league} isAllSeasons={isAllSeasons} />
            <div className="grid gap-4 xl:grid-cols-2">
              {latest}
              <Activity />
            </div>
          </>
        )}

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
          <Section title="Across seasons" note="One league against the others.">
            <QueryView query={trends} what="season trends" skeleton={<Skeleton className="h-80 w-full" />}>
              {() => (
                <TrendChart
                  key={competitionId ?? ALL}
                  points={whole ?? []}
                  highlighted={competitionId}
                  metric={url.text('trend') ?? 'goals_per_match'}
                  onMetric={(trend) => url.set({ trend })}
                />
              )}
            </QueryView>
          </Section>
          <ModelSummary />
        </div>
        {league && season && <Activity wide />}

        <Section
          title="League comparison"
          note={`${season ? fmtSeason(season) : 'All seasons'}. The dot places each league between the lowest and the highest of the five.`}
        >
          <QueryView query={comparison} what="the league comparison" skeleton={<SkeletonRows rows={5} />}>
            {(rows) => <LeagueTable rows={rows} selected={competitionId} onSelect={(id) => url.set({ league: id })} />}
          </QueryView>
        </Section>
        <TopPlayers filters={filters} league={league} eventSeason={eventSeason} />
      </div>
    </Page>
  )
}

function Summary({ data, eventSeason, onEventSeason }: { data: DashboardSummary; eventSeason?: string; onEventSeason: () => void }) {
  return (
    <>
      <PitchBar
        value={{ home: data.home_win_pct / 100, draw: data.draw_pct / 100, away: data.away_win_pct / 100 }}
        labels={{ home: 'Home wins', draw: 'Draws', away: 'Away wins' }}
        size="hero"
      />
      <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 border-t border-line pt-4 sm:grid-cols-4">
        <Stat label="Matches" value={fmtInt(data.matches)} note={`${fmtInt(data.teams)} teams`} />
        <Stat label="Goals per match" value={fmtNum(data.goals_per_match)} note={`${fmtInt(data.goals)} goals`} />
        <Stat label="Both teams scored" value={fmtPct(data.both_scored_pct, 0)} note="of matches" />
        {data.event_matches > 0 ? (
          <Stat label="xG per match" value={fmtNum(data.xg_per_match)} note={`${fmtNum(data.shots_per_match, 1)} shots, ${fmtNum(data.cards_per_match, 1)} cards`} />
        ) : (
          <Stat label="Three goals or more" value={fmtPct(data.over_2_5_pct, 0)} note="of matches" />
        )}
      </dl>
      {data.event_matches === 0 && eventSeason && (
        <p className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-ink-2">
          Shots, xG and cards exist for {fmtSeason(eventSeason)} only.
          <Button size="sm" onClick={onEventSeason}>
            Go to {fmtSeason(eventSeason)}
          </Button>
        </p>
      )}
    </>
  )
}

function SummarySkeleton() {
  return (
    <div role="status">
      <span className="sr-only">Loading the summary</span>
      <Skeleton className="h-32 w-full rounded-[14px] sm:h-60 lg:h-72" />
      <div className="mt-12 grid grid-cols-2 gap-6 sm:grid-cols-4">
        {[0, 1, 2, 3].map((index) => (
          <Skeleton key={index} className="h-14" />
        ))}
      </div>
    </div>
  )
}

function LeagueStandings({ league, season, children }: { league: Competition; season: string; children: ReactNode }) {
  const standings = useQuery(q.standings(league.id, season))
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
      <Section title={`${league.name} table`} note="Points come from results. Points deducted by the league are not included.">
        <QueryView
          query={standings}
          what="the table"
          skeleton={<SkeletonRows rows={20} />}
          isEmpty={(rows) => rows.length === 0}
          empty={
            <Empty title={`No ${league.name} results for ${fmtSeason(season)}`}>
              The open results start in 2012/13 for Spain, 2013/14 for Italy and 2014/15 for France.
            </Empty>
          }
        >
          {(rows) => <StandingsTable rows={rows} season={season} league={league.name} />}
        </QueryView>
      </Section>
      <div className="grid gap-4">
        <Section title="Team performance" note={ATTACK_NOTE}>
          <QueryView
            query={standings}
            what="the teams"
            skeleton={<Skeleton className="h-72 w-full" />}
            isEmpty={(rows) => rows.length === 0}
            empty={<Empty title="No results held for this season" />}
          >
            {(rows) => <AttackDefence tables={[rows]} season={season} scope={`${league.name} ${fmtSeason(season)}`} />}
          </QueryView>
        </Section>
        {children}
      </div>
    </div>
  )
}

function TopOfTables({
  filters,
  season,
  league,
  isAllSeasons,
}: {
  filters?: Filters
  season?: string
  league?: Competition
  isAllSeasons: boolean
}) {
  const { set } = useUrlState()
  const tables = useQueries({
    queries: season && filters ? filters.competitions.map((item) => q.standings(item.id, season)) : [],
  })
  if (isAllSeasons || !season)
    return (
      <Section title={league ? `${league.name} table` : 'League tables'}>
        {filters ? (
          <Empty title="Tables belong to one season">Choose a season above to see them.</Empty>
        ) : (
          <SkeletonRows rows={12} />
        )}
      </Section>
    )
  const loaded = tables.map((table) => table.data ?? [])
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <Section title="Team performance" note={ATTACK_NOTE}>
        {tables.some((table) => table.isPending) ? <Skeleton className="h-80 w-full" /> : <AttackDefence tables={loaded} season={season} scope={`five leagues, ${fmtSeason(season)}`} />}
      </Section>
      <Section title="Top of each table" note="Choose a league to see its full table.">
        <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
          {filters?.competitions.map((item, index) => {
            const table = tables[index]
            return (
              <div key={item.id}>
                <button type="button" onClick={() => set({ league: item.id })} className="mb-1 inline-flex items-center gap-1 text-sm font-semibold transition-colors hover:text-accent">
                  {item.name}
                  <Icon name="right" className="size-3 text-ink-3" />
                </button>
                {table?.isError && <ErrorNote error={table.error} onRetry={() => void table.refetch()} />}
                {table?.isPending && <SkeletonRows rows={3} />}
                {table?.data?.length === 0 && <p className="py-2 text-sm text-ink-2">No results held for this season.</p>}
                <ol>
                  {table?.data?.slice(0, 3).map((row) => (
                    <li key={row.team.id} className="flex h-9 items-center gap-3 border-b border-line text-sm last:border-b-0">
                      <span className="tnum w-4 text-ink-3">{row.position}</span>
                      <Link to={`/teams/${row.team.id}?season=${encodeURIComponent(season)}`} className="min-w-0 flex-1 truncate rowlink">
                        {row.team.name}
                      </Link>
                      <span className="tnum w-7 text-right font-bold">{row.points}</span>
                    </li>
                  ))}
                </ol>
              </div>
            )
          })}
        </div>
      </Section>
    </div>
  )
}

function TopPlayers({ filters, league, eventSeason }: { filters?: Filters; league?: Competition; eventSeason?: string }) {
  const url = useUrlState()
  const metric = url.text('metric') ?? DEFAULT_METRIC
  const position = url.text('position')
  const covered = league?.has_event_data !== false
  const players = useQuery({
    ...q.topPlayers({ metric, competition_id: league?.id, position_group: position, limit: 10 }),
    enabled: !!filters && covered,
  })
  const info = filters?.metrics.find((item) => item.key === metric)
  const special: Record<string, string> = { performance_score: 'Performance score', goals: 'Goals', assists: 'Assists' }
  const label = info?.label ?? special[metric] ?? metric

  const columns: Column<PlayerRow>[] = [
    {
      key: 'name',
      header: 'Player',
      cell: (row, index) => (
        <span className="flex items-center gap-3">
          <span className="tnum w-4 text-right text-ink-3">{index + 1}</span>
          <Link to={`/players/${row.id}`} className="rowlink">
            {row.name}
          </Link>
        </span>
      ),
    },
    { key: 'team', header: 'Team', cell: (row) => <span className="text-ink-2">{row.team.name}</span> },
    { key: 'position', header: 'Pos', title: 'Position group', cell: (row) => <PositionMark group={row.position_group} /> },
    { key: 'minutes', header: 'Min', title: 'Minutes', align: 'right', cell: (row) => <span className="text-ink-2">{fmtInt(row.minutes)}</span> },
    {
      key: 'value',
      header: info ? `${label}, ${unitLabel(info.unit)}` : label,
      align: 'right',
      cell: (row) => {
        const own: Record<string, number | null> = { performance_score: row.performance_score, goals: row.goals, assists: row.assists }
        const value = metric in own ? own[metric] : row.metrics[metric]
        return <span className="font-semibold">{fmtMetric(value, info?.unit ?? 'total')}</span>
      },
    },
  ]

  return (
    <Section title="Leading players" note={`${eventSeason ? fmtSeason(eventSeason) : '2015/16'} only, the season with event data. Rates need 900 minutes.`}
      actions={
        <div className="flex w-full flex-wrap gap-2.5 sm:w-auto">
          <Select
            label="Rank by"
            hideLabel
            className="w-52"
            value={metric}
            onChange={(value) => url.set({ metric: value === DEFAULT_METRIC ? null : value })}
            options={[
              ...Object.entries(special).map(([value, text]) => ({ value, label: text })),
              ...(filters?.metrics.map((item) => ({ value: item.key, label: item.label })) ?? []),
            ]}
          />
          <Select
            label="Position"
            hideLabel
            className="w-40"
            value={position ?? ''}
            onChange={(value) => url.set({ position: value })}
            options={[
              { value: '', label: 'All positions' },
              { value: 'GK', label: 'Goalkeepers' },
              { value: 'DF', label: 'Defenders' },
              { value: 'MF', label: 'Midfielders' },
              { value: 'FW', label: 'Forwards' },
            ]}
          />
        </div>
      }
    >
      {!covered ? (
        <Empty title={`No player data for the ${league?.name}`}>
          The open event data for 2015/16 covers the Premier League, La Liga, Serie A and Ligue 1.
        </Empty>
      ) : (
        <QueryView
          query={players}
          what="players"
          skeleton={<SkeletonRows rows={10} />}
          isEmpty={(rows) => rows.length === 0 || (metric === 'performance_score' && rows.every((row) => row.performance_score === null))}
          empty={
            <Empty title={metric === 'performance_score' ? 'Scores have not been calculated yet' : 'No players match'}>
              {metric === 'performance_score'
                ? 'They appear once the player model has been trained. The measured statistics are available now.'
                : 'Try another measure or position.'}
            </Empty>
          }
        >
          {(rows) => <DataTable caption={`Leading players by ${label}`} columns={columns} rows={rows} rowKey={(row) => row.id} />}
        </QueryView>
      )}
    </Section>
  )
}
