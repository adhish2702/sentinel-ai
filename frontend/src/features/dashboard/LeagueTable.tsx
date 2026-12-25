import { DataTable, type Column } from '@/components/ui/DataTable'
import { NO_EVENTS, Value } from '@/components/ui/Value'
import { fmtNum, fmtPct } from '@/lib/format'
import type { LeagueComparisonRow } from '@/types/api'

type NumericKey =
  | 'goals_per_match'
  | 'home_win_pct'
  | 'draw_pct'
  | 'away_win_pct'
  | 'both_scored_pct'
  | 'over_2_5_pct'
  | 'shots_per_match'
  | 'shot_conversion_pct'
  | 'corners_per_match'
  | 'cards_per_match'
  | 'xg_per_match'

const RESULTS: [NumericKey, string, string][] = [
  ['goals_per_match', 'Goals', 'Goals per match'],
  ['home_win_pct', 'Home win', 'Share of matches won by the home side'],
  ['draw_pct', 'Draw', 'Share of matches drawn'],
  ['away_win_pct', 'Away win', 'Share of matches won by the away side'],
  ['both_scored_pct', 'Both scored', 'Share of matches in which both teams scored'],
  ['over_2_5_pct', '3+ goals', 'Share of matches with three goals or more'],
]
const EVENTS: [NumericKey, string, string][] = [
  ['xg_per_match', 'xG', 'Expected goals per match'],
  ['shots_per_match', 'Shots', 'Shots per match'],
  ['shot_conversion_pct', 'Conversion', 'Share of shots scored'],
  ['corners_per_match', 'Corners', 'Corners per match'],
  ['cards_per_match', 'Cards', 'Cards per match'],
]

/** Number plus its place between the lowest and highest league, which is what a comparison is about. */
function RangeCell({ value, low, high, text }: { value: number; low: number; high: number; text: string }) {
  const share = high > low ? (value - low) / (high - low) : 0.5
  return (
    <span className="inline-flex w-18 flex-col items-stretch gap-1">
      <span className="leading-4">{text}</span>
      <span aria-hidden="true" className="relative h-[3px] rounded-full bg-line">
        <span
          className="absolute top-1/2 size-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-cyan"
          style={{ left: `${share * 100}%` }}
        />
      </span>
    </span>
  )
}

export function LeagueTable({
  rows,
  selected,
  onSelect,
}: {
  rows: LeagueComparisonRow[]
  selected?: number
  onSelect: (id: number) => void
}) {
  const withEvents = rows.some((row) => row.xg_per_match !== null)
  const measures = withEvents ? [...RESULTS, ...EVENTS] : RESULTS
  const columns: Column<LeagueComparisonRow>[] = [
    {
      key: 'league',
      header: 'League',
      cell: (row) => (
        <button type="button" onClick={() => onSelect(row.competition.id)} className="rowlink">
          {row.competition.name}
        </button>
      ),
      sort: (row) => row.competition.name,
    },
    ...measures.map(([key, header, title]): Column<LeagueComparisonRow> => {
      const values = rows.map((row) => row[key]).filter((value): value is number => value !== null)
      const low = Math.min(...values)
      const high = Math.max(...values)
      return {
        key,
        header,
        title,
        align: 'right',
        sort: (row) => row[key],
        cell: (row) => {
          const value = row[key]
          return (
            <Value missing={value === null} reason={NO_EVENTS}>
              <RangeCell
                value={value ?? 0}
                low={low}
                high={high}
                text={key.endsWith('_pct') ? fmtPct(value) : fmtNum(value)}
              />
            </Value>
          )
        },
      }
    }),
  ]
  return (
    <DataTable
      caption="League comparison"
      columns={columns}
      rows={rows}
      rowKey={(row) => row.competition.id}
      isSelected={selected === undefined ? undefined : (row) => row.competition.id === selected}
    />
  )
}
