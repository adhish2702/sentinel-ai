import { useEffect, useRef, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router'
import { Icon } from '@/app/icons'
import { cx } from '@/lib/cx'

export interface Crumb {
  to: string
  label: string
}

export function Page({
  title,
  intro,
  actions,
  children,
  heading = true,
  back,
  tabs,
}: {
  title: string
  intro?: ReactNode
  actions?: ReactNode
  children: ReactNode
  /** Pages that draw their own heading (a scoreline, a player name) turn the default one off. */
  heading?: boolean
  /** The list this page belongs to. */
  back?: Crumb
  /** Pages of the same area. */
  tabs?: Crumb[]
}) {
  useEffect(() => {
    document.title = `${title} | Sentinel AI`
  }, [title])
  return (
    <div className="mx-auto w-full max-w-[1560px] animate-page px-4 pt-6 pb-16 sm:px-6 lg:px-8 lg:pt-8">
      {back && (
        <Link to={back.to} className="mb-3 -ml-1 inline-flex items-center gap-1 rounded-md py-1 pr-2 text-sm text-ink-2 transition-colors hover:text-ink">
          <Icon name="left" className="size-3.5" />
          {back.label}
        </Link>
      )}
      {heading && (
        <header className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
          <div className="min-w-0">
            <h1>{title}</h1>
            {intro && <div className="mt-1.5 max-w-[78ch] text-sm text-pretty text-ink-2">{intro}</div>}
          </div>
          {actions}
        </header>
      )}
      {tabs && <Tabs items={tabs} label={`${title} pages`} />}
      {children}
    </div>
  )
}

/** Links between the pages of one area. The strip scrolls sideways on a phone. */
function Tabs({ items, label }: { items: Crumb[]; label: string }) {
  const strip = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  useEffect(() => {
    // On a phone the strip is wider than the screen: bring the current page into it.
    const nav = strip.current
    const current = nav?.querySelector<HTMLElement>('[aria-current="page"]')
    if (nav && current) nav.scrollLeft = current.offsetLeft - (nav.clientWidth - current.offsetWidth) / 2
  }, [pathname])
  return (
    <nav ref={strip} aria-label={label} className="relative mb-6 overflow-x-auto border-b border-line [scrollbar-width:none]">
      <ul className="flex gap-1">
        {items.map((item) => (
          <li key={item.to}>
            <NavLink
              to={item.to}
              className={({ isActive }) =>
                cx(
                  'relative inline-flex h-10 items-center px-3 text-sm font-medium whitespace-nowrap transition-colors -outline-offset-2',
                  'after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-full after:transition-colors',
                  isActive ? 'text-ink after:bg-accent' : 'text-ink-2 hover:text-ink hover:after:bg-edge',
                )
              }
            >
              {item.label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}

/** A titled panel. `bare` leaves the box away, for sections made of panels themselves. */
export function Section({
  title,
  note,
  actions,
  children,
  className,
  id,
  bare,
}: {
  title: string
  note?: ReactNode
  actions?: ReactNode
  children?: ReactNode
  className?: string
  id?: string
  bare?: boolean
}) {
  return (
    <section className={cx('min-w-0', !bare && 'panel p-4 sm:p-5', className)} aria-label={title} id={id}>
      <div className={cx('flex flex-wrap items-start justify-between gap-x-6 gap-y-3', !!children && 'mb-4')}>
        <div className="min-w-[min(100%,13rem)] flex-1">
          <h2>{title}</h2>
          {note && <div className="mt-0.5 max-w-[78ch] text-sm text-pretty text-ink-2">{note}</div>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

/** Remarks on what a result means, one per line. */
export function Points({ lines, className }: { lines: ReactNode[]; className?: string }) {
  return (
    <ul className={cx('max-w-[90ch] space-y-2 text-sm text-ink-2', className)}>
      {lines.map((line, index) => (
        <li key={index} className="flex gap-2.5">
          <Icon name="insight" className="mt-0.5 size-4 shrink-0 text-cyan" />
          <span className="min-w-0">{line}</span>
        </li>
      ))}
    </ul>
  )
}

export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: 'info' | 'warn' }) {
  return (
    <div
      className={cx(
        'flex gap-2.5 rounded-md border px-3.5 py-2.5 text-sm',
        tone === 'warn' ? 'border-warn/35 bg-warn/8 text-ink' : 'border-line bg-raise/60 text-ink-2',
      )}
    >
      <Icon name={tone === 'warn' ? 'alert' : 'insight'} className={cx('mt-0.5 size-4 shrink-0', tone === 'warn' ? 'text-warn' : 'text-cyan')} />
      <div className="min-w-0">{children}</div>
    </div>
  )
}

/** The message under a form or action that failed. */
export function Problem({ children, className }: { children: ReactNode; className?: string }) {
  if (!children) return null
  return (
    <p role="alert" className={cx('flex gap-2.5 rounded-md border border-loss/40 bg-loss/10 px-3.5 py-2.5 text-sm', className)}>
      <Icon name="alert" className="mt-0.5 size-4 shrink-0 text-loss" />
      <span className="min-w-0">{children}</span>
    </p>
  )
}
