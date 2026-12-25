import { useQuery } from '@tanstack/react-query'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { q } from '@/api/queries'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, TooltipBox } from '@/components/charts/theme'
import { Segmented, Select } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { Tag } from '@/components/ui/Marks'
import { Points, Section } from '@/components/ui/Page'
import { Dial, Stat } from '@/components/ui/Stat'
import { QueryView, SkeletonRows } from '@/components/ui/States'
import { fmtInt, fmtNum, fmtShare, fmtStamp } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import { useSeriesMotion } from '@/lib/useMotion'
import type { CalibrationPoint, ModelComparison, ModelMetrics, Outcome } from '@/types/api'

const short = (label: string) => label.replace(/ \(.*\)$/, '')
const OUTCOMES: { value: Outcome; label: string }[] = [
  { value: 'home', label: 'Home win' },
  { value: 'draw', label: 'Draw' },
  { value: 'away', label: 'Away win' },
]

export function MatchModels() {
  const comparison = useQuery(q.modelComparison())
  return (
    <QueryView query={comparison} what="the comparison" skeleton={<SkeletonRows rows={12} />}>
      {(data) => <Comparison data={data} />}
    </QueryView>
  )
}

interface Row {
  key: string
  name: string
  active: boolean
  baseline: boolean
  log_loss: number
  brier: number | null
  accuracy: number | null
  f1: number | null
  auc: number | null
  ece: number | null
}

function Comparison({ data }: { data: ModelComparison }) {
  const url = useUrlState()
  const model = data.models.find((item) => item.algorithm === url.text('model')) ?? data.models.find((item) => item.is_active) ?? data.models[0]
  const rows: Row[] = [
    ...data.models.map((item) => ({
      key: item.algorithm,
      name: short(item.label),
      active: item.is_active,
      baseline: false,
      log_loss: item.log_loss,
      brier: item.brier,
      accuracy: item.accuracy,
      f1: item.f1_macro,
      auc: item.roc_auc_ovr,
      ece: item.ece,
    })),
    ...data.baselines.map((item) => ({
      key: item.name,
      name: item.name,
      active: false,
      baseline: true,
      log_loss: item.log_loss,
      brier: item.brier,
      accuracy: item.accuracy,
      f1: null,
      auc: null,
      ece: null,
    })),
  ]
  const columns: Column<Row>[] = [
    {
      key: 'name',
      header: 'Model',
      sort: (row) => row.name,
      cell: (row) => (
        <span className={row.baseline ? 'text-ink-2' : 'font-semibold'}>
          {row.name} {row.active && <Tag tone="good">In use</Tag>} {row.baseline && <span className="text-xs text-ink-3">baseline</span>}
        </span>
      ),
    },
    { key: 'log_loss', header: 'Log loss', title: 'Lower is better', align: 'right', sort: (row) => row.log_loss, cell: (row) => fmtNum(row.log_loss, 4) },
    { key: 'brier', header: 'Brier', title: 'Brier score, lower is better', align: 'right', sort: (row) => row.brier, cell: (row) => fmtNum(row.brier, 4) },
    { key: 'accuracy', header: 'Right result', title: 'Share of matches where the likeliest result happened', align: 'right', sort: (row) => row.accuracy, cell: (row) => fmtShare(row.accuracy, 1) },
    { key: 'auc', header: 'ROC AUC', align: 'right', sort: (row) => row.auc, cell: (row) => fmtNum(row.auc, 3) },
    { key: 'f1', header: 'F1', title: 'Macro F1', align: 'right', sort: (row) => row.f1, cell: (row) => fmtNum(row.f1, 3) },
    { key: 'ece', header: 'Calibration error', title: 'Expected calibration error, lower is better', align: 'right', sort: (row) => row.ece, cell: (row) => fmtShare(row.ece, 1) },
  ]
  const best = data.models.find((item) => item.is_active)
  // The class prior always names the most common result.
  const simple = data.baselines.find((item) => item.name === 'Class prior')
  return (
    <div className="space-y-4">
      {best && (
        <section aria-label="Model in use" className="panel p-4 sm:p-6">
          <div className="grid items-center gap-x-10 gap-y-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <div className="flex items-center gap-5">
              <Dial value={best.accuracy} label={`Right result in ${fmtShare(best.accuracy, 1)} of the test matches`} text={fmtShare(best.accuracy)} />
              <div className="min-w-0">
                <h2>{short(best.label)}</h2>
                <p className="mt-1 text-sm text-ink-2">
                  In use for every prediction. Named the right result in {fmtShare(best.accuracy, 1)} of the test matches
                  {simple && `, against ${fmtShare(simple.accuracy, 1)} for always naming the most common one`}.
                </p>
              </div>
            </div>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4 lg:border-l lg:border-line lg:pl-10">
              <Stat label="Log loss" value={fmtNum(best.log_loss, 3)} note="Lower is better" />
              <Stat label="Brier score" value={fmtNum(best.brier, 3)} note="Lower is better" />
              <Stat label="Calibration error" value={fmtShare(best.ece, 1)} note="Lower is better" />
              <Stat label="Test matches" value={fmtInt(data.test_rows)} note={short(data.test_period)} />
            </dl>
          </div>
        </section>
      )}
      <Section title="Which model is best?" note={`${fmtInt(data.test_rows)} test matches, ${data.test_period}. Trained on ${fmtInt(data.train_rows)} earlier matches.`}>
        <DataTable caption="Models compared on the test seasons" columns={columns} rows={rows} rowKey={(row) => row.key} initialSort={{ key: 'log_loss', order: 'asc' }} />
        <Points className="mt-5" lines={data.notes} />
      </Section>

      {model && (
        <div>
          <Select
            label="Look closer at"
            className="mt-8 mb-4 max-w-xs"
            value={model.algorithm}
            onChange={(value) => url.set({ model: value })}
            options={data.models.map((item) => ({ value: item.algorithm, label: short(item.label) }))}
          />
          <div className="grid gap-4 xl:grid-cols-2">
            <Calibration model={model} />
            <Confusion model={model} />
          </div>
        </div>
      )}
      <p className="text-xs text-ink-3">
        Version {data.version}, trained {fmtStamp(data.trained_at)}. Training {data.train_period}, validation {data.validation_period}.
      </p>
    </div>
  )
}

