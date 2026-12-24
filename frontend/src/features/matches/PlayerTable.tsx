import { useState } from 'react'
import { Link } from 'react-router'
import { Segmented } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { ScoreMeter } from '@/components/ui/Marks'
import { Section } from '@/components/ui/Page'
import { Value } from '@/components/ui/Value'
import { fmtInt, fmtNum } from '@/lib/format'
import type { MatchDetail, PlayerMatchRow } from '@/types/api'

type NumericKey = {
  [K in keyof PlayerMatchRow]: PlayerMatchRow[K] extends number ? K : never
}[keyof PlayerMatchRow]

export function PlayerTable({ match }: { match: MatchDetail }) {
  const [side, setSide] = useState<'both' | 'home' | 'away'>('both')
  const teamId = side === 'home' ? match.home_team.id : side === 'away' ? match.away_team.id : null
  const rows = match.players.filter((player) => teamId === null || player.team_id === teamId)

  const count = (key: NumericKey, header: string, title: string, digits = 0): Column<PlayerMatchRow> => ({
    key,
    header,
    title,
    align: 'right',
    sort: (row) => row[key],
    cell: (row) => (
      <span className={row[key] === 0 ? 'text-ink-3' : undefined}>{digits ? fmtNum(row[key], digits) : fmtInt(row[key])}</span>
    ),
  })
  const columns: Column<PlayerMatchRow>[] = [
    {
      key: 'name',
      header: 'Player',
      sort: (row) => row.name,
      cell: (row) => (
        <span className="inline-flex items-center gap-2">
          <span
            title={row.team_id === match.home_team.id ? match.home_team.name : match.away_team.name}
            className="h-3.5 w-[3px] rounded-full"
            style={{ background: row.team_id === match.home_team.id ? 'var(--color-home)' : 'var(--color-away)' }}
          />
          {row.player_season_id === null ? (
            <span>{row.name}</span>
          ) : (
            <Link to={`/players/${row.player_season_id}`} className="rowlink">
              {row.name}
            </Link>
          )}
          {!row.started && <span className="text-xs text-ink-3">sub</span>}
        </span>
      ),
    },
    {
      key: 'rating',
      header: 'Rating',
      title: 'Match rating from 0 to 10, a fixed weighted formula',
      align: 'right',
      sort: (row) => row.rating,
      cell: (row) => (
        <Value missing={row.rating === null} reason="The player did not play long enough to be rated.">
          <ScoreMeter value={row.rating ?? 0} max={10} digits={1} />
        </Value>
      ),
    },
    { key: 'position', header: 'Position', cell: (row) => <span className="text-ink-2">{row.position}</span> },
    count('minutes', 'Min', 'Minutes'),
    count('goals', 'G', 'Goals'),
    count('assists', 'A', 'Assists'),
    count('shots', 'Sh', 'Shots'),
    count('xg', 'xG', 'Expected goals', 2),
    count('xa', 'xA', 'Expected assists', 2),
    count('key_passes', 'KP', 'Key passes'),
    {
      key: 'passes',
      header: 'Passes',
      title: 'Completed and attempted passes',
      align: 'right',
      sort: (row) => row.passes_completed,
      cell: (row) => (
        <>
          {row.passes_completed}
          <span className="text-ink-3"> of {row.passes}</span>
        </>
      ),
    },
    count('progressive_passes', 'Prog', 'Progressive passes'),
    count('dribbles_completed', 'Drb', 'Successful dribbles'),
    count('tackles_won', 'Tkl', 'Tackles won'),
    count('interceptions', 'Int', 'Interceptions'),
    count('pressures', 'Prs', 'Pressures'),
    count('touches', 'Tch', 'Touches'),
  ]
  return (
    <Section
      title="Players"
      note="Ratings come from a fixed formula over the actions in this table, not from a judgement of the performance."
      actions={
        <Segmented
          label="Team"
          value={side}
          onChange={setSide}
          options={[
            { value: 'both', label: 'Both' },
            { value: 'home', label: match.home_team.name },
            { value: 'away', label: match.away_team.name },
          ]}
        />
      }
    >
      <DataTable
        caption="Player statistics for this match"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.player_id}
        initialSort={{ key: rows.some((row) => row.rating !== null) ? 'rating' : 'touches', order: 'desc' }}
      />
    </Section>
  )
}
