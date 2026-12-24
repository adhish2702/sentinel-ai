/** Sixteen-pixel line icons drawn for this product: tactics boards, flags and pitch markings. */
const PATHS = {
  dashboard: 'M2 13.5h12M3.5 11V7M7 11V3M10.5 11V5.5M13.5 11V8.5',
  matches: 'M1.5 3h13v10h-13zM8 3v10M8 6.2a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6M1.5 6h2v4h-2M14.5 6h-2v4h2',
  predict: 'M1.5 6h13v4h-13zM6.5 6v4M9.5 6v4M4 3.5v-1M12 13.5v-1',
  players: 'M5.5 2 2 4l1.2 3 1.3-.6V14h7V6.4l1.3.6L14 4l-3.5-2a2.5 2.5 0 0 1-5 0z',
  compare: 'M8 2v12M6.5 4.5h-4M6.5 8H4M6.5 11.5h-5M9.5 4.5H12M9.5 8h5M9.5 11.5h3',
  scouting: 'M7 2.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9M10.3 10.3 14 14M7 5v4M5 7h4',
  video: 'M1.5 3.5h13v9h-13zM6.5 6v4L10 8z',
  analyst: 'M2 2.5h12V11H8l-3.5 2.8V11H2zM5 5.5h6M5 8h3.5',
  explain: 'M8 1.5v13M2.5 4.5H8M4.5 8H8M8 6.2h5.5M8 9.8h3',
  outliers: 'M2 14h12M4 10.5a.7.7 0 1 0 0 .1M7 9.5a.7.7 0 1 0 0 .1M9.5 11a.7.7 0 1 0 0 .1M12.5 3.5a1.5 1.5 0 1 0 0 .1',
  models: 'M8 1.8 14 5 8 8.2 2 5zM2 8l6 3.2L14 8M2 11l6 3.2 6-3.2',
  monitoring: 'M1.5 8.5h3L6.5 3l3 10 2-4.5h3',
  datasets: 'M2.5 4c0-2.7 11-2.7 11 0s-11 2.7-11 0v8c0 2.7 11 2.7 11 0V4M2.5 8c0 2.7 11 2.7 11 0',
  settings: 'M2 4.5h7M12.5 4.5H14M2 11.5h1.5M7 11.5h7M10.8 2.8v3.4M5.2 9.8v3.4',
  menu: 'M2 4h12M2 8h12M2 12h12',
  collapse: 'M10 3 5 8l5 5',
  close: 'm3 3 10 10M13 3 3 13',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, className = 'size-4' }: { name: IconName; className?: string }) {
  return (
    <svg viewBox="0 0 16 16" className={className} aria-hidden="true">
      <path
        d={PATHS[name]}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  )
}

/** The mark: a halfway line and centre circle, one half filled. */
export function Wordmark({ compact }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 24 24" className="size-6 shrink-0" aria-hidden="true">
        <path d="M12 1v22" stroke="var(--color-flag)" strokeWidth="2.2" />
        <path d="M12 5a7 7 0 0 1 0 14z" fill="var(--color-flag)" />
        <path d="M12 5a7 7 0 0 0 0 14" fill="none" stroke="var(--color-flag)" strokeWidth="2.2" />
      </svg>
      <span className={compact ? 'sr-only' : 'display text-lg leading-none text-ink'}>Sentinel AI</span>
    </span>
  )
}
