import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { q } from '@/api/queries'
import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { AXIS, CURSOR, GRID, TooltipBox } from '@/components/charts/theme'
import { Button } from '@/components/ui/Button'
import { Segmented, Select } from '@/components/ui/Controls'
import { Page, Section } from '@/components/ui/Page'
import { QueryView, SkeletonRows } from '@/components/ui/States'
import { algorithmName } from '@/features/models/labels'
import { fmtNum, fmtShare, fmtSigned } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { Dependence, GlobalExplanation, Importance } from '@/types/api'

const EFFECT: Record<string, { raises: string; lowers: string; axis: string }> = {
  match_outcome: { raises: 'Higher values favour a home win', lowers: 'Higher values count against a home win', axis: 'a home win' },
  xg: { raises: 'Higher values make a goal more likely', lowers: 'Higher values make a goal less likely', axis: 'a goal' },
}
const effect = (model: string) => EFFECT[model] ?? { raises: 'Higher values raise the output', lowers: 'Higher values lower the output', axis: 'the result' }

export default function ExplainPage() {
  const url = useUrlState()
  const models = useQuery(q.explainableModels())
  const name = url.text('model') || 'match_outcome'
  const explanation = useQuery(q.globalExplanation(name))
  return (
    <Page
      title="Explainability"
      intro="What the models learned: which inputs matter most and how each one moves the result."
      actions={
        models.data && (
          <Segmented
            label="Model"
            value={name}
            onChange={(model) => url.set({ model, input: undefined })}
            options={models.data.map((model) => ({ value: model.name, label: model.label }))}
          />
        )
      }
    >
      <QueryView query={explanation} what="the explanation" skeleton={<SkeletonRows rows={14} />}>
        {(data) => <Explanation key={data.model} data={data} />}
      </QueryView>
    </Page>
  )
}

function Explanation({ data }: { data: GlobalExplanation }) {
  const url = useUrlState()
  const picked = data.dependence.find((item) => item.feature === url.text('input')) ?? data.dependence[0]
  return (
    <div className="space-y-12">
      <div className="grid gap-x-10 gap-y-12 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <Importances data={data} />
        <div className="space-y-12">
          <Groups rows={data.importances} />
          {picked && (
            <Section title="How one input moves the result" note={`Each point is a real case the model had not seen. Above zero the input makes ${effect(data.model).axis} more likely.`}>
              <Select
                label="Input"
                className="mb-4 max-w-sm"
                value={picked.feature}
                onChange={(input) => url.set({ input })}
                options={data.dependence.map((item) => ({ value: item.feature, label: item.label }))}
              />
              <DependenceChart data={picked} />
            </Section>
          )}
        </div>
      </div>
      <Section title="How to read this">
        <ul className="max-w-[80ch] list-disc space-y-1.5 pl-5 text-sm text-ink-2">
          <li>{data.method}</li>
          {data.limitations.map((line) => (
            <li key={line}>{line}</li>
          ))}
          <li>
            {data.model === 'match_outcome' ? (
              <>
                For one fixture, open a{' '}
                <Link to="/predict" className="link">
                  match prediction
                </Link>
                : it shows the same method for that game, next to LIME.
              </>
            ) : (
              <>
                The xG of every shot is on the{' '}
                <Link to="/matches" className="link">
                  match pages
                </Link>{' '}
                of 2015/16.
              </>
            )}
          </li>
        </ul>
        <p className="mt-4 text-xs text-ink-3">
          {data.label}, {algorithmName(data.algorithm)}, version {data.version}
        </p>
      </Section>
    </div>
  )
}

const FIRST = 14

