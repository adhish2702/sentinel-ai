import type { ReactNode } from 'react'

export interface Pair {
  key: string
  label: string
  title?: string
  left: number | null
  right: number | null
  format: (value: number | null) => ReactNode
}

/** Two sides back to back around the measure's name. Each pair is scaled to its own larger value. */
export function PairedBars({
  rows,
  leftName,
  rightName,
  leftColor,
  rightColor,
  caption,
}: {
  rows: Pair[]
  leftName: string
  rightName: string
  leftColor: string
  rightColor: string
  caption: string
}) {
  return (
    <table className="w-full table-fixed text-sm">
      <caption className="sr-only">{caption}</caption>
      <thead className="sr-only">
        <tr>
          <th scope="col">{leftName}</th>
          <th scope="col">Measure</th>
          <th scope="col">{rightName}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const peak = Math.max(row.left ?? 0, row.right ?? 0, 1e-9)
          const side = (value: number | null, right: boolean) => (
            <td className={right ? 'py-1.5 text-left' : 'py-1.5 text-right'}>
              <span className="tnum font-semibold">{row.format(value)}</span>
              <span aria-hidden="true" className={right ? 'mt-1 flex h-1.5' : 'mt-1 flex h-1.5 justify-end'}>
                <span
                  className={right ? 'h-full rounded-r-[2px]' : 'h-full rounded-l-[2px]'}
                  style={{ width: `${((value ?? 0) / peak) * 100}%`, background: right ? rightColor : leftColor }}
                />
              </span>
            </td>
          )
          return (
            <tr key={row.key}>
              {side(row.left, false)}
              <th scope="row" title={row.title} className="w-[34%] px-3 py-1.5 text-center font-normal text-ink-2">
                {row.label}
              </th>
              {side(row.right, true)}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
