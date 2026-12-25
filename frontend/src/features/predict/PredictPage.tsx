import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { q } from '@/api/queries'
import { Icon } from '@/app/icons'
import { ContributionBars } from '@/components/charts/ContributionBars'
import { PairedBars, type Pair } from '@/components/charts/PairedBars'
import { OUTCOME_COLOR, outcomeLabels, PitchBar, ProbabilityStrip } from '@/components/charts/ProbabilityBar'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Segmented } from '@/components/ui/Controls'
import { Tag } from '@/components/ui/Marks'
import { Notice, Page, Section } from '@/components/ui/Page'
import { Dial, Stat } from '@/components/ui/Stat'
import { Empty, QueryView, Skeleton, SkeletonRows } from '@/components/ui/States'
import { MatchLine, Score } from '@/features/matches/MatchLine'
import { TeamPicker } from '@/features/teams/TeamPicker'
import { fmtDate, fmtInt, fmtNum, fmtShare } from '@/lib/format'
import { probabilitySegments, topOutcome } from '@/lib/probability'
import { useRemember } from '@/lib/recent'
import { useUrlState } from '@/lib/urlState'
import type { Contribution, MatchPrediction, MatchRow, TeamRef } from '@/types/api'

const EXAMPLES = [
  ['Arsenal', 'Chelsea'],
  ['Real Madrid', 'Barcelona'],
  ['Inter', 'AC Milan'],
] as const

export default function PredictPage() {
  const url = useUrlState()
  const home = url.number('home')
  const away = url.number('away')
  const teams = useQuery(q.teams({}))
  const list = teams.data ?? []
  const find = (id?: number) => list.find((team) => team.id === id)
  // The model knows league matches only, so teams of other countries are not offered as opponents.
  const rivals = list.filter((team) => team.id !== home && (!find(home) || team.country === find(home)?.country))
  const ready = home !== undefined && away !== undefined && home !== away
  const prediction = useQuery({ ...q.prediction(home ?? 0, away ?? 0), enabled: ready })
  const examples = EXAMPLES.map(([a, b]) => [list.find((team) => team.name === a), list.find((team) => team.name === b)] as const).filter(
    (pair): pair is readonly [TeamRef, TeamRef] => !!pair[0] && !!pair[1],
  )

  return (
    <Page title="Match Predictions" intro="Win, draw and loss probabilities for a match that would be played next, from results up to the latest round in the data.">
      <div className="mb-4 grid items-end gap-3 panel p-4 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] sm:p-5" role="group" aria-label="Teams">
        <TeamPicker label="Home team" teams={list} selected={find(home)} loading={teams.isPending} onSelect={(team) => url.set({ home: team.id, away: find(away) && find(away)?.country !== team.country ? null : away })} />
        <Button onClick={() => url.set({ home: away, away: home })} disabled={!home && !away} className="group" title="Swap sides">
          <Icon name="swap" className="size-4 transition-transform duration-300 group-hover:rotate-180" />
          <span className="sm:sr-only">Swap sides</span>
        </Button>
        <TeamPicker label="Away team" teams={rivals} selected={find(away)} loading={teams.isPending} onSelect={(team) => url.set({ away: team.id })} />
      </div>

      {home !== undefined && home === away ? (
        <Notice tone="warn">A team cannot play itself. Choose two different teams.</Notice>
      ) : !ready ? (
        <div className="panel py-8">
          <Empty
            icon="predict"
            title={home || away ? 'Choose the other team' : 'Choose two teams'}
            action={
              examples.length > 0 &&
              !home &&
              !away && (
                <div className="flex flex-wrap justify-center gap-2">
                  {examples.map(([a, b]) => (
                    <ButtonLink key={a.id} size="sm" to={`/predict?home=${a.id}&away=${b.id}`}>
                      {a.name} v {b.name}
                    </ButtonLink>
                  ))}
                </div>
              )
            }
          >
            The model answers with three probabilities, the reasons behind them and what it does not know.
          </Empty>
        </div>
      ) : (
        <QueryView query={prediction} what="the prediction" skeleton={<PredictionSkeleton />}>
          {(data) => <Prediction key={`${data.home_team.id}-${data.away_team.id}`} data={data} />}
        </QueryView>
      )}
    </Page>
  )
}

