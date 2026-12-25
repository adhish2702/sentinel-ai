import { useEffect, useRef, type ReactNode } from 'react'
import { Button } from './Button'

/** Native dialog: focus trapping, Escape and the inert background come from the browser. */
export function Dialog({
  title,
  onClose,
  children,
  wide,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    if (dialog && !dialog.open) dialog.showModal()
    return () => dialog?.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="sheet-dialog m-auto max-h-[85dvh] overflow-y-auto rounded-lg border border-edge bg-sheet p-0 text-ink shadow-float"
      style={{ width: `min(92vw, ${wide ? '60rem' : '30rem'})` }}
    >
      <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-line bg-sheet px-5 py-4">
        <h2>{title}</h2>
        <button type="button" onClick={onClose} aria-label="Close" className="-m-2 rounded-md p-2 text-ink-2 transition-colors hover:bg-raise hover:text-ink">
          <svg viewBox="0 0 16 16" className="size-4" aria-hidden="true">
            <path d="m3 3 10 10M13 3 3 13" stroke="currentColor" strokeWidth="1.8" />
          </svg>
        </button>
      </div>
      <div className="px-5 py-4">{children}</div>
    </dialog>
  )
}

export function ConfirmDialog({
  title,
  children,
  action,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  title: string
  children: ReactNode
  action: string
  busy?: boolean
  error?: string
  onConfirm: () => void
  onClose: () => void
}) {
  return (
    <Dialog title={title} onClose={onClose}>
      <div className="text-sm text-ink-2">{children}</div>
      {error && (
        <p role="alert" className="mt-3 border-l-2 border-loss pl-3 text-sm">
          {error}
        </p>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={onClose}>Keep it</Button>
        <Button variant="danger" busy={busy} onClick={onConfirm}>
          {action}
        </Button>
      </div>
    </Dialog>
  )
}
