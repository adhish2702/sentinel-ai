import { useState, type ReactNode } from 'react'
import { Icon } from '@/app/icons'
import { cx } from '@/lib/cx'
import { PITCH } from './geometry'
import { useRoving } from './useRoving'

export interface Mark {
  id: string | number
  x: number
  y: number
  /** Read out on focus. Must carry everything the tooltip shows. */
  label: string
  tip: ReactNode
  draw: (active: boolean) => ReactNode
  onSelect?: () => void
}

interface Props {
  label: string
  marks?: Mark[]
  /** Drawn on the grass, below the lines. */
  surface?: ReactNode
  /** Drawn above the lines and below the marks. */
  under?: ReactNode
  /** Drawn above the marks, never interactive. */
  over?: ReactNode
  crop?: 'full' | 'attacking-half'
  rowSize?: number
  className?: string
  activeId?: string | number | null
  onActive?: (id: string | number | null) => void
  directions?: { left?: string; right?: string }
}

const VIEW = { full: [-2.5, -2.5, 125, 85], 'attacking-half': [57.5, -2.5, 65, 85] } as const

export function PitchLines() {
  return (
    <g fill="none" stroke="var(--color-chalk)" strokeWidth="0.32" strokeOpacity="0.85">
      <rect x="0" y="0" width={PITCH.length} height={PITCH.width} />
      <path d="M60 0v80M0 18h18v44H0M120 18h-18v44h18M0 30h6v20H0M120 30h-6v20h6" />
      <circle cx="60" cy="40" r="10" />
      <path d="M18 32a10 10 0 0 1 0 16M102 32a10 10 0 0 0 0 16" />
      <path d="M0 36h-1.8v8H0M120 36h1.8v8H120" />
      <path d="M0 1a1 1 0 0 0 1-1M119 0a1 1 0 0 0 1 1M1 80a1 1 0 0 0-1-1M120 79a1 1 0 0 0-1 1" />
      <g fill="var(--color-chalk)" stroke="none">
        <circle cx="60" cy="40" r="0.5" />
        <circle cx="12" cy="40" r="0.4" />
        <circle cx="108" cy="40" r="0.4" />
      </g>
    </g>
  )
}

export function PitchStage({
  label,
  marks = [],
  surface,
  under,
  over,
  crop = 'full',
  rowSize,
  className,
  activeId,
  onActive,
  directions,
}: Props) {
  const [own, setOwn] = useState<string | number | null>(null)
  const active = activeId === undefined ? own : activeId
  const setActive = (id: string | number | null) => {
    setOwn(id)
    onActive?.(id)
  }
  const roving = useRoving(marks.length, rowSize)
  const [left, top, width, height] = VIEW[crop]
  const shown = marks.find((mark) => mark.id === active)
  // The active mark is drawn last so that neighbours never cover it. DOM order stays put for the keyboard.
  return (
    <figure className={cx('relative', className)} aria-label={label}>
      <svg
        viewBox={`${left} ${top} ${width} ${height}`}
        className="block w-full rounded-md bg-pitch select-none"
        role="group"
        aria-label={`${label}. ${marks.length ? 'Use the arrow keys to move between marks.' : ''}`}
      >
        {surface}
        <PitchLines />
        {under}
        {marks.map((mark, index) => (
          <g
            key={mark.id}
            data-mark=""
            role={mark.onSelect ? 'button' : 'img'}
            aria-label={mark.label}
            className={cx(mark.onSelect && 'cursor-pointer')}
            onMouseEnter={() => setActive(mark.id)}
            onMouseLeave={() => setActive(null)}
            onFocus={() => setActive(mark.id)}
            onBlur={() => setActive(null)}
            onClick={mark.onSelect ?? (() => setActive(mark.id))}
            {...roving(index)}
          >
            {mark.draw(mark.id === active)}
          </g>
        ))}
        {shown && (
          <g pointerEvents="none" aria-hidden="true">
            {shown.draw(true)}
          </g>
        )}
        {over && <g pointerEvents="none">{over}</g>}
      </svg>
      {directions && (
        <figcaption className="mt-1.5 flex justify-between gap-4 text-xs text-ink-3">
          <span>{directions.left && (
              <span className="inline-flex items-center gap-1">
                <Icon name="left" className="size-3" /> {directions.left}
              </span>
            )}</span>
          <span className="text-right">{directions.right && (
              <span className="inline-flex items-center gap-1">
                {directions.right} <Icon name="right" className="size-3" />
              </span>
            )}</span>
        </figcaption>
      )}
      {shown && (
        <Tip x={(shown.x - left) / width} y={(shown.y - top) / height}>
          {shown.tip}
        </Tip>
      )}
    </figure>
  )
}

/** Tooltip placed by its share of the parent box. Flips near the edges so it is never clipped. */
export function Tip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  const horizontal = x < 0.22 ? '0%' : x > 0.78 ? '-100%' : '-50%'
  const below = y < 0.38
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute z-30 w-max max-w-60 float px-3.5 py-2.5 text-xs text-ink"
      style={{
        left: `${x * 100}%`,
        top: `${y * 100}%`,
        transform: `translate(${horizontal}, ${below ? '14px' : 'calc(-100% - 14px)'})`,
      }}
    >
      {children}
    </div>
  )
}
