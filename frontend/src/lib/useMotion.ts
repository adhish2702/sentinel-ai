import { usePreferences } from '@/app/preferences'

/** Settings for a Recharts series: it draws itself once, unless the reader asked for no movement. */
export function useSeriesMotion() {
  const { reduced_motion } = usePreferences()
  const system = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  return { isAnimationActive: !reduced_motion && !system, animationDuration: 650, animationEasing: 'ease-out' } as const
}
