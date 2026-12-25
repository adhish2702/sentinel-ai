import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { q } from '@/api/queries'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Select } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { FormStrip, PositionMark, ScoreMeter } from '@/components/ui/Marks'
import { Notice, Page, Section } from '@/components/ui/Page'
import { Stat } from '@/components/ui/Stat'
import { Empty, ErrorNote, Skeleton, SkeletonRows } from '@/components/ui/States'
import { NO_SCORE, Value } from '@/components/ui/Value'
import { MatchLine } from '@/features/matches/MatchLine'
import { fmtInt, fmtNum, fmtPct, fmtSeason, fmtSigned } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { PlayerRow, TeamDetail } from '@/types/api'
import { EloChart } from './EloChart'

const ordinal = (n: number) => {
  const tail = n % 100 >= 11 && n % 100 <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')
  return `${n}${tail}`
}

const AVERAGES: { key: string; label: string; digits: number; unit?: string }[] = [
  { key: 'xg', label: 'Expected goals', digits: 2 },
  { key: 'xg_against', label: 'Expected goals conceded', digits: 2 },
  { key: 'shots', label: 'Shots', digits: 1 },
  { key: 'shots_on_target', label: 'Shots on target', digits: 1 },
  { key: 'possession', label: 'Possession', digits: 0, unit: '%' },
  { key: 'corners', label: 'Corners', digits: 1 },
  { key: 'fouls', label: 'Fouls', digits: 1 },
]

export default function TeamPage() {
  const id = Number(useParams().id)
  const url = useUrlState()
  const team = useQuery(q.team(id, url.text('season')))
  const data = team.data

  if (!data)
    return (
      <Page title="Team" heading={false}>
        {team.isError ? (
          <ErrorNote error={team.error} what="this team" onRetry={() => void team.refetch()} />
        ) : (
          <div role="status">
            <span className="sr-only">Loading</span>
            <Skeleton className="h-9 w-72" />
            <Skeleton className="mt-6 h-24 w-full" />
            <SkeletonRows rows={10} className="mt-8" />
          </div>
        )}
      </Page>
    )
  return <TeamView data={data} dimmed={team.isPlaceholderData} onSeason={(season) => url.set({ season })} />
}

function TeamView({ data, dimmed, onSeason }: { data: TeamDetail; dimmed: boolean; onSeason: (season: string) => void }) {
  const { team, competition, standing, season } = data
  const hasEvents = Object.values(data.averages).some((value) => value !== null)
  const eventSeason = data.seasons.find((item) => item === '2015/2016')
  return (
    <Page
      title={team.name}
      back={{ to: `/matches?team=${team.id}`, label: 'Match Intelligence' }}
      intro={
        <>
          {competition.name}, {fmtSeason(season)}: {ordinal(standing.position)} with {standing.points} points from {standing.played}{' '}
          matches.
        </>
      }
      actions={
        <div className="flex flex-wrap items-end gap-3">
          <Select
            label="Season"
            className="w-40"
            value={season}
            onChange={onSeason}
            options={data.seasons.map((item) => ({ value: item, label: fmtSeason(item) }))}
          />
          <ButtonLink to={`/predict?home=${team.id}`} variant="primary">
            Predict a match
          </ButtonLink>
        </div>
      }
    >
      <div className={dimmed ? 'opacity-55 transition-opacity' : 'transition-opacity'} aria-busy={dimmed}>
        <dl className="mb-4 grid grid-cols-2 gap-x-6 gap-y-5 panel p-4 sm:grid-cols-3 sm:p-5 lg:grid-cols-6">
          <Stat big label="League position" value={ordinal(standing.position)} />
          <Stat big label="Points" value={fmtInt(standing.points)} />
          <Stat big label="Won" value={standing.played ? fmtPct((100 * standing.won) / standing.played, 0) : '–'} />
          <Stat big label="Goals scored" value={fmtInt(standing.goals_for)} />
          <Stat big label="Goals conceded" value={fmtInt(standing.goals_against)} />
          <div className="flex flex-col justify-between gap-2">
            <dt className="order-last text-xs text-ink-2">Last five, oldest first</dt>
            <dd className="flex h-10 items-center">
              <FormStrip form={standing.form} />
            </dd>
          </div>
        </dl>
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <div className="grid content-start gap-4">
            <Section title="Results">
              <RecordTable data={data} />
            </Section>
            <Section title="Per match" note={hasEvents ? `Averages of ${team.name} in league matches this season, from event data.` : undefined}>
              {hasEvents ? (
                <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
                  {AVERAGES.map(({ key, label, digits, unit }) => (
                    <Stat key={key} label={label} value={`${fmtNum(data.averages[key], digits)}${unit ?? ''}`} />
                  ))}
                </dl>
              ) : (
                <Notice>
                  <span className="flex flex-wrap items-center gap-x-4 gap-y-2">
                    Shots, expected goals and possession exist for 2015/16 only{competition.has_event_data ? '.' : ', and not for this league.'}
                    {competition.has_event_data && eventSeason && (
                      <Button size="sm" onClick={() => onSeason(eventSeason)}>
                        Go to {fmtSeason(eventSeason)}
                      </Button>
                    )}
                  </span>
                </Notice>
              )}
            </Section>
          </div>
          <Section title="Strength over time" note="Elo rating after every league match since 2010/11. The dashed line at 1,500 is the league average.">
            <EloChart points={data.elo_history} team={team.name} />
          </Section>
        </div>

        <div className="mt-4 grid items-start gap-4 xl:grid-cols-2">
          <Section
            title="Latest matches"
            actions={
              <Link to={`/matches?${new URLSearchParams({ season, team: String(team.id) })}`} className="text-sm link">
                All matches
              </Link>
            }
          >
            {data.recent_matches.map((match) => (
              <MatchLine key={match.id} match={match} />
            ))}
          </Section>
          <Section title="Leading players" note="By performance score. Player data covers 2015/16.">
            <TopPlayers rows={data.top_players} />
          </Section>
        </div>
      </div>
    </Page>
  )
}

