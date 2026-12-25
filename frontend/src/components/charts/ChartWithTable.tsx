import { useId, useState, type ReactNode } from 'react'
import { cx } from '@/lib/cx'

/** Every chart carries the numbers behind it as a real table, one keypress away. */
export function ChartWithTable({
  label,
  columns,
  rows,
  children,
  controls,
  className,
}: {
  /** One sentence that says what the chart shows, for people who cannot see it. */
  label: string
  columns: string[]
  rows: (string | number)[][]
  children: ReactNode
  controls?: ReactNode
  className?: string
}) {
  const [asTable, setAsTable] = useState(false)
  const id = useId()
  return (
    <div className={className}>
      <div id={id}>
        {asTable ? (
          <div className="max-h-80 overflow-auto" role="region" aria-label={label} tabIndex={0}>
            <table className="w-full border-separate border-spacing-0 text-sm">
              <caption className="sr-only">{label}</caption>
              <thead>
                <tr>
                  {columns.map((column, index) => (
                    <th
                      key={column}
                      scope="col"
                      className={cx(
                        'sticky top-0 border-b border-edge bg-sheet py-1.5 pr-4 text-xs font-medium text-ink-2',
                        index === 0 ? 'text-left' : 'text-right',
                      )}
                    >
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, r) => (
                  <tr key={r}>
                    {row.map((cell, c) => (
                      <td key={c} className={cx('border-b border-line py-1 pr-4', c === 0 ? 'text-left' : 'text-right')}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div role="group" aria-label={label}>
            {children}
          </div>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">{!asTable && controls}</div>
        <button
          type="button"
          aria-controls={id}
          aria-pressed={asTable}
          onClick={() => setAsTable((value) => !value)}
          className="ml-auto py-1 text-xs link"
        >
          {asTable ? 'Show the chart' : 'Show as a table'}
        </button>
      </div>
    </div>
  )
}
