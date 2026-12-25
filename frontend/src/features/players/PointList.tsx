import { Icon } from '@/app/icons'
import { cx } from '@/lib/cx'

/** Strengths or weaknesses. The API writes each line as "Measure: explanation". */
export function PointList({ lines, empty, good }: { lines: string[]; empty: string; good?: boolean }) {
  if (lines.length === 0) return <p className="text-sm text-ink-2">{empty}</p>
  return (
    <ul className="space-y-3 text-sm">
      {lines.map((line) => {
        const [name, ...rest] = line.split(': ')
        return (
          <li key={line} className="flex gap-3">
            <span
              aria-hidden="true"
              className={cx('mt-0.5 grid size-5 shrink-0 place-items-center rounded-full', good ? 'bg-gain/15 text-gain' : 'bg-loss/15 text-loss')}
            >
              <Icon name={good ? 'check' : 'down'} className="size-3" />
            </span>
            <span>
              <span className="block font-semibold">{name}</span>
              <span className="text-ink-2">{rest.join(': ')}</span>
            </span>
          </li>
        )
      })}
    </ul>
  )
}