function RecordTable({ data }: { data: TeamDetail }) {
  const { standing: s, home_record: home, away_record: away } = data
  const total = { played: s.played, won: s.won, drawn: s.drawn, lost: s.lost, goals_for: s.goals_for, goals_against: s.goals_against }
  const rows = [
    { name: 'Home', ...home },
    { name: 'Away', ...away },
    { name: 'All', ...total },
  ] as ({ name: string } & Record<string, number | string>)[]
  const n = (row: (typeof rows)[number], key: string) => Number(row[key] ?? 0)
  const points = (row: (typeof rows)[number]) => 3 * n(row, 'won') + n(row, 'drawn')
  const column = (key: string, header: string, title: string): Column<(typeof rows)[number]> => ({
    key,
    header,
    title,
    align: 'right',
    cell: (row) => fmtInt(n(row, key)),
  })
  return (
    <DataTable
      caption={`Home and away record of ${data.team.name}`}
      rows={rows}
      rowKey={(row) => row.name}
      columns={[
        { key: 'name', header: '', cell: (row) => row.name },
        column('played', 'P', 'Played'),
        column('won', 'W', 'Won'),
        column('drawn', 'D', 'Drawn'),
        column('lost', 'L', 'Lost'),
        column('goals_for', 'GF', 'Goals for'),
        column('goals_against', 'GA', 'Goals against'),
        {
          key: 'gd',
          header: 'GD',
          title: 'Goal difference',
          align: 'right',
          cell: (row) => fmtSigned(n(row, 'goals_for') - n(row, 'goals_against'), 0),
        },
        { key: 'points', header: 'Pts', title: 'Points', align: 'right', cell: (row) => <span className="font-bold">{points(row)}</span> },
        {
          key: 'won_share',
          header: 'Won',
          title: 'Share of matches won',
          align: 'right',
          cell: (row) => (n(row, 'played') ? fmtPct((100 * n(row, 'won')) / n(row, 'played'), 0) : '–'),
        },
      ]}
    />
  )
}

function TopPlayers({ rows }: { rows: PlayerRow[] }) {
  if (rows.length === 0)
    return <Empty title="No player data for this season">Individual statistics exist for 2015/16 in England, Spain, Italy and France.</Empty>
  return (
    <DataTable
      caption="Leading players"
      rows={rows}
      rowKey={(row) => row.id}
      columns={[
        {
          key: 'name',
          header: 'Player',
          cell: (row) => (
            <Link to={`/players/${row.id}`} className="rowlink">
              {row.name}
            </Link>
          ),
        },
        { key: 'position', header: 'Pos', title: 'Position group', cell: (row) => <PositionMark group={row.position_group} /> },
        { key: 'minutes', header: 'Min', title: 'Minutes', align: 'right', cell: (row) => fmtInt(row.minutes), sort: (row) => row.minutes },
        { key: 'goals', header: 'Goals', align: 'right', cell: (row) => row.goals, sort: (row) => row.goals },
        { key: 'assists', header: 'Assists', align: 'right', cell: (row) => row.assists, sort: (row) => row.assists },
        {
          key: 'score',
          header: 'Score',
          title: 'Performance score, 0 to 100',
          align: 'right',
          sort: (row) => row.performance_score,
          cell: (row) => (
            <Value missing={row.performance_score === null} reason={NO_SCORE}>
              <ScoreMeter value={row.performance_score ?? 0} />
            </Value>
          ),
        },
      ]}
    />
  )
}
