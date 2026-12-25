import { Button } from '@/components/ui/Button'

/**
 * The one button of an account form. A ball rests beside the label, runs to the far end when the button
 * is pointed at, leaves with the click and is passed back and forth while the server answers.
 * The movement is in index.css (`.kick`).
 */
export function KickButton({ busy, children }: { busy: boolean; children: string }) {
  return (
    <Button type="submit" variant="primary" disabled={busy} aria-busy={busy || undefined} className="kick w-full disabled:opacity-90! sm:h-11">
      <span>{children}</span>
      <span aria-hidden="true" className="kick-lane">
        <span className="kick-trail" />
        <span className="kick-ball" />
      </span>
    </Button>
  )
}