const LINE: Record<string, string> = { home: 'var(--color-home)', draw: 'var(--color-draw)', away: 'var(--color-away)' }

function Calibration({ model }: { model: ModelMetrics }) {
  const url = useUrlState()
  const motion = useSeriesMotion()
  const outcome = OUTCOMES.find((item) => item.value === url.text('outcome')) ?? OUTCOMES[0]!
  const points = model.calibration.find((item) => item.class === outcome.value)?.points ?? []
  const top = Math.min(1, Math.ceil(Math.max(0.4, ...points.flatMap((point) => [point.predicted, point.observed])) * 10) / 10)
  const ticks = Array.from({ length: Math.round(top * 5) + 1 }, (_, index) => index / 5)
  return (
    <Section
      title="Do the percentages hold?"
      note="Matches grouped by predicted chance. On the dashed line, results happen exactly as often as predicted."
      actions={<Segmented label="Result" value={outcome.value} onChange={(value) => url.set({ outcome: value })} options={OUTCOMES} />}
    >
      <ChartWithTable
        label={`Predicted against actual share of ${outcome.label.toLowerCase()}s for ${short(model.label)}`}
        columns={['Predicted', 'Happened', 'Matches']}
        rows={points.map((point) => [fmtShare(point.predicted, 1), fmtShare(point.observed, 1), point.count])}
      >
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 8, right: 12, bottom: 18, left: -8 }} accessibilityLayer>
              <CartesianGrid {...GRID} />
              <XAxis
                {...AXIS}
                dataKey="predicted"
                type="number"
                domain={[0, top]}
                ticks={ticks}
                tickFormatter={(value: number) => fmtShare(value)}
                label={{ value: 'Predicted chance', position: 'insideBottom', offset: -12, fill: 'var(--color-ink-2)', fontSize: 12 }}
              />
              <YAxis {...AXIS} axisLine={false} type="number" domain={[0, top]} ticks={ticks} tickFormatter={(value: number) => fmtShare(value)} />
              <ReferenceLine segment={[{ x: 0, y: 0 }, { x: top, y: top }]} stroke="var(--color-ink-3)" strokeDasharray="5 4" />
              <Tooltip
                cursor={CURSOR}
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as CalibrationPoint | undefined
                  return active && point ? (
                    <TooltipBox
                      title={`${fmtInt(point.count)} matches`}
                      rows={[
                        { label: 'Predicted', value: fmtShare(point.predicted, 1) },
                        { label: 'Happened', value: fmtShare(point.observed, 1), strong: true },
                      ]}
                    />
                  ) : null
                }}
              />
              <Line dataKey="observed" stroke={LINE[outcome.value]} strokeWidth={2} dot={{ r: 4, fill: LINE[outcome.value], stroke: 'var(--color-sheet)', strokeWidth: 2 }} {...motion} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </ChartWithTable>
    </Section>
  )
}

/** Rows are what happened, columns what the model thought most likely. */
function Confusion({ model }: { model: ModelMetrics }) {
  const rows = model.confusion_matrix
  return (
    <Section title="Which results does it get right?" note="Each row is what happened. The columns show which result the model thought most likely.">
      <table className="w-full table-fixed border-separate border-spacing-1 text-sm">
        <caption className="sr-only">Confusion matrix of {short(model.label)}</caption>
        <thead>
          <tr className="text-ink-2">
            <th scope="col" className="pb-1 text-left font-medium">
              Happened
            </th>
            {OUTCOMES.map((outcome) => (
              <th key={outcome.value} scope="col" className="pb-1 text-center font-medium">
                {outcome.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const total = row.reduce((sum, value) => sum + value, 0) || 1
            return (
              <tr key={OUTCOMES[index]!.value}>
                <th scope="row" className="pr-3 text-left font-normal">
                  {OUTCOMES[index]!.label}
                  <span className="block text-xs text-ink-3">{fmtInt(total)} matches</span>
                </th>
                {row.map((value, column) => {
                  const share = value / total
                  return (
                    <td key={column} className="relative h-16 overflow-hidden rounded-sm bg-deck text-center">
                      <span aria-hidden="true" className="absolute inset-0 bg-cyan" style={{ opacity: share * 0.5 }} />
                      <span className="relative">
                        <span className={column === index ? 'block font-semibold' : 'block'}>{fmtShare(share)}</span>
                        <span className="tnum block text-xs text-ink-2">{fmtInt(value)}</span>
                      </span>
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className="mt-3 max-w-[70ch] text-sm text-ink-2">
        A draw is almost never the likeliest single result, so the model hardly ever names one. Its draw percentages are still meaningful, as the chart shows.
      </p>
    </Section>
  )
}
