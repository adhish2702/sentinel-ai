/** Shared Recharts settings, so every chart has the same axes, grid and tooltip. */
export const AXIS = {
  tick: { fill: 'var(--color-ink-3)', fontSize: 11.5, fontFamily: 'var(--font-sans)' },
  tickLine: false,
  axisLine: { stroke: 'var(--color-line)' },
} as const
export const GRID = { stroke: 'var(--color-line)', strokeWidth: 1, vertical: false } as const
export const CURSOR = { stroke: 'var(--color-rim)', strokeWidth: 1, strokeDasharray: '3 3' } as const
/** Behind the bars of the category under the pointer. */
export const BAND = { fill: 'var(--color-raise)', opacity: 0.7 } as const
/** Dots carry a ring in the colour of the panel, so that they stay apart where they touch. */
export const RING = { stroke: 'var(--color-sheet)', strokeWidth: 2 } as const

export function TooltipBox({
  title,
  rows,
}: {
  title: string
  rows: { label: string; value: string; color?: string; strong?: boolean }[]
}) {
  return (
    <div className="float min-w-36 px-3.5 py-2.5 text-xs text-ink">
      <p className="mb-1.5 font-semibold">{title}</p>
      {rows.map((row) => (
        <p key={row.label} className={row.strong ? 'flex justify-between gap-6 py-px font-semibold' : 'flex justify-between gap-6 py-px text-ink-2'}>
          <span className="inline-flex items-center gap-2">
            {row.color && <span className="size-2 rounded-[2px]" style={{ background: row.color }} />}
            {row.label}
          </span>
          <span className="tnum text-ink">{row.value}</span>
        </p>
      ))}
    </div>
  )
}

/** Names the series of a chart. Text stays in ink, the colour sits beside it. */
export function Legend({ items }: { items: { label: string; color: string; dashed?: boolean }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-2">
      {items.map((item) => (
        <li key={item.label} className="inline-flex items-center gap-2">
          <svg viewBox="0 0 14 8" className="h-2 w-3.5" aria-hidden="true">
            {item.dashed ? (
              <path d="M0 4h14" stroke={item.color} strokeWidth="2" strokeDasharray="4 2.5" />
            ) : (
              <rect x="2" width="10" height="8" rx="2" fill={item.color} />
            )}
          </svg>
          {item.label}
        </li>
      ))}
    </ul>
  )
}
