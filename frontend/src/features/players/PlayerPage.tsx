import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { q } from '@/api/queries'
import { HeatScale, TouchMap } from '@/components/pitch/TouchMap'
import { ShotLegend, ShotMap } from '@/components/pitch/ShotMap'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Checkbox } from '@/components/ui/Controls'
import { DataTable } from '@/components/ui/DataTable'
import { POSITION_NAME, PositionMark, ResultLetterMark } from '@/components/ui/Marks'
import { Notice, Page, Section } from '@/components/ui/Page'
import { Empty, ErrorNote, QueryView, Skeleton, SkeletonRows } from '@/components/ui/States'
import { ReportPanel } from '@/features/reports/ReportPanel'
import { fmtDateShort, fmtInt, fmtNum, fmtSeason, fmtShare, plural } from '@/lib/format'
import type { PlayerDetail, PlayerMatchLog } from '@/types/api'
import { PercentileBars } from './PercentileBars'

export default function PlayerPage() {
  const id = Number(useParams().id)
  const player = useQuery(q.player(id))
  if (!player.data)
    return (
      <Page title="Player" heading={false}>
        {player.isError ? (
          <ErrorNote error={player.error} what="this player" onRetry={() => void player.refetch()} />
        ) : (
          <div role="status">
            <span className="sr-only">Loading</span>
            <Skeleton className="h-9 w-80" />
            <Skeleton className="mt-6 h-28 w-full" />
            <SkeletonRows rows={12} className="mt-8" />
          </div>
        )}
      </Page>
    )
  // The key resets the report and the filters when a similar player is opened.
  return <PlayerView key={id} player={player.data} />
}

function PlayerView({ player }: { player: PlayerDetail }) {
  const report = useMutation({ mutationFn: () => api.playerReport(player.id) })
  const scored = player.performance_score !== null
  const peers = `${POSITION_NAME[player.position_group].toLowerCase()}s`
  return (
    <Page
      title={player.name}
      intro={
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <PositionMark group={player.position_group} />
          <span>{player.position}</span>
          <Link to={`/teams/${player.team.id}?season=${encodeURIComponent(player.season)}`} className="link">
            {player.team.name}
          </Link>
          <span>
            {player.competition.name}, {fmtSeason(player.season)}
          </span>
          {player.country && <span>{player.country}</span>}
          {player.cluster_label && <span className="text-ink">{player.cluster_label}</span>}
        </span>
      }
      actions={
        <div className="flex flex-wrap gap-2">
          <ButtonLink to={`/compare?ids=${player.id}`}>Compare</ButtonLink>
          <Button variant="primary" busy={report.isPending} onClick={() => report.mutate()}>
            {report.data ? 'Write the report again' : 'Write a scouting report'}
          </Button>
        </div>
      }
    >
      <dl className="grid grid-cols-3 gap-x-6 gap-y-4 border-y border-line py-4 sm:grid-cols-4 lg:grid-cols-8">
        <Figure label="Matches" value={fmtInt(player.matches)} note={plural(player.starts, 'start')} />
        <Figure label="Minutes" value={fmtInt(player.minutes)} />
        <Figure label="Goals" value={fmtInt(player.goals)} />
        <Figure label="Expected goals" value={fmtNum(player.xg, 1)} />
        <Figure label="Assists" value={fmtInt(player.assists)} />
        <Figure label="Expected assists" value={fmtNum(player.xa, 1)} />
        <Figure label="Performance score" value={fmtNum(player.performance_score, 1)} note={scored ? 'out of 100' : 'needs 900 minutes'} />
        <Figure
          label="Hidden value"
          value={fmtNum(player.hidden_value_index, 0)}
          note={player.hidden_value_index === null ? 'needs 900 minutes' : 'out of 100'}
        />
      </dl>

      {report.isPending && (
        <p role="status" className="mt-6 text-sm text-ink-2">
          Writing the report from the database
        </p>
      )}
      {report.isError && (
        <p role="alert" className="mt-6 border-l-2 border-loss pl-3 text-sm">
          {toApiError(report.error).message}
        </p>
      )}
      {report.data && (
        <div className="mt-8">
          <ReportPanel report={report.data} />
        </div>
      )}

      {scored ? <ScoreSection player={player} /> : null}
      {!scored && (
        <div className="mt-8">
          <Notice>
            {player.name} played {fmtInt(player.minutes)} minutes. Scores, percentiles and styles need at least 900, because rates from
            fewer minutes swing too much.
          </Notice>
        </div>
      )}

      <Section
        className="mt-12"
        title="All measures"
        note={
          scored
            ? `The bar is the percentile among ${peers} with at least 900 minutes. Longer is always better, also for turnovers and fouls. The line marks the middle.`
            : 'Season values without a comparison.'
        }
      >
        <PercentileBars metrics={player.metric_values} />
      </Section>

      <div className="mt-8 grid gap-x-10 gap-y-10 xl:grid-cols-[minmax(0,1.92fr)_minmax(0,1fr)]">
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

      <div className="mt-12 grid gap-x-10 gap-y-10 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <Section title="Match by match" note="Rating from 0 to 10, computed from the actions in that match.">
          <MatchLog rows={player.match_log} name={player.name} />
        </Section>
        <div className="space-y-10">
          {scored && <Similar player={player} />}
          {player.hidden_value_index !== null && (
            <Section title="Hidden value" note="High when output is better than the attention a player is likely to get. It is not a market value: the data holds no transfer fees.">
              <p className="text-3xl font-semibold tracking-tight">
                {fmtNum(player.hidden_value_index, 0)}
                <span className="text-base font-normal text-ink-3"> of 100</span>
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-ink-2">
                {player.hidden_value_reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </Section>
          )}
          {player.role_probabilities && <Roles roles={player.role_probabilities} position={player.position} />}
        </div>
      </div>
    </Page>
  )
}

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd className="order-first text-2xl font-semibold tracking-tight">{value}</dd>
      {note && <dd className="text-xs text-ink-3">{note}</dd>}
    </div>
  )
}

