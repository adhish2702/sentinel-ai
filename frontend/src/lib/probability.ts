import type { Outcome, OutcomeProbabilities } from '@/types/api'

export const OUTCOMES: readonly Outcome[] = ['home', 'draw', 'away']

export interface Segment {
  outcome: Outcome
  /** Exact share of the bar, 0-1. */
  share: number
  /** Whole percent for display. The three always add up to 100. */
  percent: number
  /** Left edge of the segment, 0-1. */
  start: number
}

/** Normalises, then rounds by largest remainder so that the printed numbers add up to 100. */
export function probabilitySegments(probabilities: OutcomeProbabilities): Segment[] {
  const raw = OUTCOMES.map((outcome) => Math.max(0, probabilities[outcome] || 0))
  const total = raw.reduce((sum, value) => sum + value, 0)
  const shares = raw.map((value) => (total > 0 ? value / total : 1 / 3))
  const percents = shares.map((share) => Math.floor(share * 100))
  const order = shares
    .map((share, index) => ({ index, rest: share * 100 - Math.floor(share * 100) }))
    .sort((a, b) => b.rest - a.rest)
  let left = 100 - percents.reduce((sum, value) => sum + value, 0)
  for (const { index } of order) {
    if (left <= 0) break
    percents[index]! += 1
    left -= 1
  }
  let start = 0
  return OUTCOMES.map((outcome, index) => {
    const segment = { outcome, share: shares[index]!, percent: percents[index]!, start }
    start += shares[index]!
    return segment
  })
}

export const topOutcome = (probabilities: OutcomeProbabilities): Outcome =>
  OUTCOMES.reduce((best, outcome) => (probabilities[outcome] > probabilities[best] ? outcome : best), 'home')
