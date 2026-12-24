import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router'
import { cx } from '@/lib/cx'

type Variant = 'primary' | 'secondary' | 'quiet' | 'danger'

const base =
  'inline-flex items-center justify-center gap-2 rounded-md text-sm font-semibold whitespace-nowrap transition-colors disabled:opacity-55'
const sizes = { md: 'h-10 px-4 sm:h-9', sm: 'h-8 px-3' }
const variants: Record<Variant, string> = {
  primary: 'bg-flag text-night hover:not-disabled:bg-[#ffe27a]',
  secondary: 'border border-edge bg-raise text-ink hover:not-disabled:border-ink-3',
  quiet: 'text-ink-2 hover:not-disabled:bg-raise hover:not-disabled:text-ink',
  danger: 'border border-loss text-ink hover:not-disabled:bg-loss/20',
}

interface Shared {
  variant?: Variant
  size?: keyof typeof sizes
}

export function Button({
  variant = 'secondary',
  size = 'md',
  busy = false,
  className,
  children,
  disabled,
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & Shared & { busy?: boolean; children: ReactNode }) {
  return (
    <button
      type={type}
      className={cx(base, sizes[size], variants[variant], className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy && <Spinner />}
      {children}
    </button>
  )
}

export function ButtonLink({ variant = 'secondary', size = 'md', className, ...rest }: LinkProps & Shared) {
  return <Link className={cx(base, sizes[size], variants[variant], className)} {...rest} />
}

export function Spinner() {
  return (
    <svg viewBox="0 0 16 16" className="size-3.5 animate-spin" aria-hidden="true">
      <circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" strokeWidth="2" opacity=".3" />
      <path d="M8 2a6 6 0 0 1 6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}
