import { useMutation, useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { q } from '@/api/queries'
import { useSession } from '@/app/auth'
import { Icon } from '@/app/icons'
import { ProfileRadar } from '@/components/charts/ProfileRadar'
import { HeatScale, TouchMap } from '@/components/pitch/TouchMap'
import { ShotLegend, ShotMap } from '@/components/pitch/ShotMap'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Checkbox } from '@/components/ui/Controls'
import { DataTable } from '@/components/ui/DataTable'
import { POSITION_NAME, PositionMark, ResultLetterMark, Tag } from '@/components/ui/Marks'
import { Notice, Page, Problem, Section } from '@/components/ui/Page'
import { Monogram, Stat } from '@/components/ui/Stat'
import { Empty, ErrorNote, QueryView, Skeleton, SkeletonRows } from '@/components/ui/States'
import { askLink } from '@/features/analyst/ask'
import { ReportPanel } from '@/features/reports/ReportPanel'
import { cx } from '@/lib/cx'
import { fmtDateShort, fmtInt, fmtNum, fmtSeason, fmtShare, plural } from '@/lib/format'
import { remember, useRemember } from '@/lib/recent'
import type { PlayerDetail, PlayerMatchLog } from '@/types/api'
import { PercentileBars } from './PercentileBars'
import { ScoreDial } from './PlayerCard'
import { PointList } from './PointList'
import { RatingChart } from './RatingChart'

const BACK = { to: '/players', label: 'Player Intelligence' }

export default function PlayerPage() {
  const id = Number(useParams().id)
  const player = useQuery(q.player(id))
  if (!player.data)
    return (
      <Page title="Player" heading={false} back={BACK}>
        {player.isError ? (
          <ErrorNote error={player.error} what="this player" onRetry={() => void player.refetch()} />
        ) : (
          <div role="status">
            <span className="sr-only">Loading</span>
            <Skeleton className="h-60 w-full rounded-lg" />
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Skeleton className="h-96 rounded-lg" />
              <Skeleton className="h-96 rounded-lg" />
            </div>
          </div>
        )}
      </Page>
    )
  // The key resets the report and the filters when a similar player is opened.
  return <PlayerView key={id} player={player.data} />
}

