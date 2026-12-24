import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { isFinished, q } from '@/api/queries'
import { ADMIN_ONLY, useSession } from '@/app/auth'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, TooltipBox } from '@/components/charts/theme'
import { Button } from '@/components/ui/Button'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { Tag } from '@/components/ui/Marks'
import { Page, Section } from '@/components/ui/Page'
import { Empty, QueryView, SkeletonRows } from '@/components/ui/States'
import { JobProgress } from '@/features/jobs/JobProgress'
import { fmtInt, fmtNum, fmtShare, fmtStamp, plural } from '@/lib/format'
import type { DriftFeature, Monitoring, PerformancePoint } from '@/types/api'

export default function MonitoringPage() {
  const { isAdmin } = useSession()
  const client = useQueryClient()
  const monitoring = useQuery(q.monitoring())
  const jobs = useQuery(q.jobs('drift'))
  const latest = jobs.data?.[0]
  const running = !!latest && !isFinished(latest.status)
  const check = useMutation({
    mutationFn: api.runDrift,
    onSuccess: () => client.invalidateQueries({ queryKey: q.jobs('drift').queryKey }),
  })
  // The report changes when a check ends, so fetch it again at that moment.
  const wasRunning = useRef(false)
  useEffect(() => {
    if (wasRunning.current && !running) void client.invalidateQueries({ queryKey: q.monitoring().queryKey })
    wasRunning.current = running
  }, [running, client])

  return (
    <Page
      title="Monitoring"
      intro="Is the match prediction model still as good as it was, and does new data still look like the data it learned from?"
      actions={
        <Button onClick={() => check.mutate()} busy={check.isPending || running} disabled={!isAdmin} title={isAdmin ? undefined : ADMIN_ONLY}>
          Check for drift now
        </Button>
      }
    >
      {check.isError && (
        <p role="alert" className="mb-5 border-l-2 border-loss pl-3 text-sm">
          {toApiError(check.error).message}
        </p>
      )}
      {latest && (running || latest.status === 'failed') && (
        <div className="mb-8">
          <JobProgress job={latest} />
        </div>
      )}
      <QueryView query={monitoring} what="the monitoring data" skeleton={<SkeletonRows rows={12} />}>
        {(data) => <Report data={data} />}
      </QueryView>
    </Page>
  )
}

function Report({ data }: { data: Monitoring }) {
  const { drift, performance } = data
  const compared = performance.filter((point) => point.baseline_log_loss !== null)
  const better = compared.filter((point) => point.log_loss < point.baseline_log_loss!).length
  const matches = performance.reduce((sum, point) => sum + point.matches, 0)
  const mean = (pick: (point: PerformancePoint) => number) => performance.reduce((sum, point) => sum + pick(point) * point.matches, 0) / (matches || 1)
  return (
    <div className="space-y-12">
      <dl className="grid grid-cols-2 gap-x-8 gap-y-6 border-y border-line py-5 lg:grid-cols-4">
        <Figure value={drift ? (drift.dataset_drift ? 'Shifted' : 'Stable') : '–'} label="Input data" note={drift && `${fmtShare(drift.drifted_share)} of the inputs have moved`} />
        <Figure value={fmtNum(mean((point) => point.log_loss), 3)} label="Log loss on matches it never trained on" note={`${fmtInt(matches)} matches`} />
        <Figure value={fmtInt(data.predictions_served)} label="Predictions made in the app" />
        <Figure value={data.median_latency_ms === null ? '–' : `${fmtInt(data.median_latency_ms)} ms`} label="Typical response time" />
      </dl>

      <Section
        title="Quality month by month"
        note={
          compared.length > 0 &&
          `Log loss on matches the model never saw in training; lower is better. It beat the simple Elo model in ${better} of ${plural(compared.length, 'month')}.`
        }
      >
        {performance.length === 0 ? <Empty title="No results to compare yet" /> : <PerformanceChart points={performance} />}
        {compared.length > 0 && better <= compared.length * 0.6 && (
          <p className="mt-3 max-w-[78ch] text-sm text-ink-2">
            The two lines stay close: the model is about as good as team strength alone. Months with few matches swing the most.
          </p>
        )}
      </Section>

      <Section
        title="Has the data moved?"
        note={drift ? `${drift.current_period} compared with ${drift.reference_period}. Checked ${fmtStamp(drift.generated_at)}.` : undefined}
      >
        {drift ? <DriftTable features={drift.features} /> : <Empty title="No check has run yet">An administrator can start one with the button above.</Empty>}
      </Section>
    </div>
  )
}