function PredictionSkeleton() {
  return (
    <div role="status" className="space-y-4">
      <span className="sr-only">Calculating</span>
      <div className="panel p-4 sm:p-6">
        <Skeleton className="h-8 w-72 max-w-full" />
        <Skeleton className="mt-6 h-44 w-full rounded-[14px] sm:h-60 lg:h-72" />
        <div className="mt-14 grid gap-6 sm:grid-cols-3">
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
        </div>
      </div>
      <div className="panel p-5">
        <SkeletonRows rows={8} />
      </div>
    </div>
  )
}

const LEVEL = { low: 'Close to a coin toss', moderate: 'Moderate confidence', high: 'Clear favourite' }

function Prediction({ data }: { data: MatchPrediction }) {
  const { home_team: home, away_team: away } = data
  const labels = outcomeLabels(home.name, away.name)
  const quality = useQuery(q.modelComparison())
  const active = quality.data?.models.find((model) => model.is_active)
  const top = topOutcome(data.probabilities)
  const lead = probabilitySegments(data.probabilities).find((segment) => segment.outcome === top)!
  const margin = Math.round(data.confidence.margin * 100)
  useRemember({
    kind: 'prediction',
    to: `/predict?home=${home.id}&away=${away.id}`,
    title: `${home.name} v ${away.name}`,
    note: `Prediction: ${labels[top].charAt(0).toLowerCase() === 'd' ? 'draw' : labels[top]}, ${lead.percent}%`,
  })
  return (
    <div className="space-y-4">
      <section aria-label="Prediction" className="panel p-4 sm:p-6">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-x-8 gap-y-2">
          <div>
            <p className="text-sm text-ink-2">Most likely result</p>
            <p className="display text-2xl text-balance sm:text-3xl">{labels[top]}</p>
          </div>
          <p className="max-w-[46ch] text-sm text-ink-2">
            A probability, not a promise: {100 - lead.percent} times out of 100 a match like this ends differently.
          </p>
        </div>
        <PitchBar value={data.probabilities} labels={labels} size="hero" />
        <div className="mt-6 grid gap-x-10 gap-y-6 border-t border-line pt-6 lg:grid-cols-[auto_minmax(0,1fr)]">
          <dl className="flex gap-10">
            <Stat big label={`Expected goals, ${home.name}`} value={fmtNum(data.expected_home_goals, 1)} />
            <Stat big label={`Expected goals, ${away.name}`} value={fmtNum(data.expected_away_goals, 1)} />
          </dl>
          <div className="flex gap-5 text-sm lg:border-l lg:border-line lg:pl-10">
            <Dial
              className="size-20 text-lg"
              value={data.confidence.margin}
              label={`${margin} points ahead of the next likeliest result`}
              text={`+${margin}`}
            />
            <div>
              <p className="font-semibold">
                {LEVEL[data.confidence.level]}, {margin} points ahead of the next likeliest result
              </p>
              <p className="mt-1 max-w-[68ch] text-ink-2">{data.confidence.note}</p>
              {active && quality.data && (
                <p className="mt-2 max-w-[68ch] text-ink-2">
                  Over all {fmtInt(quality.data.test_rows)} test matches the model named the right result in {fmtShare(active.accuracy)} of cases.{' '}
                  <Link to="/models" className="link">
                    How good is the model?
                  </Link>
                </p>
              )}
            </div>
          </div>
        </div>
        {data.warnings.length > 0 && (
          <div className="mt-5 space-y-2">
            {data.warnings.map((warning) => (
              <Notice key={warning} tone="warn">
                {warning}
              </Notice>
            ))}
          </div>
        )}
      </section>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Why home={home} away={away} />
        <div className="grid gap-4">
          <Scorelines data={data} />
          <Models data={data} />
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Numbers data={data} />
        <Matches title="Last meetings" rows={data.head_to_head.slice(0, 5)} empty="No league meeting since 2010/11." />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Matches title={`${home.name}, last five`} rows={data.form.home} />
        <Matches title={`${away.name}, last five`} rows={data.form.away} />
      </div>

      <p className="max-w-[80ch] px-1 text-xs text-ink-3">
        {data.disclaimer} Model version {data.model_version}, results to {fmtDate(data.data_through)}.
      </p>
    </div>
  )
}