function Importances({ data }: { data: GlobalExplanation }) {
  const [all, setAll] = useState(false)
  const rows = all ? data.importances : data.importances.slice(0, FIRST)
  const peak = data.importances[0]?.importance ?? 1
  const words = effect(data.model)
  return (
    <Section title="What matters most" note="Mean size of each input's effect (SHAP). The arrow shows which way high values push.">
      <table className="w-full text-sm">
        <caption className="sr-only">Importance of the inputs</caption>
        <thead className="sr-only">
          <tr>
            <th scope="col">Input</th>
            <th scope="col">Bar</th>
            <th scope="col">Importance</th>
            <th scope="col">Direction</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.feature}>
              <th scope="row" className="w-[46%] py-1.5 pr-4 text-left font-normal">
                {row.label}
                {row.group && <span className="block text-xs text-ink-3">{row.group}</span>}
              </th>
              <td className="py-1.5">
                <span aria-hidden="true" className="block h-3 rounded-r-[2px] bg-ink-2" style={{ width: `${Math.max(0.5, (row.importance / peak) * 100)}%` }} />
              </td>
              <td className="tnum w-14 py-1.5 text-right">{fmtNum(row.importance, 3)}</td>
              <td className="w-8 py-1.5 text-right text-ink-2">
                <Direction row={row} raises={words.raises} lowers={words.lowers} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.importances.length > FIRST && (
        <Button size="sm" className="mt-4" onClick={() => setAll((value) => !value)}>
          {all ? 'Show fewer' : `Show all ${data.importances.length}`}
        </Button>
      )}
    </Section>
  )
}

function Direction({ row, raises, lowers }: { row: Importance; raises: string; lowers: string }) {
  if (row.direction !== 'increases' && row.direction !== 'decreases') return <span title="No single direction">–</span>
  const up = row.direction === 'increases'
  return (
    <span title={up ? raises : lowers}>
      <span className="sr-only">{up ? raises : lowers}</span>
      <svg viewBox="0 0 12 12" className="inline size-3" aria-hidden="true">
        <path d={up ? 'M6 1 11 7H8v4H4V7H1z' : 'M6 11 1 5h3V1h4v4h3z'} fill="currentColor" />
      </svg>
    </span>
  )
}

function Groups({ rows }: { rows: Importance[] }) {
  const total = rows.reduce((sum, row) => sum + row.importance, 0) || 1
  const groups = [...rows.reduce((map, row) => map.set(row.group ?? 'Other', (map.get(row.group ?? 'Other') ?? 0) + row.importance), new Map<string, number>())]
    .map(([name, value]) => ({ name, share: value / total }))
    .sort((a, b) => b.share - a.share)
  if (groups.length < 2) return null
  return (
    <Section title="By kind of input" note="Share of the total effect.">
      <ul className="space-y-2 text-sm">
        {groups.map((group) => (
          <li key={group.name} className="grid grid-cols-[8.5rem_minmax(0,1fr)_3rem] items-center gap-3">
            <span>{group.name}</span>
            <span aria-hidden="true" className="h-2 rounded-full bg-line">
              <span className="block h-full rounded-full bg-ink-2" style={{ width: `${group.share * 100}%` }} />
            </span>
            <span className="tnum text-right">{fmtShare(group.share)}</span>
          </li>
        ))}
      </ul>
    </Section>
  )
}

function DependenceChart({ data }: { data: Dependence }) {
  const digits = Math.max(...data.points.map((point) => Math.abs(point.value))) >= 100 ? 0 : 1
  return (
    <ChartWithTable
      label={`Effect of ${data.label} on the model output`}
      columns={[data.label, 'Effect']}
      rows={data.points.filter((_, index) => index % 5 === 0).map((point) => [fmtNum(point.value, 2), fmtSigned(point.shap, 3)])}
    >
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 12, bottom: 18, left: -10 }} accessibilityLayer>
            <CartesianGrid {...GRID} />
            <XAxis
              {...AXIS}
              dataKey="value"
              type="number"
              domain={['auto', 'auto']}
              tickFormatter={(value: number) => fmtNum(value, digits)}
              label={{ value: data.label, position: 'insideBottom', offset: -12, fill: 'var(--color-ink-2)', fontSize: 12 }}
            />
            <YAxis {...AXIS} axisLine={false} dataKey="shap" type="number" tickFormatter={(value: number) => fmtSigned(value, 2)} />
            <ReferenceLine y={0} stroke="var(--color-edge)" />
            <Tooltip
              cursor={CURSOR}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as { value: number; shap: number } | undefined
                return active && point ? (
                  <TooltipBox
                    title={data.label}
                    rows={[
                      { label: 'Value', value: fmtNum(point.value, 2) },
                      { label: 'Effect', value: fmtSigned(point.shap, 3), strong: true },
                    ]}
                  />
                ) : null
              }}
            />
            <Scatter data={data.points} isAnimationActive={false} shape={(point: { cx?: number; cy?: number }) => <circle cx={point.cx} cy={point.cy} r={4} fill="var(--color-ink-2)" fillOpacity={0.75} />} />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </ChartWithTable>
  )
}
