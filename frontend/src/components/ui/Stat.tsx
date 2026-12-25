import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Icon, type IconName } from '@/app/icons'
import { cx } from '@/lib/cx'

/** One figure of a list of figures. Belongs in a `<dl>`. */
export function Stat({ label, value, note, big }: { label: string; value: ReactNode; note?: ReactNode; big?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd className={cx('order-first display tnum', big ? 'text-3xl' : 'text-2xl')}>{value}</dd>
      {note && <dd className="text-xs text-ink-3">{note}</dd>}
    </div>
  )
}

/** A headline number that opens the page behind it. */
export function StatCard({
  icon,
  label,
  value,
  note,
  to,
  children,
}: {
  icon: IconName
  label: string
  value: ReactNode
  note?: ReactNode
  to: string
  children?: ReactNode
}) {
  return (
    <Link to={to} className="group relative flex min-w-0 flex-col gap-5 overflow-hidden panel panel-link p-4 sm:p-5">
      <span className="flex items-center justify-between gap-3 text-sm text-ink-2">
        {label}
        <Icon name={icon} className="size-4.5 shrink-0 text-ink-3 transition-colors group-hover:text-accent max-sm:hidden" />
      </span>
      <span>
        <span className="flex items-center justify-between gap-3">
          <span className="block display text-2xl tnum sm:text-3xl">{value}</span>
          {children}
        </span>
        {note && <span className="mt-1.5 block text-xs text-ink-3">{note}</span>}
      </span>
    </Link>
  )
}

/** A share of a whole as an arc that opens at the bottom, like the edge of a penalty area. */
export function Dial({
  value,
  label,
  text,
  className = 'size-24',
}: {
  /** 0 to 1. */
  value: number
  label: string
  text: ReactNode
  className?: string
}) {
  const share = Math.min(1, Math.max(0, value))
  const length = 0.75
  return (
    <span role="img" aria-label={label} className={cx('relative inline-grid shrink-0 place-items-center', className)}>
      <svg viewBox="0 0 40 40" className="absolute inset-0 size-full rotate-135" aria-hidden="true">
        <circle cx="20" cy="20" r="17" pathLength="1" fill="none" stroke="var(--color-line)" strokeWidth="3" strokeLinecap="round" strokeDasharray={`${length} 1`} />
        {share > 0 && (
          <circle
            cx="20"
            cy="20"
            r="17"
            pathLength="1"
            fill="none"
            stroke="var(--color-accent)"
            strokeWidth="3"
            strokeLinecap="round"
            strokeDasharray={`${length * share} 1`}
            className="transition-[stroke-dasharray] duration-700 ease-out"
          />
        )}
      </svg>
      <span aria-hidden="true" className="relative display tnum">
        {text}
      </span>
    </span>
  )
}

/** Initials stand in for a photograph: the open data holds no pictures, and none are borrowed. */
export function Monogram({ name, className = 'size-10 text-sm' }: { name: string; className?: string }) {
  const words = name.trim().split(/\s+/)
  const initials = `${words[0]?.[0] ?? ''}${words.length > 1 ? (words.at(-1)?.[0] ?? '') : ''}`.toUpperCase()
  return (
    <span aria-hidden="true" className={cx('inline-grid shrink-0 place-items-center rounded-full border border-edge bg-raise display text-ink', className)}>
      {initials}
    </span>
  )
}
