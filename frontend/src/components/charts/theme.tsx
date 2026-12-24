/** Shared Recharts settings, so every chart has the same axes, grid and tooltip. */
export const AXIS = {
  tick: { fill: 'var(--color-ink-3)', fontSize: 11.5, fontFamily: 'var(--font-sans)' },
  tickLine: false,
  axisLine: { stroke: 'var(--color-line)' },
} as const
export const GRID = { stroke: 'var(--color-line)', strokeWidth: 1, vertical: false } as const
export const CURSOR = { stroke: 'var(--color-edge)', strokeWidth: 1 } as const

export function TooltipBox({
  title,
  rows,
}: {
  title: string
  rows: { label: string; value: string; color?: string; strong?: boolean }[]
}) {
  return (
    <div className="rounded-md border border-edge bg-raise px-3 py-2 text-xs text-ink shadow-[0_8px_24px_rgb(0_0_0/0.5)]">
      <p className="mb-1 font-semibold">{title}</p>
      {rows.map((row) => (
        <p key={row.label} className={row.strong ? 'flex justify-between gap-5' : 'flex justify-between gap-5 text-ink-2'}>
          <span className="inline-flex items-center gap-1.5">
            {row.color && <span className="h-0.5 w-3" style={{ background: row.color }} />}
            {row.label}
          </span>
          <span className="tnum">{row.value}</span>
        </p>
      ))}
    </div>
  )
}
