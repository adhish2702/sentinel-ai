import { Link } from 'react-router'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { FormStrip } from '@/components/ui/Marks'
import { fmtSigned } from '@/lib/format'
import type { StandingRow } from '@/types/api'

export function StandingsTable({ rows, season, league }: { rows: StandingRow[]; season: string; league: string }) {
  const columns: Column<StandingRow>[] = [
    {
      key: 'team',
      header: 'Team',
      cell: (row) => (
        <span className="flex items-center gap-3">
          <span className="tnum w-5 text-right text-ink-3">{row.position}</span>
          <Link to={`/teams/${row.team.id}?season=${encodeURIComponent(season)}`} className="rowlink">
            {row.team.name}
          </Link>
        </span>
      ),
      sort: (row) => row.team.name,
    },
    { key: 'played', header: 'P', title: 'Played', align: 'right', cell: (row) => row.played, className: 'text-ink-2' },
    { key: 'won', header: 'W', title: 'Won', align: 'right', cell: (row) => row.won, sort: (row) => row.won },
    { key: 'drawn', header: 'D', title: 'Drawn', align: 'right', cell: (row) => row.drawn, sort: (row) => row.drawn },
    { key: 'lost', header: 'L', title: 'Lost', align: 'right', cell: (row) => row.lost, sort: (row) => row.lost },
    { key: 'gf', header: 'GF', title: 'Goals for', align: 'right', cell: (row) => row.goals_for, sort: (row) => row.goals_for },
    {
      key: 'ga',
      header: 'GA',
      title: 'Goals against',
      align: 'right',
      cell: (row) => row.goals_against,
      sort: (row) => row.goals_against,
    },
    {
      key: 'gd',
      header: 'GD',
      title: 'Goal difference',
      align: 'right',
      cell: (row) => fmtSigned(row.goal_difference, 0),
      sort: (row) => row.goal_difference,
    },
    { key: 'form', header: 'Form', title: 'Last five, oldest first', align: 'center', cell: (row) => <FormStrip form={row.form} /> },
    {
      key: 'points',
      header: 'Pts',
      title: 'Points',
      align: 'right',
      cell: (row) => <span className="text-base font-bold">{row.points}</span>,
      sort: (row) => row.points,
    },
  ]
  return <DataTable caption={`${league} table, ${season}`} columns={columns} rows={rows} rowKey={(row) => row.team.id} />
}
