import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { q } from '@/api/queries'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { Legend } from '@/components/charts/theme'
import { Segmented } from '@/components/ui/Controls'
import { Section } from '@/components/ui/Page'
import { Empty, QueryView, SkeletonRows } from '@/components/ui/States'
import { fmtNum, fmtSigned } from '@/lib/format'
import type { Competition, PlayerRow } from '@/types/api'

type View = 'assists' | 'xg'

/** Who scored and set up the goals, and who scored more than their chances were worth. */
export function Contributors({ league }: { league?: Competition }) {
  const [view, setView] = useState<View>('assists')
  const covered = league?.has_event_data !== false
  const players = useQuery({ ...q.topPlayers({ metric: 'goals', competition_id: league?.id, limit: 8 }), enabled: covered })
  return (
    <Section
      title="Goals and assists"
      note={`Top scorers of 2015/16${league ? ` in the ${league.name}` : ', four leagues'}.`}
      actions={
        <Segmented<View>
          label="Compare goals with"
          value={view}
          onChange={setView}
          options={[
            { value: 'assists', label: 'With assists' },
            { value: 'xg', label: 'Against xG' },
          ]}
        />
      }
    >
      {covered ? (
        <QueryView query={players} what="the top scorers" skeleton={<SkeletonRows rows={8} />} isEmpty={(rows) => rows.length === 0} empty={<Empty title="No players here" icon="players" />}>
          {(rows) => <Bars key={view} rows={rows} view={view} />}
        </QueryView>
      ) : (
        <Empty title={`No player data for the ${league?.name}`} icon="players">
          The open event data covers the Premier League, La Liga, Serie A and Ligue 1.
        </Empty>
      )}
    </Section>
  )
}

function Bars({ rows, view }: { rows: PlayerRow[]; view: View }) {
  const top = Math.max(...rows.map((row) => (view === 'assists' ? row.goals + row.assists : Math.max(row.goals, row.xg))))
  const width = (value: number) => `${(value / top) * 100}%`
  return (
    <ChartWithTable
      label={view === 'assists' ? 'Goals and assists of the top scorers' : 'Goals of the top scorers against their expected goals'}
      columns={view === 'assists' ? ['Player', 'Goals', 'Assists', 'Together'] : ['Player', 'Goals', 'xG', 'Difference']}
      rows={rows.map((row) =>
        view === 'assists'
          ? [row.name, row.goals, row.assists, row.goals + row.assists]
          : [row.name, row.goals, fmtNum(row.xg, 1), fmtSigned(row.goals - row.xg, 1)],
      )}
      controls={
        <Legend
          items={[
            { label: 'Goals', color: 'var(--color-accent)' },
            view === 'assists' ? { label: 'Assists', color: 'var(--color-cyan)' } : { label: 'Expected goals (xG)', color: 'var(--color-ink)' },
          ]}
        />
      }
    >
      <ul className="space-y-0.5">
        {rows.map((row) => (
          <li key={row.id}>
            <Link
              to={`/players/${row.id}`}
              title={`${row.name}, ${row.team.name}: ${row.goals} goals, ${row.assists} assists, ${fmtNum(row.xg, 1)} xG`}
              className="-mx-2 grid min-h-9 grid-cols-[minmax(7rem,9.5rem)_1fr_3.4rem] items-center gap-3 rounded-md px-2 text-sm transition-colors hover:bg-raise"
            >
              <span className="truncate font-medium">{row.name}</span>
              <span className="relative flex h-3 origin-left animate-grow gap-[2px]">
                <span className="rounded-r-[4px] bg-accent" style={{ width: width(row.goals) }} />
                {view === 'assists' && row.assists > 0 && <span className="rounded-r-[4px] bg-cyan" style={{ width: width(row.assists) }} />}
                {view === 'xg' && (
                  <span
                    className="absolute -inset-y-1 w-[3px] -translate-x-1/2 rounded-full bg-ink ring-2 ring-sheet"
                    style={{ left: width(row.xg) }}
                  />
                )}
              </span>
              <span className="tnum text-right text-ink-2">
                {view === 'assists' ? (
                  <>
                    <span className="font-semibold text-ink">{row.goals}</span> + {row.assists}
                  </>
                ) : (
                  <span className={row.goals >= row.xg ? 'font-semibold text-ink' : undefined}>{fmtSigned(row.goals - row.xg, 1)}</span>
                )}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </ChartWithTable>
  )
}
