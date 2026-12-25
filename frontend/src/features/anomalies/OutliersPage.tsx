import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { q } from '@/api/queries'
import { MODEL_PAGES } from '@/app/nav'
import { FilterBar, Segmented, Select } from '@/components/ui/Controls'
import { Pagination } from '@/components/ui/DataTable'
import { Tag } from '@/components/ui/Marks'
import { Notice, Page } from '@/components/ui/Page'
import { Monogram } from '@/components/ui/Stat'
import { Empty, QueryView, SkeletonRows } from '@/components/ui/States'
import { fmtDate, fmtNum } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { Anomaly, AnomalyMethod, EntityKind } from '@/types/api'

const SIZE = 20
const DIRECTION: Record<string, string> = {
  exceptional: 'Exceptional',
  poor: 'Below par',
  unusual_profile: 'Unusual mix',
  data_quality: 'Check the data',
}

export default function OutliersPage() {
  const url = useUrlState()
  const kind: EntityKind = url.text('kind') === 'match' ? 'match' : 'player_match'
  const method: AnomalyMethod = kind === 'player_match' && url.text('method') === 'autoencoder' ? 'autoencoder' : 'isolation_forest'
  const direction = url.text('direction')
  const page = url.number('page') ?? 1
  const outliers = useQuery(
    q.anomalies({
      entity_kind: kind,
      method,
      direction: direction || undefined,
      page,
      page_size: SIZE,
    }),
  )
  return (
    <Page
      title="Outliers"
      tabs={MODEL_PAGES}
      intro="Performances and matches of 2015/16 that differ most from what is typical, found by two unsupervised models. The most unusual come first."
      actions={
        <Segmented
          label="What to show"
          value={kind}
          onChange={(value) => url.set({ kind: value, method: undefined, direction: undefined, page: undefined })}
          options={[
            { value: 'player_match', label: 'Performances' },
            { value: 'match', label: 'Matches' },
          ]}
        />
      }
    >
      <FilterBar onReset={direction ? () => url.set({ direction: undefined, page: undefined }) : undefined}>
        <Select
          label="Kind of outlier"
          className="w-48"
          value={direction}
          onChange={(value) => url.set({ direction: value, page: undefined })}
          options={[
            { value: '', label: 'All kinds' },
            { value: 'exceptional', label: 'Exceptional' },
            ...(kind === 'player_match' ? [{ value: 'poor', label: 'Below par' }] : []),
            { value: 'unusual_profile', label: 'Unusual mix' },
          ]}
        />
        {kind === 'player_match' && (
          <Select
            label="Found by"
            className="w-52"
            value={method}
            onChange={(value) => url.set({ method: value, page: undefined })}
            options={[
              { value: 'isolation_forest', label: 'Isolation forest' },
              { value: 'autoencoder', label: 'Autoencoder' },
            ]}
          />
        )}
      </FilterBar>
      <QueryView
        query={outliers}
        what="the outliers"
        skeleton={<SkeletonRows rows={12} />}
        isEmpty={(data) => data.total === 0}
        empty={<Empty title="Nothing matches these filters">Choose another kind of outlier or model.</Empty>}
      >
        {(data) => (
          <>
            <Notice>{data.disclaimer}</Notice>
            <ol className="mt-4 grid items-start gap-4 xl:grid-cols-2">
              {data.items.map((item, index) => (
                <Outlier key={item.id} item={item} rank={(page - 1) * SIZE + index + 1} />
              ))}
            </ol>
            <Pagination page={page} pageSize={SIZE} total={data.total} onPage={(next) => url.set({ page: next })} noun="outliers" />
          </>
        )}
      </QueryView>
    </Page>
  )
}

function Outlier({ item, rank }: { item: Anomaly; rank: number }) {
  const { player, match } = item
  const fixture = match && (
    <Link to={`/matches/${match.id}`} className={player ? 'text-ink-2 transition-colors hover:text-ink' : 'font-semibold transition-colors hover:text-accent'}>
      {match.home_team.name} {match.home_goals}–{match.away_goals} {match.away_team.name}
    </Link>
  )
  return (
    <li className="h-full panel p-4 sm:p-5">
      <div className="flex items-start gap-3.5">
        <span className="min-w-6 shrink-0 display text-lg text-ink-3 tnum">{rank}</span>
        {player && <Monogram name={player.name} className="size-10 text-sm max-sm:hidden" />}
        <div className="min-w-0 flex-1">
          {player && (
            <p>
              {player.id ? (
                <Link to={`/players/${player.id}`} className="font-semibold transition-colors hover:text-accent">
                  {player.name}
                </Link>
              ) : (
                <span className="font-semibold">{player.name}</span>
              )}
              {player.team && <span className="text-sm text-ink-2"> {player.team}</span>}
            </p>
          )}
          <p className={player ? 'text-sm' : undefined}>{fixture}</p>
          {match && <p className="mt-0.5 text-xs text-ink-3">{`${match.competition.name}, ${fmtDate(match.date)}`}</p>}
        </div>
        <Tag tone={item.direction === 'exceptional' ? 'good' : item.direction === 'poor' ? 'bad' : 'plain'}>{DIRECTION[item.direction] ?? item.direction}</Tag>
      </div>
      <dl className="mt-3.5 grid gap-x-8 gap-y-1.5 border-t border-line pt-3.5 text-sm sm:grid-cols-2">
        {item.drivers.slice(0, 4).map((driver) => (
          <div key={driver.feature} className="flex items-baseline justify-between gap-3">
            <dt className="min-w-0 text-ink-2 first-letter:uppercase">{driver.label}</dt>
            <dd className="shrink-0 tnum">
              <span className="font-semibold">{number(driver.value)}</span>
              {driver.typical !== null && <span className="text-ink-3"> typically {number(driver.typical)}</span>}
            </dd>
          </div>
        ))}
      </dl>
    </li>
  )
}

const number = (value: number | null) => fmtNum(value, value !== null && Number.isInteger(value) ? 0 : 2)
