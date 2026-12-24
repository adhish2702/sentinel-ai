import { fmtMetric, unitLabel } from '@/lib/format'
import type { MetricValue } from '@/types/api'

/** Percentile against players of the same position. Longer is always better, also for fouls or turnovers. */
export function PercentileBars({ metrics }: { metrics: MetricValue[] }) {
  // Goalkeeping has no values for outfield players: an empty block says nothing.
  const groups = [...new Set(metrics.filter((metric) => metric.value !== null).map((metric) => metric.group))]
  return (
    <div className="gap-x-10 md:columns-2 2xl:columns-3">
      {groups.map((group) => (
        <table key={group} className="mb-6 w-full break-inside-avoid text-sm">
          <caption className="mb-1 text-left font-semibold">{group}</caption>
          <thead className="sr-only">
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">Value</th>
              <th scope="col">Percentile</th>
            </tr>
          </thead>
          <tbody>
            {metrics
              .filter((metric) => metric.group === group)
              .map((metric) => (
                <tr key={metric.key} className="border-b border-line">
                  <th scope="row" className="w-[44%] py-1.5 pr-2 text-left font-normal text-ink-2">
                    {metric.label}
                  </th>
                  <td className="w-16 py-1.5 pr-3 text-right" title={unitLabel(metric.unit)}>
                    {fmtMetric(metric.value, metric.unit)}
                  </td>
                  <td className="py-1.5">
                    <Meter percentile={metric.percentile} />
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      ))}
    </div>
  )
}

export function Meter({ percentile, strong }: { percentile: number | null; strong?: boolean }) {
  if (percentile === null) return <span className="text-xs text-ink-3">No comparison</span>
  return (
    <span className="flex items-center gap-2">
      <span aria-hidden="true" className="relative h-2 flex-1 rounded-r-[2px] bg-line">
        <span
          className={strong ? 'absolute inset-y-0 left-0 rounded-r-[2px] bg-ink' : 'absolute inset-y-0 left-0 rounded-r-[2px] bg-ink-2'}
          style={{ width: `${percentile}%` }}
        />
        <span className="absolute inset-y-[-2px] left-1/2 w-px bg-night" />
      </span>
      <span className={strong ? 'tnum w-6 text-right font-bold' : 'tnum w-6 text-right'}>{Math.round(percentile)}</span>
    </span>
  )
}
