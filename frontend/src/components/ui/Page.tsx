import { useEffect, type ReactNode } from 'react'
import { cx } from '@/lib/cx'

export function Page({
  title,
  intro,
  actions,
  children,
  heading = true,
}: {
  title: string
  intro?: ReactNode
  actions?: ReactNode
  children: ReactNode
  /** Pages that draw their own heading (a scoreline, a player name) turn the default one off. */
  heading?: boolean
}) {
  useEffect(() => {
    document.title = `${title} | Sentinel AI`
  }, [title])
  return (
    <div className="mx-auto w-full max-w-[1560px] px-4 pt-6 pb-14 sm:px-6 lg:px-8">
      {heading && (
        <header className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
          <div className="min-w-0">
            <h1>{title}</h1>
            {intro && <div className="mt-1.5 max-w-[78ch] text-sm text-pretty text-ink-2">{intro}</div>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </div>
  )
}

/** A titled block. Sections are divided by space and a rule, not boxed in cards. */
export function Section({
  title,
  note,
  actions,
  children,
  className,
  id,
}: {
  title: string
  note?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
  id?: string
}) {
  return (
    <section className={cx('min-w-0', className)} aria-label={title} id={id}>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div className="min-w-0">
          <h2>{title}</h2>
          {note && <div className="mt-0.5 max-w-[78ch] text-sm text-pretty text-ink-2">{note}</div>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: 'info' | 'flag' }) {
  return (
    <div
      className={cx(
        'rounded-sm px-3 py-2 text-sm',
        tone === 'flag' ? 'border-l-2 border-flag bg-flag-dim text-ink' : 'bg-sheet text-ink-2',
      )}
    >
      {children}
    </div>
  )
}
