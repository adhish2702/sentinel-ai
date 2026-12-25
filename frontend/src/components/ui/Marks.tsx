import type { PositionGroup, ResultLetter } from '@/types/api'
import { cx } from '@/lib/cx'

export const POSITION_NAME: Record<PositionGroup, string> = {
  GK: 'Goalkeeper',
  DF: 'Defender',
  MF: 'Midfielder',
  FW: 'Forward',
}
export const POSITION_COLOR: Record<PositionGroup, string> = {
  GK: 'var(--color-gk)',
  DF: 'var(--color-df)',
  MF: 'var(--color-mf)',
  FW: 'var(--color-fw)',
}

/** Square, diamond, circle, triangle: position reads without colour. Centred on 0,0 with radius r. */
export function positionPath(group: PositionGroup, r: number): string {
  if (group === 'GK') return `M${-r * 0.88} ${-r * 0.88}h${r * 1.76}v${r * 1.76}h${-r * 1.76}z`
  if (group === 'DF') return `M0 ${-r * 1.2}L${r * 1.2} 0 0 ${r * 1.2} ${-r * 1.2} 0z`
  if (group === 'MF') return `M${-r} 0a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`
  return `M0 ${-r * 1.2}L${r * 1.15} ${r * 0.85}H${-r * 1.15}z`
}

export function PositionMark({ group, label = true }: { group: PositionGroup; label?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap" title={POSITION_NAME[group]}>
      <svg viewBox="-6 -6 12 12" className="size-2.5 shrink-0" aria-hidden="true">
        <path d={positionPath(group, 4.6)} fill={POSITION_COLOR[group]} />
      </svg>
      {label ? <span>{group}</span> : <span className="sr-only">{POSITION_NAME[group]}</span>}
    </span>
  )
}

const RESULT_NAME: Record<ResultLetter, string> = { W: 'Won', D: 'Drawn', L: 'Lost' }

/** Height carries the result as well as colour: wins sit high, draws in the middle, losses low. */
export function FormStrip({ form, className }: { form: ResultLetter[]; className?: string }) {
  if (form.length === 0) return <span className="text-ink-3">–</span>
  return (
    <span className={cx('inline-flex h-4 items-stretch gap-[3px] align-middle', className)}>
      <span className="sr-only">Last {form.length}, oldest first: {form.map((letter) => RESULT_NAME[letter]).join(', ')}</span>
      {form.map((letter, index) => (
        <span key={index} aria-hidden="true" title={RESULT_NAME[letter]} className="relative w-1.5">
          <span
            className={cx(
              'absolute inset-x-0 h-2 rounded-[1.5px]',
              letter === 'W' && 'top-0 bg-gain',
              letter === 'D' && 'top-1 bg-draw',
              letter === 'L' && 'bottom-0 bg-loss',
            )}
          />
        </span>
      ))}
    </span>
  )
}

export function ResultLetterMark({ result }: { result: ResultLetter }) {
  return (
    <span
      title={RESULT_NAME[result]}
      className={cx(
        'inline-block w-5 shrink-0 rounded-sm text-center text-xs leading-5 font-bold',
        result === 'W' && 'bg-gain text-night',
        result === 'D' && 'bg-draw text-ink',
        result === 'L' && 'bg-loss text-night',
      )}
    >
      {result}
    </span>
  )
}

export function Tag({ children, tone = 'plain', title }: { children: React.ReactNode; tone?: 'plain' | 'warn' | 'good' | 'bad'; title?: string }) {
  return (
    <span
      title={title}
      className={cx(
        'inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap',
        tone === 'warn' ? 'border-warn/45 bg-warn/10 text-warn' : 'border-line bg-raise text-ink-2',
      )}
    >
      {(tone === 'good' || tone === 'bad') && (
        <span aria-hidden="true" className={cx('size-1.5 rounded-full', tone === 'good' ? 'bg-gain' : 'bg-loss')} />
      )}
      {children}
    </span>
  )
}

/** 0-100 score as a number with a thin meter under it. */
export function ScoreMeter({ value, max = 100, digits = 0 }: { value: number; max?: number; digits?: number }) {
  return (
    <span className="inline-flex w-14 flex-col items-stretch gap-0.5 align-middle">
      <span className="tnum text-right leading-4 font-semibold">{value.toFixed(digits)}</span>
      <span aria-hidden="true" className="h-[3px] rounded-full bg-line">
        <span
          className={cx('block h-full rounded-full', value / max >= 0.75 ? 'bg-accent' : 'bg-ink-2')}
          style={{ width: `${Math.min(100, Math.max(0, (value / max) * 100))}%` }}
        />
      </span>
    </span>
  )
}
