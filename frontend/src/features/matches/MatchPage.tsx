import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '@/api/endpoints'
import { q } from '@/api/queries'
import { Icon } from '@/app/icons'
import { PairedBars, type Pair } from '@/components/charts/PairedBars'
import { AveragePositionsMap, PassNetworkMap } from '@/components/pitch/PassMap'
import { ShotLegend, ShotMap } from '@/components/pitch/ShotMap'
import { HeatScale, TouchMap } from '@/components/pitch/TouchMap'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Segmented } from '@/components/ui/Controls'
import { Page, Section } from '@/components/ui/Page'
import { Empty, ErrorNote, QueryView, Skeleton } from '@/components/ui/States'
import { askLink } from '@/features/analyst/ask'
import { ReportPanel } from '@/features/reports/ReportPanel'
import { fmtDate, fmtInt, fmtNum, fmtPct, fmtSeason } from '@/lib/format'
import { useRemember } from '@/lib/recent'
import { useUrlState } from '@/lib/urlState'
import type { MatchDetail, TeamMatchStats } from '@/types/api'
import { PlayerTable } from './PlayerTable'
import { XgTimeline } from './XgTimeline'

type Layer = 'shots' | 'network' | 'positions' | 'touches'
type Side = 'both' | 'home' | 'away'

export default function MatchPage() {
  const id = Number(useParams().id)
  const query = useQuery({ ...q.match(id), enabled: Number.isInteger(id) })
  const name = query.data ? `${query.data.home_team.name} v ${query.data.away_team.name}` : 'Match'
  return (
    <Page title={name} heading={false} back={{ to: '/matches', label: 'Match Intelligence' }}>
      <QueryView query={query} what="this match" skeleton={<MatchSkeleton />}>
        {(match) => <MatchView key={match.id} match={match} />}
      </QueryView>
    </Page>
  )
}

function MatchView({ match }: { match: MatchDetail }) {
  const title = `${match.home_team.name} ${match.home_goals}–${match.away_goals} ${match.away_team.name}`
  useRemember({ kind: 'match', to: `/matches/${match.id}`, title, note: `Match, ${match.competition.name} ${fmtSeason(match.season)}` })
  return (
    <>
      <Scoreboard match={match} />
      {match.has_events ? <EventAnalysis match={match} /> : <ResultOnly match={match} />}
    </>
  )
}

/** Scorers by side. Own goals are not shots, so they are counted from the score and named as such. */
function Scorers({ match, side }: { match: MatchDetail; side: 'home' | 'away' }) {
  const team = side === 'home' ? match.home_team : match.away_team
  const goals = side === 'home' ? match.home_goals : match.away_goals
  const byPlayer = new Map<string, number[]>()
  const scored = match.shots.filter((shot) => shot.is_goal && shot.period <= 4 && shot.team_id === team.id)
  for (const shot of scored) byPlayer.set(shot.player_name, [...(byPlayer.get(shot.player_name) ?? []), shot.minute])
  const own = goals - scored.length
  if (!match.has_events || goals === 0) return null
  return (
    <ul className="mt-3 space-y-0.5 text-sm text-ink-2">
      {[...byPlayer].map(([name, minutes]) => (
        <li key={name}>
          {name} <span className="tnum text-ink-3">{minutes.map((minute) => `${minute}'`).join(', ')}</span>
        </li>
      ))}
      {own > 0 && <li>{own === 1 ? 'Own goal' : `${own} own goals`}</li>}
    </ul>
  )
}

/** One measure as a split between the two teams. */
function Split({ label, home, away, format }: { label: string; home: number | null; away: number | null; format: (value: number) => string }) {
  if (home === null || away === null || home + away === 0) return null
  const share = (home / (home + away)) * 100
  return (
    <div>
      <p className="flex items-baseline justify-between gap-3 text-sm">
        <span className="tnum font-semibold">{format(home)}</span>
        <span className="text-xs text-ink-2">{label}</span>
        <span className="tnum font-semibold">{format(away)}</span>
      </p>
      <div aria-hidden="true" className="mt-1.5 flex h-2 gap-[3px]">
        <span className="rounded-l-full bg-home transition-[width] duration-500" style={{ width: `${share}%` }} />
        <span className="flex-1 rounded-r-full bg-away" />
      </div>
    </div>
  )
}