function PlayerView({ player }: { player: PlayerDetail }) {
  const { user } = useSession()
  const report = useMutation({
    mutationFn: () => api.playerReport(player.id),
    onSuccess: () =>
      remember(user?.id, { kind: 'report', to: `/players/${player.id}`, title: player.name, note: `Scouting report, ${player.team.name}` }),
  })
  useRemember({ kind: 'player', to: `/players/${player.id}`, title: player.name, note: `${player.team.name}, ${player.position}` })
  const scored = player.performance_score !== null
  const peers = `${POSITION_NAME[player.position_group].toLowerCase()}s`
  return (
    <Page title={player.name} heading={false} back={BACK}>
      <div className="space-y-4">
        <Header player={player}>
          <Button variant="primary" busy={report.isPending} onClick={() => report.mutate()}>
            <Icon name="report" className="size-4" />
            {report.data ? 'Write the report again' : 'Write a scouting report'}
          </Button>
          <ButtonLink to={`/compare?ids=${player.id}`}>
            <Icon name="compare" className="size-4" />
            Compare
          </ButtonLink>
          <ButtonLink to={askLink(`How good was ${player.name} in ${fmtSeason(player.season)}?`)}>
            <Icon name="analyst" className="size-4" />
            Ask the analyst
          </ButtonLink>
        </Header>

        {report.isPending && (
          <section className="panel p-5" role="status">
            <p className="mb-4 text-sm text-ink-2">Writing the report from the database</p>
            <Skeleton className="h-4 w-full" />
            <Skeleton className="mt-2.5 h-4 w-11/12" />
            <Skeleton className="mt-2.5 h-4 w-3/4" />
          </section>
        )}
        {report.isError && <Problem>{toApiError(report.error).message}</Problem>}
        {report.data && (
          <section className="panel animate-page p-4 sm:p-6" aria-label="Scouting report">
            <ReportPanel report={report.data} />
          </section>
        )}
        {!scored && (
          <Notice>
            {player.name} played {fmtInt(player.minutes)} minutes. Scores, percentiles and styles need at least 900, because rates from fewer
            minutes swing too much.
          </Notice>
        )}

        {scored && (
          <div className="grid gap-4 lg:grid-cols-2">
            <Section title="Profile" note={`Percentiles among ${peers} with at least 900 minutes. Further out is better.`}>
              <ProfileRadar
                group={player.position_group}
                className="h-72 sm:h-88"
                subjects={[{ name: player.name, color: 'var(--color-accent)', metrics: player.metric_values }]}
              />
            </Section>
            <div className="grid content-stretch gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
              <Section title="Strengths">
                <PointList good lines={player.strengths} empty="Nothing stands out above the position group." />
              </Section>
              <Section title="Weaknesses">
                <PointList lines={player.weaknesses} empty="Nothing stands out below the position group." />
              </Section>
            </div>
          </div>
        )}

        <div className={cx('grid gap-4', scored && 'xl:grid-cols-2')}>
          <Section title="Season in ratings" note="From 0 to 10, computed from the actions in each match.">
            <RatingChart rows={player.match_log} name={player.name} />
          </Section>
          {scored && <ScoreSection player={player} />}
        </div>

        <Section
          title="All measures"
          note={
            scored
              ? `The bar is the percentile among ${peers} with at least 900 minutes. Longer is always better, also for turnovers and fouls. Lime is the top quarter, pink the bottom quarter.`
              : 'Season values without a comparison.'
          }
        >
          <PercentileBars metrics={player.metric_values} />
        </Section>

        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.92fr)_minmax(0,1fr)]">
          <Section title="Where they touch the ball" note="Share of touches in each zone, attacking from left to right.">
            {player.touch_grid ? (
              <>
                <TouchMap grid={player.touch_grid} label={`Touches of ${player.name} by pitch zone`} />
                <div className="mt-2">
                  <HeatScale />
                </div>
              </>
            ) : (
              <Empty title="No touches recorded" />
            )}
          </Section>
          <Shots player={player} />
        </div>

        {scored && <Similar player={player} />}

        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <Section title="Match by match">
            <MatchLog rows={player.match_log} name={player.name} />
          </Section>
          <div className="space-y-4">
            {player.hidden_value_index !== null && (
              <Section
                title="Hidden value"
                note="High when output is better than the attention a player is likely to get. It is not a market value: the data holds no transfer fees."
              >
                <p className="display text-3xl tnum">
                  {fmtNum(player.hidden_value_index, 0)}
                  <span className="font-sans text-base font-normal text-ink-3"> of 100</span>
                </p>
                <ul className="mt-3 space-y-2 text-sm text-ink-2">
                  {player.hidden_value_reasons.map((reason) => (
                    <li key={reason} className="flex gap-2.5">
                      <Icon name="insight" className="mt-0.5 size-4 shrink-0 text-cyan" />
                      {reason}
                    </li>
                  ))}
                </ul>
              </Section>
            )}
            {player.role_probabilities && <Roles roles={player.role_probabilities} position={player.position} />}
          </div>
        </div>
      </div>
    </Page>
  )
}

function Header({ player, children }: { player: PlayerDetail; children: ReactNode }) {
  const facts = [player.position, `${player.competition.name}, ${fmtSeason(player.season)}`, player.country].filter(Boolean)
  return (
    <header className="panel p-4 sm:p-6">
      <div className="flex flex-wrap items-start gap-x-5 gap-y-5">
        <Monogram name={player.name} className="size-18 text-2xl sm:size-22 sm:text-3xl" />
        <div className="min-w-[min(100%,15rem)] flex-1">
          <h1 className="text-balance">{player.name}</h1>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-2">
            <PositionMark group={player.position_group} />
            <Link to={`/teams/${player.team.id}?season=${encodeURIComponent(player.season)}`} className="link">
              {player.team.name}
            </Link>
            {facts.map((fact) => (
              <span key={fact}>{fact}</span>
            ))}
            {player.cluster_label && <Tag>{player.cluster_label}</Tag>}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">{children}</div>
        </div>
        {player.performance_score !== null && (
          <div className="flex items-center gap-3 sm:flex-col sm:gap-1">
            <ScoreDial player={player} className="size-24 text-3xl" />
            <span className="text-xs text-ink-2">Performance score</span>
          </div>
        )}
      </div>
      <dl className="mt-6 grid grid-cols-3 gap-x-4 gap-y-5 border-t border-line pt-5 sm:grid-cols-4 lg:grid-cols-7">
        <Stat label="Matches" value={fmtInt(player.matches)} note={plural(player.starts, 'start')} />
        <Stat label="Minutes" value={fmtInt(player.minutes)} />
        <Stat label="Goals" value={fmtInt(player.goals)} />
        <Stat label="Expected goals" value={fmtNum(player.xg, 1)} />
        <Stat label="Assists" value={fmtInt(player.assists)} />
        <Stat label="Expected assists" value={fmtNum(player.xa, 1)} />
        <Stat
          label="Hidden value"
          value={fmtNum(player.hidden_value_index, 0)}
          note={player.hidden_value_index === null ? 'needs 900 minutes' : 'out of 100'}
        />
      </dl>
    </header>
  )
}