function Scorelines({ data }: { data: MatchPrediction }) {
  const peak = Math.max(...data.likely_scorelines.map((line) => line.probability))
  const covered = data.likely_scorelines.reduce((sum, line) => sum + line.probability, 0)
  return (
    <Section title="Most likely scores" note={`Even the likeliest score is unlikely. These ${data.likely_scorelines.length} cover ${fmtShare(covered)} of all outcomes.`}>
      <ol className="space-y-2 text-sm">
        {data.likely_scorelines.map((line) => (
          <li key={`${line.home}-${line.away}`} className="flex items-center gap-3">
            <Score home={line.home} away={line.away} />
            <span aria-hidden="true" className="h-2.5 flex-1">
              <span
                className="block h-full origin-left animate-grow rounded-r-[4px]"
                style={{ width: `${(line.probability / peak) * 100}%`, background: OUTCOME_COLOR[line.home > line.away ? 'home' : line.home < line.away ? 'away' : 'draw'] }}
              />
            </span>
            <span className="tnum w-12 text-right">{fmtShare(line.probability, 1)}</span>
          </li>
        ))}
      </ol>
    </Section>
  )
}

const featureValue = (value: number | null) =>
  value === null ? 'not available' : fmtNum(value, Math.abs(value) >= 100 ? 0 : Number.isInteger(value) ? 0 : 2)