function Scoreboard({ match }: { match: MatchDetail }) {
  const team = (side: 'home' | 'away') => {
    const ref = side === 'home' ? match.home_team : match.away_team
    const stats = side === 'home' ? match.home : match.away
    return (
      <div className={side === 'home' ? 'min-w-0 text-right' : 'min-w-0'}>
        <Link
          to={`/teams/${ref.id}?season=${encodeURIComponent(match.season)}`}
          className="display text-[clamp(1.05rem,3.2vw,2.25rem)] leading-tight text-balance underline decoration-transparent decoration-2 underline-offset-4 transition-colors hover:decoration-accent"
        >
          {ref.name}
        </Link>
        <p className="mt-1.5 text-sm text-ink-2">
          <span
            aria-hidden="true"
            className="mr-2 inline-block size-2.5 rounded-[3px]"
            style={{ background: side === 'home' ? 'var(--color-home)' : 'var(--color-away)' }}
          />
          {side === 'home' ? 'Home' : 'Away'}
          {stats.formation && <span className="tnum">, {stats.formation}</span>}
        </p>
        <Scorers match={match} side={side} />
      </div>
    )
  }
  return (
    <header className="relative mb-4 overflow-hidden panel px-4 py-6 sm:px-8 sm:py-8">
      {/* Each half of the board is lit in the colour of the side that defends it. */}
      <div
        aria-hidden="true"
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(34rem 16rem at 0% 0%, color-mix(in oklab, var(--color-home) 16%, transparent), transparent), radial-gradient(34rem 16rem at 100% 0%, color-mix(in oklab, var(--color-away) 16%, transparent), transparent)',
        }}
      />
      <h1 className="sr-only">
        {match.home_team.name} {match.home_goals}, {match.away_team.name} {match.away_goals}
      </h1>
      <div className="relative">
        <p className="mb-6 text-center text-sm text-ink-2">
          <Link to={`/matches?league=${match.competition.id}&season=${encodeURIComponent(match.season)}`} className="link">
            {match.competition.name} {fmtSeason(match.season)}
          </Link>
          , {fmtDate(match.date)}
          {match.stadium && `, ${match.stadium.trim()}`}
          {match.referee && <span className="hidden sm:inline">. Referee {match.referee}</span>}
        </p>
        <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-start gap-4 sm:gap-10">
          {team('home')}
          <p aria-hidden="true" className="flex items-center gap-2.5 display text-[clamp(2.5rem,8vw,5rem)] leading-none tnum">
            {match.home_goals}
            <span className="h-[0.7em] w-[3px] rounded-full bg-accent" />
            {match.away_goals}
          </p>
          {team('away')}
        </div>
        {match.has_events && (
          <div className="mx-auto mt-7 grid max-w-4xl gap-x-10 gap-y-4 sm:grid-cols-3">
            <Split label="Possession" home={match.home.possession} away={match.away.possession} format={(value) => fmtPct(value, 0)} />
            <Split label="Expected goals" home={match.home_xg} away={match.away_xg} format={(value) => fmtNum(value)} />
            <Split label="Shots" home={match.home.shots} away={match.away.shots} format={(value) => fmtInt(value)} />
          </div>
        )}
      </div>
    </header>
  )
}

