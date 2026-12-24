import { Link } from 'react-router'
import { cx } from '@/lib/cx'
import { fmtDateShort, fmtNum } from '@/lib/format'
import type { MatchRow } from '@/types/api'

/** One result on one line: home name, score, away name. The winner is in full ink. */
export function MatchLine({ match, showYear }: { match: MatchRow; showYear?: boolean }) {
  const year = match.date.slice(2, 4)
  return (
    <Link
      to={`/matches/${match.id}`}
      className="grid min-h-(--row) grid-cols-[3.6rem_1fr_3rem_1fr] items-center gap-2 border-b border-line text-sm hover:bg-sheet"
    >
      <span className="tnum text-xs text-ink-3">
        {fmtDateShort(match.date)}
        {showYear && ` ${year}`}
      </span>
      <span className={cx('truncate text-right', match.result === 'H' ? 'font-semibold' : 'text-ink-2')}>
        {match.home_team.name}
      </span>
      <span className="tnum rounded-sm bg-raise text-center leading-6 font-semibold">
        {match.home_goals}
        <span className="sr-only"> to </span>
        <span aria-hidden="true" className="px-1 text-ink-3">
          –
        </span>
        {match.away_goals}
      </span>
      <span className={cx('truncate', match.result === 'A' ? 'font-semibold' : 'text-ink-2')}>
        {match.away_team.name}
        {match.has_events && match.home_xg !== null && match.away_xg !== null && (
          <span className="tnum ml-2 hidden text-xs font-normal text-ink-3 sm:inline">
            xG {fmtNum(match.home_xg, 1)} to {fmtNum(match.away_xg, 1)}
          </span>
        )}
      </span>
    </Link>
  )
}
