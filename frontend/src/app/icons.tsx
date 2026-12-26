/** Sixteen-pixel line icons drawn for this product: tactics boards, flags and pitch markings. */
const PATHS = {
  overview: 'M2 2.5h5v6H2zM9 2.5h5V6H9zM9 8h5v5.5H9zM2 10.5h5v3H2z',
  matches: 'M1.5 3h13v10h-13zM8 3v10M8 6.2a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6M1.5 6h2v4h-2M14.5 6h-2v4h2',
  predict: 'M2 11.8a6.2 6.2 0 1 1 12 0M8 11.8l2.8-4.6M4.4 8.6l-.9-.5M8 5.6V4.4',
  players: 'M5.5 2 2 4l1.2 3 1.3-.6V14h7V6.4l1.3.6L14 4l-3.5-2a2.5 2.5 0 0 1-5 0z',
  compare: 'M8 2v12M6.5 4.5h-4M6.5 8H4M6.5 11.5h-5M9.5 4.5H12M9.5 8h5M9.5 11.5h3',
  scouting: 'M8 3.2a4.8 4.8 0 1 1 0 9.6 4.8 4.8 0 0 1 0-9.6M8 1.2v3.6M8 11.2v3.6M1.2 8h3.6M11.2 8h3.6',
  video: 'M1.5 3.5h13v9h-13zM6.5 6v4L10 8z',
  analyst: 'M2 2.5h12V11H8l-3.5 2.8V11H2zM5 5.5h6M5 8h3.5',
  explain: 'M8 1.5v13M2.5 4.5H8M4.5 8H8M8 6.2h5.5M8 9.8h3',
  outliers: 'M2 14h12M4 10.5a.7.7 0 1 0 0 .1M7 9.5a.7.7 0 1 0 0 .1M9.5 11a.7.7 0 1 0 0 .1M12.5 3.5a1.5 1.5 0 1 0 0 .1',
  models: 'M8 1.8 14 5 8 8.2 2 5zM2 8l6 3.2L14 8M2 11l6 3.2 6-3.2',
  monitoring: 'M1.5 8.5h3L6.5 3l3 10 2-4.5h3',
  datasets: 'M2.5 4c0-2.7 11-2.7 11 0s-11 2.7-11 0v8c0 2.7 11 2.7 11 0V4M2.5 8c0 2.7 11 2.7 11 0',
  settings: 'M2 4.5h7M12.5 4.5H14M2 11.5h1.5M7 11.5h7M10.8 2.8v3.4M5.2 9.8v3.4',
  search: 'M7 2.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9M10.3 10.3 14 14',
  bell: 'M4 11V7a4 4 0 0 1 8 0v4l1.4 1.5H2.6zM6.6 14.4h2.8',
  plus: 'M8 3v10M3 8h10',
  sidebar: 'M2 3h12v10H2zM6 3v10',
  menu: 'M2 4h12M2 8h12M2 12h12',
  close: 'm3.5 3.5 9 9M12.5 3.5l-9 9',
  right: 'm6 3.5 4.5 4.5L6 12.5',
  left: 'M10 3.5 5.5 8l4.5 4.5',
  down: 'M3.5 6 8 10.5 12.5 6',
  check: 'm3 8.5 3.4 3.4L13 4.6',
  alert: 'M8 2.2 14.4 13.4H1.6zM8 6.6v3M8 11.4v.1',
  clock: 'M8 2a6 6 0 1 1 0 12A6 6 0 0 1 8 2M8 5v3.2l2 1.3',
  signout: 'M9.5 2.5h-6v11h6M7 8h7.4M12 5.6 14.4 8 12 10.4',
  upload: 'M8 10.5V2.9M5 5.8l3-3 3 3M2.5 10v3.5h11V10',
  swap: 'M3 5.2h9.6M10.2 2.8l2.4 2.4-2.4 2.4M13 10.8H3.4M5.8 8.4l-2.4 2.4 2.4 2.4',
  insight: 'M8 1.8a4.3 4.3 0 0 0-2.4 7.8V11h4.8V9.6A4.3 4.3 0 0 0 8 1.8M6.2 13.6h3.6',
  target: 'M8 2a6 6 0 1 1 0 12A6 6 0 0 1 8 2M8 5.4a2.6 2.6 0 1 1 0 5.2 2.6 2.6 0 0 1 0-5.2',
  trend: 'M2 11.5 6 7l3 2.6L14 4M10.6 4H14v3.4',
  send: 'M14 2 7.2 8.8M14 2 9.7 14 7.2 8.8 2 6.3z',
  trash: 'M2.5 4.5h11M6 4.5v-2h4v2M4 4.5l.6 9h6.8l.6-9',
  phone: 'M4.5 1.5h7v13h-7zM7 12.4h2',
  share: 'M8 9.5V1.8M5.4 4.2 8 1.6l2.6 2.6M5.5 6.5H3.2v8h9.6v-8h-2.3',
  user: 'M8 2.2a2.8 2.8 0 1 1 0 5.6 2.8 2.8 0 0 1 0-5.6M2.8 14c.4-3 2.4-4.4 5.2-4.4s4.8 1.4 5.2 4.4',
  report: 'M3.5 1.8h6l3 3v9.4h-9zM9.5 1.8v3h3M6 8h4M6 10.8h4',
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
    <span className="inline-flex items-center gap-3">
      <svg viewBox="0 0 24 24" className="size-7 shrink-0" aria-hidden="true">
        <path d="M12 1v22" stroke="var(--color-accent)" strokeWidth="2.2" />
        <path d="M12 5a7 7 0 0 1 0 14z" fill="var(--color-accent)" />
        <path d="M12 5a7 7 0 0 0 0 14" fill="none" stroke="var(--color-accent)" strokeWidth="2.2" />
      </svg>
      <span className={compact ? 'sr-only' : 'display text-lg leading-none whitespace-nowrap text-ink'}>Sentinel AI</span>
    </span>
  )
}