function EventAnalysis({ match }: { match: MatchDetail }) {
  const url = useUrlState()
  const layer = (url.text('view') as Layer | undefined) ?? 'shots'
  const requested = (url.text('side') as Side | undefined) ?? 'both'
  const singleOnly = layer === 'network' || layer === 'touches'
  const side: Side = layer === 'positions' ? 'both' : singleOnly && requested === 'both' ? 'home' : requested
  const [activeShot, setActiveShot] = useState<string | null>(null)
  const [minimum, setMinimum] = useState(3)
  const summary = useMutation({ mutationFn: () => api.matchSummary(match.id) })

  const names = { home: match.home_team.name, away: match.away_team.name }
  const stats = side === 'away' ? match.away : match.home
  const picked = side === 'away' ? 'away' : 'home'

  return (
    <>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.8fr)_minmax(19rem,1fr)]">
        <div className="min-w-0 space-y-4">
          <section aria-label="On the pitch" className="panel p-4 sm:p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <Segmented<Layer>
                label="What to draw on the pitch"
                value={layer}
                onChange={(value) => url.set({ view: value === 'shots' ? null : value })}
                options={[
                  { value: 'shots', label: 'Shots' },
                  { value: 'network', label: 'Pass network' },
                  { value: 'positions', label: 'Average positions' },
                  { value: 'touches', label: 'Touches' },
                ]}
              />
              {layer !== 'positions' && (
                <Segmented<Side>
                  label="Team on the pitch"
                  value={side}
                  onChange={(value) => url.set({ side: value === 'both' ? null : value })}
                  options={[
                    ...(singleOnly ? [] : [{ value: 'both' as const, label: 'Both' }]),
                    { value: 'home', label: names.home },
                    { value: 'away', label: names.away },
                  ]}
                />
              )}
            </div>
          {layer === 'shots' && (
            <>
              <ShotMap
                label={`Shot map, ${side === 'both' ? `${names.home} and ${names.away}` : names[picked]}`}
                shots={match.shots
                  .filter((shot) => shot.period <= 4)
                  .filter((shot) => side === 'both' || shot.team_id === stats.team.id)
                  .map((shot) => {
                    const isHome = shot.team_id === match.home_team.id
                    return { ...shot, side: isHome ? 'home' : 'away', flip: side === 'both' && !isHome }
                  })}
                directions={side === 'both' ? { left: `${names.away} attack`, right: `${names.home} attack` } : { right: 'Attacking' }}
                activeId={activeShot}
                onActive={setActiveShot}
              />
              <div className="mt-2">
                <ShotLegend />
              </div>
            </>
          )}
          {layer === 'network' &&
            (stats.pass_network?.nodes.length ? (
              <>
                <PassNetworkMap
                  network={stats.pass_network}
                  side={picked}
                  minimum={minimum}
                  label={`Pass network of ${names[picked]}`}
                />
                <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-ink-2">
                  <label className="flex items-center gap-3">
                    <span className="whitespace-nowrap">At least {minimum} passes between a pair</span>
                    <input
                      type="range"
                      className="slider max-w-40"
                      min={1}
                      max={15}
                      value={minimum}
                      onChange={(event) => setMinimum(Number(event.target.value))}
                    />
                  </label>
                  <span>Starting eleven, up to the first substitution. Dots sit where players passed from.</span>
                </div>
              </>
            ) : (
              <Empty title="No pass network for this team" />
            ))}
          {layer === 'positions' && (
            <AveragePositionsMap
              home={match.home.pass_network}
              away={match.away.pass_network}
              homeName={names.home}
              awayName={names.away}
            />
          )}
          {layer === 'touches' &&
            (stats.touch_grid ? (
              <>
                <TouchMap grid={stats.touch_grid} tone={picked} label={`Touches of ${names[picked]}`} />
                <div className="mt-2">
                  <HeatScale tone={picked} />
                </div>
              </>
            ) : (
              <Empty title="No touch data for this team" />
            ))}
          </section>
          <Section title="Match timeline" note="Expected goals add up shot by shot. The higher line had the better chances.">
            <XgTimeline match={match} activeId={activeShot} onActive={setActiveShot} />
          </Section>
        </div>

        <div className="min-w-0 space-y-4">
          <Section title="Team statistics">
            <TeamStats home={match.home} away={match.away} />
          </Section>
          <Section title="Match summary" note="A short written account built from the numbers on this page, with sources.">
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" busy={summary.isPending} onClick={() => summary.mutate()}>
                {summary.isPending ? 'Writing the summary' : summary.data ? 'Write it again' : 'Write a summary'}
              </Button>
              <ButtonLink to={askLink(`What happened in ${match.home_team.name} v ${match.away_team.name} on ${fmtDate(match.date)}?`)}>
                <Icon name="analyst" className="size-4" />
                Ask the analyst
              </ButtonLink>
            </div>
          </Section>
        </div>
      </div>

      {(summary.data || summary.isError) && (
        <div className="mt-4" aria-live="polite">
          {summary.data ? (
            <section className="panel animate-page p-4 sm:p-6" aria-label="Match summary text">
              <ReportPanel report={summary.data} />
            </section>
          ) : (
            <ErrorNote error={summary.error} what="the summary" onRetry={() => summary.mutate()} />
          )}
        </div>
      )}

      <div className="mt-4">
        <PlayerTable match={match} />
      </div>
    </>
  )
}

