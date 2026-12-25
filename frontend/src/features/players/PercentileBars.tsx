import { cx } from '@/lib/cx'
import { fmtMetric, unitLabel } from '@/lib/format'
import type { MetricValue } from '@/types/api'

/**
 * Percentile against players of the same position. Longer is always better, also for fouls or turnovers.
 * Lime marks the top quarter of the position group, pink the bottom quarter.
 */
export function PercentileBars({ metrics }: { metrics: MetricValue[] }) {
  // Goalkeeping has no values for outfield players: an empty block says nothing.
  const groups = [...new Set(metrics.filter((metric) => metric.value !== null).map((metric) => metric.group))]
  const compared = metrics.some((metric) => metric.percentile !== null)
  return (
    <div className="gap-x-10 md:columns-2 2xl:columns-3">
      {groups.map((group) => (
        <table key={group} className="mb-6 w-full break-inside-avoid text-sm">
          <caption className="mb-1.5 text-left font-semibold">{group}</caption>
          <thead className="sr-only">
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">Value</th>
              {compared && <th scope="col">Percentile</th>}
            </tr>
          </thead>
          <tbody>
            {metrics
              .filter((metric) => metric.group === group)
              .map((metric) => (
                <tr key={metric.key} className="border-b border-line last:border-b-0">
                  <th scope="row" className={cx('py-1.5 pr-2 text-left font-normal text-ink-2', compared && 'w-[44%]')}>
                    {metric.label}
                  </th>
                  <td className={cx('w-16 py-1.5 text-right', compared && 'pr-3')} title={unitLabel(metric.unit)}>
                    {fmtMetric(metric.value, metric.unit)}
                  </td>
                  {compared && (
                    <td className="py-1.5">
                      <Meter percentile={metric.percentile} />
                    </td>
                  )}
                </tr>
              ))}
          </tbody>
        </table>
      ))}
    </div>
  )
}

export function Meter({ percentile }: { percentile: number | null }) {
  if (percentile === null) return <span className="text-xs text-ink-3">No comparison</span>
  return (
    <span className="flex items-center gap-2">
      <span aria-hidden="true" className="relative h-2 flex-1 rounded-full bg-raise">
        <span
          className={cx('absolute inset-y-0 left-0 origin-left animate-grow rounded-full', percentile >= 75 ? 'bg-accent' : percentile < 25 ? 'bg-loss' : 'bg-ink-3')}
          style={{ width: `${Math.max(2, percentile)}%` }}
        />
        <span className="absolute inset-y-[-2px] left-1/2 w-px bg-ink-3/60" />
      </span>
      <span className="tnum w-6 text-right">{Math.round(percentile)}</span>
    </span>
  )
}
