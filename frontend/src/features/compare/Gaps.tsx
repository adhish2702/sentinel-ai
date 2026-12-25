import { fmtMetric } from '@/lib/format'
import type { MetricValue, PlayerDetail } from '@/types/api'

export const PAIR_COLORS = ['var(--color-home)', 'var(--color-away)'] as const

/** Percentile gaps between two players, each drawn towards the player who is ahead. */
export function Gaps({ players, metrics }: { players: [PlayerDetail, PlayerDetail]; metrics: MetricValue[] }) {
  const [first, second] = players
  const rows = metrics
    .flatMap(({ key, label, unit }) => {
      const a = first.metric_values.find((metric) => metric.key === key)
      const b = second.metric_values.find((metric) => metric.key === key)
      if (typeof a?.percentile !== 'number' || typeof b?.percentile !== 'number') return []
      return [{ key, label, unit, a, b, gap: Math.round(a.percentile) - Math.round(b.percentile) }]
    })
    .sort((x, y) => y.gap - x.gap)
  if (rows.length === 0) return <p className="text-sm text-ink-2">These two have no measure with percentiles in common.</p>
  const lead = (side: 1 | -1) => rows.filter((row) => row.gap * side > 0).length
  return (
    <>
      <div className="mb-3 grid grid-cols-2 gap-x-3 text-sm" aria-hidden="true">
        {players.map((player, index) => (
          <span key={player.id} className={index === 0 ? 'text-right' : ''}>
            <span className="inline-flex items-center gap-2 font-semibold">
              <span className="size-2.5 rounded-[3px]" style={{ background: PAIR_COLORS[index] }} />
              {player.name}
            </span>
            <span className="block text-xs text-ink-2">ahead in {lead(index === 0 ? 1 : -1)}</span>
          </span>
        ))}
      </div>
      <ul className="space-y-2.5">
        {rows.map((row) => {
          const ahead = row.gap >= 0 ? 0 : 1
          const points = Math.abs(row.gap)
          return (
            <li key={row.key} className="text-sm">
              <div className="mb-1 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-baseline gap-3">
                <span className="tnum text-right text-xs text-ink-2">{fmtMetric(row.a.value, row.unit)}</span>
                <span className="text-center">{row.label}</span>
                <span className="tnum text-xs text-ink-2">{fmtMetric(row.b.value, row.unit)}</span>
              </div>
              <div className="relative grid h-4 grid-cols-2" aria-hidden="true">
                <span className="absolute inset-y-0 left-1/2 w-px bg-rim" />
                {points > 0 && (
                  <span className={ahead === 0 ? 'relative col-start-1' : 'relative col-start-2'}>
                    <span
                      className={`absolute inset-y-0.5 animate-grow ${ahead === 0 ? 'right-0 origin-right rounded-l-[4px]' : 'left-0 origin-left rounded-r-[4px]'}`}
                      style={{ width: `${points * 0.86}%`, background: PAIR_COLORS[ahead] }}
                    />
                    <span
                      className="absolute top-1/2 -translate-y-1/2 tnum px-1.5 text-xs font-semibold"
                      style={ahead === 0 ? { right: `${points * 0.86}%` } : { left: `${points * 0.86}%` }}
                    >
                      {points}
                    </span>
                  </span>
                )}
              </div>
              <span className="sr-only">{points === 0 ? 'Level' : `${players[ahead].name} is ${points} percentile points ahead`}</span>
            </li>
          )
        })}
      </ul>
    </>
  )
}
