import type { IconName } from './icons'

export interface NavEntry {
  to: string
  label: string
  icon: IconName
  /** What the page is for, shown in the search. */
  hint: string
  /** Other addresses that belong to this entry. */
  also?: string[]
  /** Further words people search for. */
  words?: string
}

/** The product's areas in the order of a working day: results, players, footage and questions, the machinery. */
export const NAV: NavEntry[][] = [
  [{ to: '/dashboard', label: 'Overview', icon: 'overview', hint: 'Results, trends and insights', words: 'dashboard home' }],
  [
    { to: '/matches', label: 'Match Intelligence', icon: 'matches', hint: 'Scorelines, xG, shot maps and pass networks', also: ['/teams'], words: 'match analysis results teams' },
    { to: '/predict', label: 'Match Predictions', icon: 'predict', hint: 'Win, draw and loss probabilities with reasons', words: 'forecast shap' },
  ],
  [
    { to: '/players', label: 'Player Intelligence', icon: 'players', hint: 'Every player with percentiles and a profile', words: 'ranking' },
    { to: '/compare', label: 'Player Comparison', icon: 'compare', hint: 'Players side by side', words: 'versus radar' },
    { to: '/scouting', label: 'Scouting Centre', icon: 'scouting', hint: 'Rank players by what matters to you', words: 'hidden value weights' },
  ],
  [
    { to: '/video', label: 'Video Analysis', icon: 'video', hint: 'Find and follow players in footage', words: 'tracking upload heatmap' },
    { to: '/analyst', label: 'AI Football Analyst', icon: 'analyst', hint: 'Ask questions about the data', words: 'chat assistant' },
  ],
  [
    {
      to: '/models',
      label: 'Model Intelligence',
      icon: 'models',
      hint: 'How good the models are, and training',
      also: ['/explainability', '/outliers', '/monitoring'],
      words: 'accuracy calibration training experiments',
    },
    { to: '/datasets', label: 'Dataset Management', icon: 'datasets', hint: 'Sources, licences and uploads', words: 'csv import data' },
    { to: '/settings', label: 'Settings', icon: 'settings', hint: 'Profile, display and system status', words: 'password users account' },
  ],
]

/** The pages behind Model Intelligence. They share one strip of tabs. */
export const MODEL_PAGES = [
  { to: '/models', label: 'Performance and training' },
  { to: '/explainability', label: 'Explainability' },
  { to: '/monitoring', label: 'Monitoring' },
  { to: '/outliers', label: 'Outliers' },
]

export const PAGES: NavEntry[] = [
  ...NAV.flat(),
  { to: '/explainability', label: 'Explainability', icon: 'explain', hint: 'What drives each model', words: 'shap importance' },
  { to: '/monitoring', label: 'Monitoring', icon: 'monitoring', hint: 'Drift and live performance', words: 'drift latency' },
  { to: '/outliers', label: 'Outliers', icon: 'outliers', hint: 'Unusual performances and matches', words: 'anomalies' },
]

export function isActive(entry: NavEntry, pathname: string) {
  return [entry.to, ...(entry.also ?? [])].some((path) => pathname === path || pathname.startsWith(`${path}/`))
}
