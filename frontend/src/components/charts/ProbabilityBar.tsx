import { OUTCOMES, probabilitySegments } from '@/lib/probability'
import type { Outcome, OutcomeProbabilities } from '@/types/api'
import { cx } from '@/lib/cx'

export const OUTCOME_COLOR: Record<Outcome, string> = {
  home: 'var(--color-home)',
  draw: 'var(--color-draw)',
  away: 'var(--color-away)',
}
/** Ink that reads on each zone. */
const OUTCOME_INK: Record<Outcome, string> = { home: 'text-night', draw: 'text-ink', away: 'text-night' }

type Labels = Record<Outcome, string>
export const outcomeLabels = (home: string, away: string): Labels => ({
  home: `${home} win`,
  draw: 'Draw',
  away: `${away} win`,
})

/** Thin version for tables: three blocks, numbers printed beside it by the caller. */
export function ProbabilityStrip({ value, labels }: { value: OutcomeProbabilities; labels: Labels }) {
  const segments = probabilitySegments(value)
  return (
    <div
      role="img"
      aria-label={segments.map((segment) => `${labels[segment.outcome]} ${segment.percent}%`).join(', ')}
      className="flex h-2 w-full gap-[2px]"
    >
      {segments.map((segment) => (
        <span
          key={segment.outcome}
          title={`${labels[segment.outcome]} ${segment.percent}%`}
          className="h-full first:rounded-l-full last:rounded-r-full"
          style={{ width: `${segment.share * 100}%`, background: OUTCOME_COLOR[segment.outcome] }}
        />
      ))}
    </div>
  )
}

/**
 * The product's central figure: a pitch cut into three zones, each as long as its probability.
 * Home defends the left goal, away the right, so the zones sit where the teams stand.
 */
export function PitchBar({
  value,
  labels,
  size = 'strip',
}: {
  value: OutcomeProbabilities
  labels: Labels
  size?: 'strip' | 'hero'
}) {
  const segments = probabilitySegments(value)
  const hero = size === 'hero'
  return (
    <figure
      aria-label={segments.map((segment) => `${labels[segment.outcome]} ${segment.percent}%`).join(', ')}
      className="w-full"
    >
      <div className={cx('relative w-full overflow-hidden rounded-[14px]', hero ? 'h-44 sm:h-60 lg:h-72' : 'h-32 sm:h-40')}>
        <div className="absolute inset-0 flex gap-[3px]">
          {segments.map((segment) => (
            <div
              key={segment.outcome}
              className="h-full transition-[width] duration-700 ease-out"
              style={{ width: `${segment.share * 100}%`, background: OUTCOME_COLOR[segment.outcome] }}
            />
          ))}
        </div>
        {/* Mown stripes, as on the real thing. */}
        <div
          aria-hidden="true"
          className="absolute inset-0"
          style={{ background: 'repeating-linear-gradient(90deg, rgb(255 255 255 / 0.045) 0 8.333%, transparent 8.333% 16.666%)' }}
        />
        <svg
          viewBox="0 0 120 30"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
          aria-hidden="true"
          fill="none"
          stroke="white"
          strokeOpacity="0.42"
          strokeWidth="1.5"
        >
          <path vectorEffect="non-scaling-stroke" d="M60 0v30M0 5h13v20H0M120 5h-13v20h13M0 10.5h4.5v9H0M120 10.5h-4.5v9h4.5" />
        </svg>
        <span
          aria-hidden="true"
          className="absolute top-1/2 left-1/2 aspect-square h-3/5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] border-white/42"
        />
        <div aria-hidden="true" className="absolute inset-0 flex gap-[3px]">
          {segments.map((segment) => (
            <div
              key={segment.outcome}
              style={{ width: `${segment.share * 100}%` }}
              className={cx('@container flex min-w-0 flex-col justify-end p-2.5 sm:p-4', OUTCOME_INK[segment.outcome])}
            >
              {segment.share >= 0.07 && (
                <span className={cx('display leading-none', hero ? 'text-[min(5.5rem,32cqw)]' : 'text-[min(3.25rem,34cqw)]')}>
                  {segment.percent}%
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
      <figcaption className="mt-2.5 flex justify-between gap-3 text-sm">
        {OUTCOMES.map((outcome, index) => {
          const segment = segments[index]!
          return (
            <span
              key={outcome}
              className={cx('flex min-w-0 items-baseline gap-2', index === 1 && 'justify-center', index === 2 && 'justify-end text-right')}
            >
              <span aria-hidden="true" className="size-2.5 shrink-0 rounded-[3px]" style={{ background: OUTCOME_COLOR[outcome] }} />
              <span className="min-w-0">
                {labels[outcome]}
                {segment.share < 0.07 && <span className="tnum text-ink-2"> {segment.percent}%</span>}
              </span>
            </span>
          )
        })}
      </figcaption>
    </figure>
  )
}
