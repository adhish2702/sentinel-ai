import type { ReactNode } from 'react'
import { DASH } from '@/lib/format'

/** A number that may be missing. Missing values say why on hover and to screen readers. */
export function Value({
  children,
  missing,
  reason,
}: {
  children: ReactNode
  missing: boolean
  reason: string
}) {
  if (!missing) return children
  return (
    <span title={reason} className="cursor-help text-ink-3">
      <span aria-hidden="true">{DASH}</span>
      <span className="sr-only">Not available: {reason}</span>
    </span>
  )
}

export const NO_EVENTS = 'Event data covers 2015/16 in four leagues only.'
export const NO_SCORE = 'Scores need at least 900 minutes and a trained player model.'
