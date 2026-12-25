import { cx } from '@/lib/cx'
import { fmtSigned } from '@/lib/format'

export interface ContributionRow {
  key: string
  label: string
  contribution: number
  detail?: string
}

/** Signed bars around a shared zero line. Direction, sign and colour all carry the polarity. */
export function ContributionBars({
  rows,
  caption,
  digits = 2,
  upLabel,
  downLabel,
}: {
  rows: ContributionRow[]
  caption: string
  digits?: number
  upLabel: string
  downLabel: string
}) {
  const peak = Math.max(...rows.map((row) => Math.abs(row.contribution)), 1e-9)
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-2">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-[2px] bg-loss" /> {downLabel}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-[2px] bg-gain" /> {upLabel}
        </span>
      </div>
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="sr-only">
          <tr>
            <th scope="col">Input</th>
            <th scope="col">Effect</th>
            <th scope="col">Size</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const share = (Math.abs(row.contribution) / peak) * 50
            const up = row.contribution >= 0
            return (
              <tr key={row.key} className="align-middle">
                <th scope="row" className="w-[42%] py-1 pr-3 text-left font-normal">
                  <span className="block leading-5">{row.label}</span>
                  {row.detail && <span className="tnum block text-xs text-ink-3">{row.detail}</span>}
                </th>
                <td className="py-1">
                  <span aria-hidden="true" className="relative block h-3.5">
                    <span className="absolute inset-y-[-5px] left-1/2 w-px bg-edge" />
                    <span
                      className={cx('absolute inset-y-0 animate-grow', up ? 'left-1/2 origin-left rounded-r-[4px] bg-gain' : 'right-1/2 origin-right rounded-l-[4px] bg-loss')}
                      style={{ width: `${share}%` }}
                    />
                  </span>
                </td>
                <td className="tnum w-14 py-1 pl-3 text-right font-semibold">{fmtSigned(row.contribution, digits)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