function ScoreSection({ player }: { player: PlayerDetail }) {
  return (
    <div className="mt-10 grid gap-x-10 gap-y-10 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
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
                      <span className="absolute inset-y-0 left-0 rounded-r-[2px] bg-line" style={{ width: `${part.weight * 200}%`, maxWidth: '100%' }} />
                      <span className="absolute inset-y-0 left-0 rounded-r-[2px] bg-ink-2" style={{ width: `${part.contribution * 2}%`, maxWidth: '100%' }} />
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
      <div className="grid content-start gap-x-10 gap-y-8 sm:grid-cols-2">
        <Points title="Strengths" lines={player.strengths} empty="Nothing stands out above the position group." mark="bg-gain" />
        <Points title="Weaknesses" lines={player.weaknesses} empty="Nothing stands out below the position group." mark="bg-loss" />
      </div>
    </div>
  )
}

function Points({ title, lines, empty, mark }: { title: string; lines: string[]; empty: string; mark: string }) {
  return (
    <Section title={title}>
      {lines.length === 0 ? (
        <p className="text-sm text-ink-2">{empty}</p>
      ) : (
        <ul className="space-y-2.5 text-sm">
          {lines.map((line) => {
            const [name, ...rest] = line.split(': ')
            return (
              <li key={line} className="flex gap-3">
                <span aria-hidden="true" className={`mt-1.5 h-2 w-2 shrink-0 rounded-[1px] ${mark}`} />
                <span>
                  <span className="block font-medium">{name}</span>
                  <span className="text-ink-2">{rest.join(': ')}</span>
                </span>
              </li>
            )
          })}
        </ul>
      )}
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
          <ul>
            {rows.map(({ player: other, similarity, shared_traits, differences }) => (
              <li key={other.id} className="border-b border-line py-2.5 text-sm">
                <div className="flex items-baseline justify-between gap-4">
                  <span className="min-w-0">
                    <Link to={`/players/${other.id}`} className="rowlink">
                      {other.name}
                    </Link>{' '}
                    <span className="text-ink-2">{other.team.name}</span>
                  </span>
                  <span className="flex shrink-0 items-baseline gap-4">
                    <Link to={`/compare?ids=${player.id},${other.id}`} className="text-xs link">
                      Compare
                    </Link>
                    <span className="tnum font-semibold" title="Similarity of the two profiles, 0 to 100">
                      {fmtNum(similarity * 100, 0)}
                    </span>
                  </span>
                </div>
                <p className="mt-0.5 text-xs text-ink-2">
                  {shared_traits.slice(0, 2).join('. ')}
                  {differences[0] && <span className="text-ink-3">. {differences[0]}</span>}
                </p>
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
            <span className="w-44 shrink-0">{role}</span>
            <span aria-hidden="true" className="h-2 flex-1 rounded-r-[2px] bg-line">
              <span className="block h-full rounded-r-[2px] bg-ink-2" style={{ width: `${share * 100}%` }} />
            </span>
            <span className="tnum w-10 text-right">{fmtShare(share)}</span>
          </li>
        ))}
      </ul>
    </Section>
  )
}
