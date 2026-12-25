import { useMemo, useState, type ReactNode } from 'react'
import { cx } from '@/lib/cx'

export interface Column<T> {
  key: string
  header: ReactNode
  /** Full name of an abbreviated header. */
  title?: string
  align?: 'left' | 'right' | 'center'
  cell: (row: T, index: number) => ReactNode
  /** Makes the column sortable in the browser. Nulls always sink to the bottom. */
  sort?: (row: T) => number | string | null | undefined
  /** Makes the column sortable by the server under this key. */
  sortKey?: string
  className?: string
}

export interface SortState {
  key: string
  order: 'asc' | 'desc'
}

interface Props<T> {
  caption: string
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
  sort?: SortState
  onSort?: (next: SortState) => void
  initialSort?: SortState
  isSelected?: (row: T) => boolean
  /** Keeps the header in view for long tables that scroll inside their own box. */
  maxHeight?: string
  onRowHover?: (row: T | null) => void
}

function compare(a: number | string | null | undefined, b: number | string | null | undefined, order: 'asc' | 'desc') {
  const emptyA = a === null || a === undefined
  const emptyB = b === null || b === undefined
  if (emptyA || emptyB) return emptyA && emptyB ? 0 : emptyA ? 1 : -1
  const result = typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b))
  return order === 'asc' ? result : -result
}

export function DataTable<T>({
  caption,
  columns,
  rows,
  rowKey,
  sort,
  onSort,
  initialSort,
  isSelected,
  maxHeight,
  onRowHover,
}: Props<T>) {
  const [local, setLocal] = useState<SortState | undefined>(initialSort)
  const active = onSort ? sort : local

  const ordered = useMemo(() => {
    if (onSort || !local) return rows
    const accessor = columns.find((column) => column.key === local.key)?.sort
    if (!accessor) return rows
    return [...rows].sort((a, b) => compare(accessor(a), accessor(b), local.order))
  }, [rows, columns, local, onSort])

  function toggle(key: string, startAscending: boolean) {
    const next: SortState = {
      key,
      order: active?.key === key ? (active.order === 'desc' ? 'asc' : 'desc') : startAscending ? 'asc' : 'desc',
    }
    if (onSort) onSort(next)
    else setLocal(next)
  }

  return (
    <div
      className="relative overflow-x-auto overscroll-x-contain"
      style={maxHeight ? { maxHeight, overflowY: 'auto' } : undefined}
      role="region"
      aria-label={caption}
      tabIndex={0}
    >
      <table className="w-full border-separate border-spacing-0 text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((column, index) => {
              const id = column.sortKey ?? column.key
              const sortable = !!(column.sort || column.sortKey)
              const current = active?.key === id
              const align = column.align ?? 'left'
              return (
                <th
                  key={column.key}
                  scope="col"
                  title={column.title}
                  aria-sort={current ? (active.order === 'asc' ? 'ascending' : 'descending') : undefined}
                  className={cx(
                    'h-9 border-b border-edge bg-sheet px-2.5 text-xs font-medium whitespace-nowrap text-ink-2',
                    align === 'right' && 'text-right',
                    align === 'center' && 'text-center',
                    align === 'left' && 'text-left',
                    index === 0 && 'sticky left-0 z-20 pl-1',
                    maxHeight && 'sticky top-0 z-10',
                    index === 0 && maxHeight && 'z-30',
                  )}
                >
                  {sortable ? (
                    <button
                      type="button"
                      onClick={() => toggle(id, align === 'left')}
                      className={cx(
                        'inline-flex h-9 items-center gap-1 transition-colors hover:text-ink',
                        align === 'right' && 'flex-row-reverse',
                        current && 'text-ink',
                      )}
                    >
                      {column.header}
                      <svg viewBox="0 0 8 10" className="h-2.5 w-2" aria-hidden="true">
                        <path d="M4 0 7 4H1z" fill="currentColor" opacity={current && active.order === 'asc' ? 1 : 0.25} />
                        <path d="M4 10 1 6h6z" fill="currentColor" opacity={current && active.order === 'desc' ? 1 : 0.25} />
                      </svg>
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {ordered.map((row, rowIndex) => {
            const selected = isSelected?.(row)
            return (
              <tr
                key={rowKey(row)}
                className={cx('group', selected && 'bg-accent-dim')}
                aria-selected={isSelected ? !!selected : undefined}
                onMouseEnter={onRowHover ? () => onRowHover(row) : undefined}
                onMouseLeave={onRowHover ? () => onRowHover(null) : undefined}
              >
                {columns.map((column, index) => {
                  const align = column.align ?? 'left'
                  const Cell = index === 0 ? 'th' : 'td'
                  return (
                    <Cell
                      key={column.key}
                      scope={index === 0 ? 'row' : undefined}
                      className={cx(
                        'h-(--row) border-b border-line px-2.5 font-normal whitespace-nowrap transition-colors group-last:border-b-0 group-hover:bg-raise',
                        align === 'right' && 'text-right',
                        align === 'center' && 'text-center',
                        align === 'left' && 'text-left',
                        index === 0 && 'sticky left-0 z-10 pl-1',
                        index === 0 && (selected ? 'bg-accent-dim' : 'bg-sheet'),
                        column.className,
                      )}
                    >
                      {column.cell(row, rowIndex)}
                    </Cell>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function Pagination({
  page,
  pageSize,
  total,
  onPage,
  noun,
}: {
  page: number
  pageSize: number
  total: number
  onPage: (page: number) => void
  noun: string
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1
  const button =
    'inline-flex h-9 items-center gap-1.5 rounded-md border border-line px-3 text-sm transition-colors hover:not-disabled:border-ink-3 hover:not-disabled:text-ink disabled:opacity-45 sm:h-8'
  return (
    <nav aria-label={`${noun} pages`} className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm text-ink-2">
      <p className="tnum">
        {first.toLocaleString('en-GB')} to {Math.min(page * pageSize, total).toLocaleString('en-GB')} of{' '}
        {total.toLocaleString('en-GB')} {noun}
      </p>
      <div className="flex items-center gap-2">
        <button type="button" className={button} disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </button>
        <span className="tnum">
          Page {page} of {pages.toLocaleString('en-GB')}
        </span>
        <button type="button" className={button} disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
        </button>
      </div>
    </nav>
  )
}