function Figure({ value, label, note }: { value: string; label: string; note?: string | null }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-ink-2">
        {label}
        {note && <span className="block text-ink-3">{note}</span>}
      </dt>
      <dd className="order-first text-2xl font-semibold tracking-tight">{value}</dd>
    </div>
  )
}

const month = new Intl.DateTimeFormat('en-GB', { month: 'short', year: '2-digit', timeZone: 'UTC' })
const fmtMonth = (period: string) => month.format(new Date(`${period}-01T00:00:00Z`))

function PerformanceChart({ points }: { points: PerformancePoint[] }) {
  return (
    <ChartWithTable
      label="Log loss of the active model and of the Elo model by month"
      columns={['Month', 'Matches', 'Model', 'Elo only', 'Right result']}
      rows={points.map((point) => [fmtMonth(point.period), point.matches, fmtNum(point.log_loss, 3), fmtNum(point.baseline_log_loss, 3), fmtShare(point.accuracy)])}
      controls={
        <div className="flex gap-5 text-xs text-ink-2">
          <span className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="h-[3px] w-4 rounded-full bg-ink" /> Active model
          </span>
          <span className="inline-flex items-center gap-2">
            <svg viewBox="0 0 16 3" className="h-[3px] w-4" aria-hidden="true">
              <path d="M0 1.5h16" stroke="var(--color-ink-3)" strokeWidth="2" strokeDasharray="4 3" />
            </svg>
            Elo rating gap only
          </span>
        </div>
      }
    >
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: -8 }} accessibilityLayer>
            <CartesianGrid {...GRID} />
            <XAxis {...AXIS} dataKey="period" tickFormatter={fmtMonth} minTickGap={24} />
            <YAxis {...AXIS} axisLine={false} domain={['auto', 'auto']} tickFormatter={(value: number) => value.toFixed(2)} />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as PerformancePoint | undefined
                return active && point ? (
                  <TooltipBox
                    title={`${fmtMonth(point.period)}, ${plural(point.matches, 'match', 'matches')}`}
                    rows={[
                      { label: 'Active model', value: fmtNum(point.log_loss, 3), color: 'var(--color-ink)', strong: true },
                      { label: 'Elo only', value: fmtNum(point.baseline_log_loss, 3), color: 'var(--color-ink-3)' },
                      { label: 'Right result', value: fmtShare(point.accuracy) },
                    ]}
                  />
                ) : null
              }}
            />
            <Line dataKey="baseline_log_loss" stroke="var(--color-ink-3)" strokeWidth={2} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
            <Line dataKey="log_loss" stroke="var(--color-ink)" strokeWidth={2} dot={false} activeDot={{ r: 4.5, stroke: 'var(--color-night)', strokeWidth: 2 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}

function DriftTable({ features }: { features: DriftFeature[] }) {
  const columns: Column<DriftFeature>[] = [
    { key: 'label', header: 'Input', sort: (row) => row.label, cell: (row) => row.label },
    { key: 'state', header: 'State', sort: (row) => Number(row.drifted), cell: (row) => (row.drifted ? <Tag tone="bad">Moved</Tag> : <span className="text-ink-3">Stable</span>) },
    { key: 'before', header: 'Mean before', align: 'right', cell: (row) => fmtNum(row.reference_mean) },
    { key: 'now', header: 'Mean now', align: 'right', cell: (row) => fmtNum(row.current_mean) },
    {
      key: 'score',
      header: 'Shift',
      title: 'Distance between the two distributions, as a share of the limit',
      align: 'right',
      sort: (row) => row.score / row.threshold,
      cell: (row) => (
        <span className="inline-flex items-center gap-3">
          <span aria-hidden="true" className="relative h-2 w-24 rounded-full bg-line">
            <span className={`block h-full rounded-full ${row.drifted ? 'bg-loss' : 'bg-ink-2'}`} style={{ width: `${Math.min(100, (row.score / row.threshold / 2) * 100)}%` }} />
            <span className="absolute inset-y-[-2px] left-1/2 w-px bg-ink-3" />
          </span>
          {fmtNum(row.score, 3)}
        </span>
      ),
    },
  ]
  return (
    <>
      <DataTable
        caption="Drift by input"
        columns={columns}
        rows={features}
        rowKey={(row) => row.feature}
        initialSort={{ key: 'score', order: 'desc' }}
        maxHeight="32rem"
      />
      <p className="mt-3 max-w-[80ch] text-xs text-ink-3">
        {features[0]?.method}. The line in the middle of each bar is the limit of {fmtNum(features[0]?.threshold)}. A moved input is a reason to retrain and compare, not proof that predictions got worse.
      </p>
    </>
  )
}
