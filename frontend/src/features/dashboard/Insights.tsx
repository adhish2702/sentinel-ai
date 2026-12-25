import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { q } from '@/api/queries'
import { Icon, type IconName } from '@/app/icons'
import { Section } from '@/components/ui/Page'
import { Empty, Skeleton } from '@/components/ui/States'
import type { Anomaly } from '@/types/api'

interface Insight {
  key: string
  icon: IconName
  kind: string
  title: string
  text: string
  to: string
}

/** The two drivers that stand out most, in words. */
function drivers(item: Anomaly) {
  return [...item.drivers]
    .filter((driver) => driver.value !== null && driver.typical !== null)
    .sort((a, b) => Math.abs(b.z ?? 0) - Math.abs(a.z ?? 0))
    .slice(0, 2)
    .map((driver) => `${driver.label.toLowerCase().replace(/\bxg\b/g, 'xG')}: ${driver.value}, typically ${driver.typical}`)
    .join('; ')
    .replace(/^./, (letter) => letter.toUpperCase())
}

/** Findings of the platform's own models: outliers, hidden value and what drives the predictions. */
export function Insights() {
  const [page, setPage] = useState(1)
  const performances = useQuery(q.anomalies({ entity_kind: 'player_match', direction: 'exceptional', page, page_size: 1 }))
  const matches = useQuery(q.anomalies({ entity_kind: 'match', page, page_size: 1 }))
  const hidden = useQuery(q.hiddenValue({ limit: 12 }))
  const outcome = useQuery(q.globalExplanation('match_outcome'))

  const items: Insight[] = []
  const performance = performances.data?.items[0]
  if (performance?.player)
    items.push({
      key: 'performance',
      icon: 'trend',
      kind: 'Outstanding performance',
      title: `${performance.player.name}${performance.match ? `, ${performance.match.home_team.name} v ${performance.match.away_team.name}` : ''}`,
      text: `${drivers(performance)}.`,
      to: performance.match ? `/matches/${performance.match.id}` : '/outliers',
    })
  const match = matches.data?.items[0]
  if (match?.match)
    items.push({
      key: 'match',
      icon: 'outliers',
      kind: 'Unusual match',
      title: `${match.match.home_team.name} ${match.match.home_goals}–${match.match.away_goals} ${match.match.away_team.name}`,
      text: `${drivers(match)}.`,
      to: `/matches/${match.match.id}`,
    })
  const player = hidden.data?.length ? hidden.data[(page - 1) % hidden.data.length] : undefined
  if (player)
    items.push({
      key: 'player',
      icon: 'scouting',
      kind: 'Easy to overlook',
      title: `${player.player.name}, ${player.player.team.name}`,
      text: player.reasons[0] ?? '',
      to: `/players/${player.player.id}`,
    })
  const [first, second] = outcome.data?.importances ?? []
  if (first && second)
    items.push({
      key: 'model',
      icon: 'explain',
      kind: 'What drives predictions',
      title: first.label,
      text: `The strongest input of the match model, ahead of ${second.label.charAt(0).toLowerCase()}${second.label.slice(1)}.`,
      to: '/explainability',
    })

  const queries = [performances, matches, hidden, outcome]
  const pending = queries.some((query) => query.isPending)
  const last = Math.min(matches.data?.total ?? 1, performances.data?.total ?? 1)
  return (
    <Section
      title="AI insights"
      note="Found by the platform's own models. A reason to look closer, not a verdict."
      className="flex flex-col"
      actions={
        last > 1 && (
          <button type="button" className="text-sm link" onClick={() => setPage((value) => (value >= last ? 1 : value + 1))}>
            Show others
          </button>
        )
      }
    >
      <ul className="-mx-2 flex flex-1 flex-col justify-between gap-1">
        {items.map((item) => (
          <InsightRow key={item.key} item={item} />
        ))}
        {pending && items.length < 4 && Array.from({ length: 4 - items.length }, (_, index) => <InsightSkeleton key={index} />)}
      </ul>
      {!pending && items.length === 0 && (
        <Empty title="No insights yet" icon="insight">
          They appear once the models have been trained.
        </Empty>
      )}
    </Section>
  )
}

function Row({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <span className="flex gap-3">
      <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-md bg-cyan/12 text-cyan">{icon}</span>
      <span className="min-w-0 flex-1">{children}</span>
    </span>
  )
}

function InsightRow({ item }: { item: Insight }) {
  return (
    <li>
      <Link to={item.to} className="block rounded-md p-2 transition-colors hover:bg-raise">
        <Row icon={<Icon name={item.icon} />}>
          <span className="block text-xs text-ink-3">{item.kind}</span>
          <span className="block truncate text-sm font-semibold">{item.title}</span>
          <span className="mt-0.5 line-clamp-2 text-sm text-ink-2">{item.text}</span>
        </Row>
      </Link>
    </li>
  )
}

function InsightSkeleton() {
  return (
    <li className="p-2">
      <Row icon={null}>
        <Skeleton className="h-3 w-24" />
        <Skeleton className="mt-2 h-3.5 w-3/4" />
        <Skeleton className="mt-2 h-3 w-full" />
      </Row>
    </li>
  )
}
