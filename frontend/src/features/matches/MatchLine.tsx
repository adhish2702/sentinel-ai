import { Link } from 'react-router'
import { cx } from '@/lib/cx'
import { fmtDateShort, fmtNum } from '@/lib/format'
import type { MatchRow } from '@/types/api'

/** The score, in one box wherever a result is listed. */
export function Score({ home, away }: { home: number; away: number }) {
  return (
    <span className="tnum inline-block min-w-12 rounded-md bg-raise px-1.5 text-center leading-6 font-semibold ring-1 ring-line ring-inset">
      {home}
      <span className="sr-only"> to </span>
      <span aria-hidden="true" className="px-1 text-ink-3">
        –
      </span>
      {away}
    </span>
  )
}

/** One result on one line: home name, score, away name. The winner is in full ink. */
export function MatchLine({ match, showYear }: { match: MatchRow; showYear?: boolean }) {
  const year = match.date.slice(2, 4)
  return (
    <Link
      to={`/matches/${match.id}`}
      className="@container -mx-2 grid min-h-(--row) grid-cols-[3.6rem_1fr_3.1rem_1fr] items-center gap-2 rounded-md px-2 text-sm transition-colors hover:bg-raise"
    >
      <span className="tnum text-xs text-ink-3">
        {fmtDateShort(match.date)}
        {showYear && ` ${year}`}
      </span>
      <span className={cx('truncate text-right', match.result === 'H' ? 'font-semibold' : 'text-ink-2')}>{match.home_team.name}</span>
      <Score home={match.home_goals} away={match.away_goals} />
      <span className={cx('truncate', match.result === 'A' ? 'font-semibold' : 'text-ink-2')}>
        {match.away_team.name}
        {match.has_events && match.home_xg !== null && match.away_xg !== null && (
          <span className="tnum ml-2 hidden text-xs font-normal text-ink-3 @xl:inline">
            xG {fmtNum(match.home_xg, 1)} to {fmtNum(match.away_xg, 1)}
          </span>
        )}
      </span>
    </Link>
  )
}