function Why({ home, away }: { home: TeamRef; away: TeamRef }) {
  const [method, setMethod] = useState<'shap' | 'lime'>('shap')
  const explanation = useQuery(q.predictionExplanation(home.id, away.id))
  const named = (label: string) => label.replace(/^Home side/, home.name).replace(/^Away side/, away.name)
  return (
    <Section
      title="Why this prediction"
      note={explanation.data && `What pushed the model towards or away from ${{ home: `a win for ${home.name}`, draw: 'a draw', away: `a win for ${away.name}` }[explanation.data.explained_class]}.`}
      actions={
        <Segmented
          label="Method"
          value={method}
          onChange={setMethod}
          options={[
            { value: 'shap', label: 'SHAP', title: 'Shares the prediction out over the inputs exactly' },
            { value: 'lime', label: 'LIME', title: 'Fits a simple model around this one match' },
          ]}
        />
      }
    >
      <QueryView query={explanation} what="the explanation" skeleton={<SkeletonRows rows={10} />}>
        {(data) => {
          const rows: Contribution[] = data[method]
          return (
            <>
              <ContributionBars
                caption={`${method.toUpperCase()} contributions`}
                upLabel="Makes it more likely"
                downLabel="Makes it less likely"
                rows={rows.slice(0, 10).map((row) => ({
                  key: row.feature,
                  label: named(row.label),
                  contribution: row.contribution,
                  detail: featureValue(row.value),
                }))}
              />
              <div className="mt-4 max-w-[76ch] space-y-1.5 text-sm text-ink-2">
                {data.narrative.map((line) => (
                  <p key={line}>{named(line)}</p>
                ))}
              </div>
              <details className="mt-3 text-sm text-ink-2">
                <summary className="py-1">How to read this</summary>
                <ul className="mt-1 max-w-[76ch] list-disc space-y-1 pl-5">
                  <li>
                    {method === 'shap'
                      ? `Values are in ${data.output_space}. They add up to the model's output together with a base value of ${fmtNum(data.base_value)}.`
                      : 'LIME changes the inputs slightly, watches the model react and fits a simple model to that.'}
                  </li>
                  {data.agreement !== null && <li>SHAP and LIME agree on the order of the inputs to {fmtShare(data.agreement)}.</li>}
                  {data.limitations.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </details>
            </>
          )
        }}
      </QueryView>
    </Section>
  )
}

const PAIRS: { key: string; label: string; home: string; away: string; digits: number }[] = [
  { key: 'elo', label: 'Elo rating', home: 'home_elo', away: 'away_elo', digits: 0 },
  { key: 'points5', label: 'Points per match, last 5', home: 'home_points_last_5', away: 'away_points_last_5', digits: 1 },
  { key: 'scored', label: 'Goals scored, last 10', home: 'home_goals_scored_last_10', away: 'away_goals_scored_last_10', digits: 1 },
  { key: 'conceded', label: 'Goals conceded, last 10', home: 'home_goals_conceded_last_10', away: 'away_goals_conceded_last_10', digits: 1 },
  { key: 'venue', label: 'Points per match at home and away', home: 'home_points_per_home_match', away: 'away_points_per_away_match', digits: 2 },
]

function Numbers({ data }: { data: MatchPrediction }) {
  const f = data.key_features
  const rows: Pair[] = PAIRS.filter((pair) => pair.home in f || pair.away in f).map((pair) => ({
    key: pair.key,
    label: pair.label,
    left: f[pair.home] ?? null,
    right: f[pair.away] ?? null,
    format: (value) => fmtNum(value, pair.digits),
  }))
  return (
    <Section title="The teams going in" note="Averages per match. Each pair of bars is scaled to its larger value.">
      <div className="mb-1 flex justify-between text-sm font-semibold">
        <span>{data.home_team.name}</span>
        <span>{data.away_team.name}</span>
      </div>
      <PairedBars
        rows={rows}
        caption={`${data.home_team.name} and ${data.away_team.name} compared`}
        leftName={data.home_team.name}
        rightName={data.away_team.name}
        leftColor="var(--color-home)"
        rightColor="var(--color-away)"
      />
    </Section>
  )
}

function Models({ data }: { data: MatchPrediction }) {
  const labels = outcomeLabels(data.home_team.name, data.away_team.name)
  const homes = data.models.map((model) => model.home)
  const spread = Math.max(...homes) - Math.min(...homes)
  return (
    <Section title="What each model says" note={`${data.models.length} models trained on the same matches. Their home win probabilities differ by ${fmtNum(spread * 100, 0)} points at most.`}>
      <table className="w-full text-sm">
        <caption className="sr-only">Probabilities by model</caption>
        <thead>
          <tr className="text-ink-2">
            <th scope="col" className="border-b border-edge py-1.5 text-left font-medium">Model</th>
            <th scope="col" className="w-[32%] border-b border-edge py-1.5" aria-label="Bar" />
            <th scope="col" className="border-b border-edge py-1.5 pl-3 text-right font-medium">Home</th>
            <th scope="col" className="border-b border-edge py-1.5 pl-3 text-right font-medium">Draw</th>
            <th scope="col" className="border-b border-edge py-1.5 pl-3 text-right font-medium">Away</th>
          </tr>
        </thead>
        <tbody>
          {data.models.map((model) => {
            const [home, draw, away] = probabilitySegments(model)
            return (
              <tr key={model.algorithm}>
                <th scope="row" className="border-b border-line py-2 pr-3 text-left font-normal">
                  {model.label.replace(/ \(.*\)$/, '')} {model.is_active && <Tag tone="good">In use</Tag>}
                </th>
                <td className="border-b border-line py-2">
                  <ProbabilityStrip value={model} labels={labels} />
                </td>
                {[home, draw, away].map((segment) => (
                  <td key={segment!.outcome} className="border-b border-line py-2 pl-3 text-right">
                    {segment!.percent}%
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </Section>
  )
}

function Matches({ title, rows, empty = 'No matches in the data.' }: { title: string; rows: MatchRow[]; empty?: string }) {
  return (
    <Section title={title}>
      {rows.length === 0 ? <p className="text-sm text-ink-2">{empty}</p> : rows.map((match) => <MatchLine key={match.id} match={match} showYear />)}
    </Section>
  )
}
