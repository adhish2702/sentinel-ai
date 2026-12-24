import type { PositionGroup } from '@/types/api'

/** Metric key to weight, 0 to 5. The API accepts at most twelve measures. */
export type Weights = Record<string, number>
export const MAX_WEIGHTS = 12

/** Starting points for common searches. The first of each position is the one the page opens on. */
export const PROFILES: { name: string; position: PositionGroup; weights: Weights }[] = [
  { name: 'Creative midfielder', position: 'MF', weights: { xa_p90: 5, key_passes_p90: 3, progressive_passes_p90: 4, passes_into_box_p90: 3, dribbles_completed_p90: 2, turnovers_p90: 2 } },
  { name: 'Ball winner', position: 'MF', weights: { tackles_won_p90: 5, interceptions_p90: 4, ball_recoveries_p90: 4, pressures_p90: 3, aerials_won_p90: 2, pass_accuracy_pct: 2 } },
  { name: 'Deep-lying passer', position: 'MF', weights: { progressive_passes_p90: 5, passes_final_third_p90: 4, pass_accuracy_pct: 4, long_ball_accuracy_pct: 2, interceptions_p90: 2, turnovers_p90: 3 } },
  { name: 'Finisher', position: 'FW', weights: { npxg_p90: 5, np_goals_p90: 4, touches_in_box_p90: 3, xg_per_shot_pct: 3, shot_accuracy_pct: 2 } },
  { name: 'Wide creator', position: 'FW', weights: { xa_p90: 5, dribbles_completed_p90: 4, progressive_carries_p90: 4, key_passes_p90: 3, fouls_won_p90: 1 } },
  { name: 'Pressing forward', position: 'FW', weights: { pressures_p90: 5, counterpressures_p90: 4, npxg_p90: 4, ball_recoveries_p90: 2, aerials_won_p90: 2 } },
  { name: 'Ball-playing defender', position: 'DF', weights: { progressive_passes_p90: 5, pass_accuracy_pct: 4, progressive_carries_p90: 3, interceptions_p90: 3, aerial_win_pct: 2, turnovers_p90: 2 } },
  { name: 'Stopper', position: 'DF', weights: { aerials_won_p90: 4, aerial_win_pct: 4, clearances_p90: 3, blocks_p90: 3, interceptions_p90: 4, tackle_success_pct: 3 } },
  { name: 'Attacking full-back', position: 'DF', weights: { xa_p90: 5, crosses_p90: 3, progressive_carries_p90: 4, dribbles_completed_p90: 3, tackles_won_p90: 3 } },
  { name: 'Shot stopper', position: 'GK', weights: { goals_prevented_p90: 5, save_pct: 4 } },
  { name: 'Goalkeeper who plays out', position: 'GK', weights: { pass_accuracy_pct: 4, long_ball_accuracy_pct: 4, goals_prevented_p90: 4 } },
]

/** "xa_p90:5,turnovers_p90:2", in a fixed order so that equal weights give equal addresses. */
export const encodeWeights = (weights: Weights) =>
  Object.entries(weights)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, weight]) => `${key}:${weight}`)
    .join(',')

/** Reads a shared address. Unknown measures and impossible weights are dropped instead of sent. */
export function decodeWeights(text: string | undefined, known: (key: string) => boolean): Weights | undefined {
  if (!text) return undefined
  const pairs = text
    .split(',')
    .map((part) => part.split(':'))
    .map(([key = '', weight]) => [key, Number(weight)] as const)
    .filter(([key, weight]) => known(key) && weight >= 0 && weight <= 5)
    .slice(0, MAX_WEIGHTS)
  return pairs.length ? Object.fromEntries(pairs) : undefined
}