function TeamStats({ home, away }: { home: TeamMatchStats; away: TeamMatchStats }) {
  const row = (
    key: keyof TeamMatchStats,
    label: string,
    format: (value: number | null) => string = fmtInt,
    title?: string,
  ): Pair => ({ key, label, title, format, left: home[key] as number | null, right: away[key] as number | null })
  return (
    <>
      <div aria-hidden="true" className="mb-1 flex justify-between text-xs text-ink-2">
        <span>{home.team.name}</span>
        <span>{away.team.name}</span>
      </div>
      <PairedBars
        caption={`Team statistics, ${home.team.name} and ${away.team.name}`}
        leftName={home.team.name}
        rightName={away.team.name}
        leftColor="var(--color-home)"
        rightColor="var(--color-away)"
        rows={[
          row('possession', 'Possession', (value) => fmtPct(value, 0)),
          row('xg', 'Expected goals', (value) => fmtNum(value)),
          row('shots', 'Shots'),
          row('shots_on_target', 'On target'),
          row('passes', 'Passes'),
          row('pass_accuracy', 'Pass accuracy', (value) => fmtPct(value, 0)),
          row('corners', 'Corners'),
          row('pressures', 'Pressures'),
          row('ppda', 'PPDA', (value) => fmtNum(value, 1), 'Opponent passes allowed per defensive action. Lower means more pressing.'),
          row('fouls', 'Fouls'),
          row('yellows', 'Yellow cards'),
          row('reds', 'Red cards'),
        ]}
      />
      <p className="mt-2 text-xs text-ink-3">PPDA: opponent passes per defensive action. Lower means more pressing.</p>
    </>
  )
}

function ResultOnly({ match }: { match: MatchDetail }) {
  return (
    <section aria-label="Match data" className="panel p-4">
      <Empty
        icon="matches"
        title="Only the result is held for this match"
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <ButtonLink to={`/predict?home=${match.home_team.id}&away=${match.away_team.id}`}>Predict this fixture</ButtonLink>
            <ButtonLink to={`/matches?team=${match.home_team.id}&season=2015/2016&events=1`}>Matches with event data</ButtonLink>
          </div>
        }
      >
        Shots, passes and touches come from the StatsBomb open release, which covers 2015/16 in the Premier League, La Liga, Serie A and Ligue 1.
        There is no such data for {match.competition.name} {fmtSeason(match.season)}.
      </Empty>
    </section>
  )
}

function MatchSkeleton() {
  return (
    <div role="status">
      <span className="sr-only">Loading the match</span>
      <div className="mb-4 flex flex-col items-center gap-6 panel px-6 py-8">
        <Skeleton className="h-4 w-64 max-w-full" />
        <div className="flex w-full items-center justify-center gap-8">
          <Skeleton className="h-10 w-1/4" />
          <Skeleton className="h-16 w-28" />
          <Skeleton className="h-10 w-1/4" />
        </div>
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.8fr)_minmax(19rem,1fr)]">
        <Skeleton className="aspect-[125/85] w-full rounded-lg" />
        <div className="space-y-4 panel p-5">
          {Array.from({ length: 10 }, (_, index) => (
            <Skeleton key={index} className="h-7 w-full" />
          ))}
        </div>
      </div>
    </div>
  )
}
