import { useId, useRef, useState, type ReactNode } from 'react'
import { cx } from '@/lib/cx'
import { Label } from './Controls'

/** Searchable single choice, following the ARIA combobox pattern with a listbox popup. */
export function Combobox<T>({
  label,
  hideLabel,
  placeholder,
  selectedText,
  query,
  onQuery,
  items,
  itemKey,
  renderItem,
  onSelect,
  loading,
  emptyText = 'No matches',
  inputClassName,
  className,
  clearOnSelect,
}: {
  label: string
  hideLabel?: boolean
  placeholder?: string
  /** Text of the current choice, shown while the field is not being edited. */
  selectedText?: string
  query: string
  onQuery: (text: string) => void
  items: T[]
  itemKey: (item: T) => string | number
  renderItem: (item: T) => ReactNode
  onSelect: (item: T) => void
  loading?: boolean
  emptyText?: string
  inputClassName?: string
  className?: string
  clearOnSelect?: boolean
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [index, setIndex] = useState(0)
  const list = useRef<HTMLUListElement>(null)
  const highlighted = Math.min(index, Math.max(0, items.length - 1))

  function choose(item: T) {
    onSelect(item)
    setOpen(false)
    onQuery('')
  }
  function move(next: number) {
    const target = (next + items.length) % Math.max(1, items.length)
    setIndex(target)
    list.current?.children[target]?.scrollIntoView?.({ block: 'nearest' })
  }

  return (
    <div
      className={cx('relative', className)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setOpen(false)
          if (query) onQuery('')
        }
      }}
    >
      {!hideLabel && <Label htmlFor={id}>{label}</Label>}
      <input
        id={id}
        role="combobox"
        aria-label={hideLabel ? label : undefined}
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={open && items.length ? `${id}-${highlighted}` : undefined}
        autoComplete="off"
        spellCheck={false}
        className={cx('field', inputClassName)}
        placeholder={open && selectedText ? selectedText : placeholder}
        value={open ? query : (clearOnSelect ? query : (selectedText ?? query))}
        onFocus={() => {
          setOpen(true)
          setIndex(0)
        }}
        onClick={() => setOpen(true)}
        onChange={(event) => {
          setOpen(true)
          setIndex(0)
          onQuery(event.target.value)
        }}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown') {
            event.preventDefault()
            if (open) move(highlighted + 1)
            else setOpen(true)
          } else if (event.key === 'ArrowUp') {
            event.preventDefault()
            move(highlighted - 1)
          } else if (event.key === 'Enter' && open && items[highlighted]) {
            event.preventDefault()
            choose(items[highlighted])
          } else if (event.key === 'Escape') {
            setOpen(false)
          }
        }}
      />
      {open && (
        <ul
          ref={list}
          id={`${id}-list`}
          role="listbox"
          aria-label={label}
          className="absolute top-full right-0 left-0 z-40 mt-1 max-h-72 overflow-y-auto rounded-md border border-edge bg-raise py-1 text-left text-sm shadow-[0_12px_32px_rgb(0_0_0/0.5)]"
        >
          {items.map((item, position) => (
            // The input owns the keyboard: options are reached with the arrow keys, not with Tab.
            // eslint-disable-next-line jsx-a11y/click-events-have-key-events
            <li
              key={itemKey(item)}
              id={`${id}-${position}`}
              role="option"
              tabIndex={-1}
              aria-selected={position === highlighted}
              className={cx('cursor-pointer px-3 py-2', position === highlighted && 'bg-edge/60')}
              onMouseEnter={() => setIndex(position)}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(item)}
            >
              {renderItem(item)}
            </li>
          ))}
          {items.length === 0 && (
            <li role="option" aria-selected={false} aria-disabled className="px-3 py-2 text-ink-2">
              {loading ? 'Searching' : emptyText}
            </li>
          )}
        </ul>
      )}
    </div>
  )
}