function ScoreSection({ player }: { player: PlayerDetail }) {
  return (
    <Section title="How the score is made up" note="Each part is a percentile. Its weight depends on the role.">
      <table className="w-full text-sm">
        <caption className="sr-only">Parts of the performance score</caption>
        <thead>
          <tr className="text-left text-ink-2">
            <th scope="col" className="border-b border-edge py-1.5 font-medium">Part</th>
            <th scope="col" className="border-b border-edge py-1.5 text-right font-medium">Percentile</th>
            <th scope="col" className="border-b border-edge py-1.5 text-right font-medium">Weight</th>
            <th scope="col" className="w-[38%] border-b border-edge py-1.5 pl-4 font-medium">Points added</th>
          </tr>
        </thead>
        <tbody>
          {player.score_components.map((part) => (
            <tr key={part.key}>
              <th scope="row" className="border-b border-line py-2 text-left font-normal">{part.label}</th>
              <td className="border-b border-line py-2 text-right">{fmtNum(part.score, 0)}</td>
              <td className="border-b border-line py-2 text-right text-ink-2">{fmtShare(part.weight)}</td>
              <td className="border-b border-line py-2 pl-4">
                <span className="flex items-center gap-2">
                  <span aria-hidden="true" className="relative h-2.5 flex-1">
                    <span className="absolute inset-y-0 left-0 rounded-full bg-raise" style={{ width: `${part.weight * 200}%`, maxWidth: '100%' }} />
                    <span className="absolute inset-y-0 left-0 origin-left animate-grow rounded-full bg-cyan" style={{ width: `${part.contribution * 2}%`, maxWidth: '100%' }} />
                  </span>
                  <span className="tnum w-9 text-right font-semibold">{fmtNum(part.contribution, 1)}</span>
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-4 space-y-1.5 text-sm text-ink-2">
        {player.score_explanation.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
    </Section>
  )
}

function Shots({ player }: { player: PlayerDetail }) {
  const [goalsOnly, setGoalsOnly] = useState(false)
  const shots = goalsOnly ? player.shots.filter((shot) => shot.is_goal) : player.shots
  const total = player.shots.reduce((sum, shot) => sum + shot.xg, 0)
  return (
    <Section
      title="Shots"
      note={player.shots.length ? `${plural(player.shots.length, 'shot')} worth ${fmtNum(total, 1)} expected goals, ${plural(player.goals, 'goal')}.` : undefined}
      actions={player.shots.length > 0 && <Checkbox label="Goals only" checked={goalsOnly} onChange={setGoalsOnly} />}
    >
      {player.shots.length === 0 ? (
        <Empty title="No shots in this season" />
      ) : (
        <>
          <ShotMap shots={shots.map((shot) => ({ ...shot, side: 'solo' as const }))} label={`Shots of ${player.name}`} crop="attacking-half" />
          <div className="mt-2">
            <ShotLegend solo />
          </div>
        </>
      )}
    </Section>
  )
}

function MatchLog({ rows, name }: { rows: PlayerMatchLog[]; name: string }) {
  if (rows.length === 0) return <Empty title="No matches recorded" />
  return (
    <DataTable
      caption={`Matches of ${name}`}
      maxHeight="32rem"
      rows={rows}
      rowKey={(row) => row.match_id}
      initialSort={{ key: 'date', order: 'desc' }}
      columns={[
        {
          key: 'opponent',
          header: 'Opponent',
          sort: (row) => row.opponent.name,
          cell: (row) => (
            <span className="flex items-center gap-2.5">
              <ResultLetterMark result={row.result} />
              <Link to={`/matches/${row.match_id}`} className="rowlink">
                {row.opponent.name}
              </Link>
              <span className="text-xs text-ink-3">{row.is_home ? 'home' : 'away'}</span>
            </span>
          ),
        },
        { key: 'date', header: 'Date', sort: (row) => row.date, cell: (row) => <span className="text-ink-2">{fmtDateShort(row.date)}</span> },
        { key: 'minutes', header: 'Min', title: 'Minutes', align: 'right', sort: (row) => row.minutes, cell: (row) => fmtInt(row.minutes) },
        { key: 'goals', header: 'G', title: 'Goals', align: 'right', sort: (row) => row.goals, cell: (row) => row.goals || <Zero /> },
        { key: 'assists', header: 'A', title: 'Assists', align: 'right', sort: (row) => row.assists, cell: (row) => row.assists || <Zero /> },
        { key: 'xg', header: 'xG', title: 'Expected goals', align: 'right', sort: (row) => row.xg, cell: (row) => fmtNum(row.xg) },
        { key: 'xa', header: 'xA', title: 'Expected assists', align: 'right', sort: (row) => row.xa, cell: (row) => fmtNum(row.xa) },
        {
          key: 'rating',
          header: 'Rating',
          align: 'right',
          sort: (row) => row.rating,
          cell: (row) => <span className="font-semibold">{fmtNum(row.rating, 1)}</span>,
        },
      ]}
    />
  )
}
const Zero = () => <span className="text-ink-3">0</span>

function Similar({ player }: { player: PlayerDetail }) {
  const similar = useQuery(q.similar(player.id, { k: 6 }))
  return (
    <Section title="Players like this one" note="Closest profiles in the same position group, by style of play.">
      <QueryView
        query={similar}
        what="similar players"
        skeleton={<SkeletonRows rows={6} />}
        isEmpty={(rows) => rows.length === 0}
        empty={<Empty title="No comparable profile" />}
      >
        {(rows) => (
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {rows.map(({ player: other, similarity, shared_traits, differences }) => (
              <li
                key={other.id}
                className="relative flex flex-col gap-3 rounded-md border border-line bg-deck/60 p-3.5 text-sm transition-colors hover:border-rim"
              >
                <div className="flex items-start gap-3">
                  <Monogram name={other.name} />
                  <div className="min-w-0 flex-1">
                    <Link to={`/players/${other.id}`} className="font-semibold after:absolute after:inset-0 after:rounded-md">
                      {other.name}
                    </Link>
                    <p className="truncate text-xs text-ink-2">{other.team.name}</p>
                  </div>
                  <span className="text-right" title="Similarity of the two profiles, 0 to 100">
                    <span className="block display text-lg leading-5 tnum">{fmtNum(similarity * 100, 0)}</span>
                    <span className="text-xs text-ink-3">alike</span>
                  </span>
                </div>
                <p className="text-xs text-ink-2">
                  {shared_traits.slice(0, 2).join('. ')}
                  {differences[0] && <span className="text-ink-3">. {differences[0]}</span>}
                </p>
                <Link to={`/compare?ids=${player.id},${other.id}`} className="relative z-10 mt-auto self-start text-xs link">
                  Compare the two
                </Link>
              </li>
            ))}
          </ul>
        )}
      </QueryView>
    </Section>
  )
}

function Roles({ roles, position }: { roles: Record<string, number>; position: string }) {
  const rows = Object.entries(roles)
    .sort(([, a], [, b]) => b - a)
    .slice(0, 5)
  return (
    <Section title="Role read from the touch map" note={`A neural network guesses the role from touches alone, without seeing the name. Listed position: ${position}.`}>
      <ul className="space-y-1.5 text-sm">
        {rows.map(([role, share]) => (
          <li key={role} className="flex items-center gap-3">
            <span className="w-32 shrink-0 sm:w-44">{role}</span>
            <span aria-hidden="true" className="h-2 flex-1 rounded-full bg-raise">
              <span className="block h-full origin-left animate-grow rounded-full bg-cyan" style={{ width: `${share * 100}%` }} />
            </span>
            <span className="tnum w-10 text-right">{fmtShare(share)}</span>
          </li>
        ))}
      </ul>
    </Section>
  )
}
