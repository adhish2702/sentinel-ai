import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router'
import { cx } from '@/lib/cx'

type Variant = 'primary' | 'secondary' | 'quiet' | 'danger'

const base =
  'inline-flex items-center justify-center gap-2 rounded-md text-sm font-semibold whitespace-nowrap transition-[background-color,border-color,color,box-shadow,transform] duration-150 active:not-disabled:translate-y-px disabled:opacity-50'
const sizes = { md: 'h-10 px-4 sm:h-9.5', sm: 'h-8 px-3' }
const variants: Record<Variant, string> = {
  primary: 'bg-accent text-night hover:not-disabled:bg-accent-bright hover:not-disabled:shadow-[0_0_0_4px_rgb(185_245_106/0.14)]',
  secondary: 'border border-edge bg-raise text-ink hover:not-disabled:border-ink-3 hover:not-disabled:bg-edge/45',
  quiet: 'text-ink-2 hover:not-disabled:bg-raise hover:not-disabled:text-ink',
  danger: 'border border-loss/70 text-ink hover:not-disabled:border-loss hover:not-disabled:bg-loss/20',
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

/** The look of a button for a plain link: a download, or an address outside the app. */
export const buttonClass = ({ variant = 'secondary', size = 'md', className }: Shared & { className?: string }) => cx(base, sizes[size], variants[variant], className)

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
