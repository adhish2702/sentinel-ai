import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { cx } from '@/lib/cx'

/** A button with a small panel under it. Closes on Escape, on a click elsewhere and when the page changes. */
export function Popover({
  label,
  trigger,
  children,
  onOpen,
  triggerClassName,
  className,
}: {
  label: string
  trigger: ReactNode
  children: ReactNode | ((close: () => void) => ReactNode)
  onOpen?: () => void
  triggerClassName?: string
  className?: string
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const { pathname, search } = useLocation()
  const [place, setPlace] = useState(pathname + search)
  if (place !== pathname + search) {
    setPlace(pathname + search)
    setOpen(false)
  }

  useEffect(() => {
    if (!open) return
    const outside = (event: PointerEvent) => !root.current?.contains(event.target as Node) && setOpen(false)
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      button.current?.focus()
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  return (
    <div
      ref={root}
      className="relative"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false)
      }}
    >
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        title={label}
        onClick={() => {
          if (!open) onOpen?.()
          setOpen(!open)
        }}
        className={triggerClassName}
      >
        {trigger}
      </button>
      {open && (
        <div id={id} role="group" aria-label={label} className={cx('absolute top-full right-0 z-50 mt-2 origin-top-right animate-pop float', className)}>
          {typeof children === 'function' ? children(() => setOpen(false)) : children}
        </div>
      )}
    </div>
  )
}
