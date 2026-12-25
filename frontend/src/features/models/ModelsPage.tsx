import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { isFinished, q } from '@/api/queries'
import { useSession } from '@/app/auth'
import { MODEL_PAGES } from '@/app/nav'
import { Button } from '@/components/ui/Button'
import { Segmented, Select } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { ConfirmDialog, Dialog } from '@/components/ui/Dialog'
import { Tag } from '@/components/ui/Marks'
import { Page, Problem, Section } from '@/components/ui/Page'
import { QueryView, SkeletonRows } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { JobProgress, JobTag } from '@/features/jobs/JobProgress'
import { fmtDuration, fmtStamp, sentence } from '@/lib/format'
import { useUrlState } from '@/lib/urlState'
import type { ExperimentRun, ModelVersion, Pipeline } from '@/types/api'
import { MatchModels } from './MatchModels'
import { algorithmName, fmtFigure, headline, MODEL_LABEL, metricName } from './labels'

const VIEWS = [
  { value: 'match', label: 'Match models' },
  { value: 'versions', label: 'All models' },
  { value: 'training', label: 'Training' },
] as const
type View = (typeof VIEWS)[number]['value']

export default function ModelsPage() {
  const url = useUrlState()
  const view: View = VIEWS.find((item) => item.value === url.text('view'))?.value ?? 'match'
  return (
    <Page
      title="Model Intelligence"
      tabs={MODEL_PAGES}
      intro="How good each model is on matches it never saw, which version is in use and how it was trained."
      actions={<Segmented label="View" value={view} onChange={(next) => url.set({ view: next })} options={[...VIEWS]} />}
    >
      {view === 'match' ? <MatchModels /> : view === 'versions' ? <Versions /> : <Training />}
    </Page>
  )
}

/* ------------------------------------------------------------------ versions --- */

function Versions() {
  const { isAdmin } = useSession()
  const client = useQueryClient()
  const toast = useToast()
  const models = useQuery(q.models())
  const [switching, setSwitching] = useState<ModelVersion | null>(null)
  const [open, setOpen] = useState<ModelVersion | null>(null)
  const activate = useMutation({
    mutationFn: (model: ModelVersion) => api.activateModel(model.id),
    onSuccess: async (model) => {
      setSwitching(null)
      toast(`${MODEL_LABEL[model.name] ?? model.name} now uses version ${model.version}.`)
      // Predictions, scores and explanations all come from the model that is in use.
      await client.invalidateQueries()
    },
  })
  const columns: Column<ModelVersion>[] = [
    {
      key: 'name',
      header: 'Model',
      sort: (row) => row.name,
      cell: (row) => (
        <button type="button" className="py-1.5 font-semibold transition-colors hover:text-accent" onClick={() => setOpen(row)}>
          {MODEL_LABEL[row.name] ?? sentence(row.name)}
        </button>
      ),
    },
    { key: 'algorithm', header: 'Method', cell: (row) => algorithmName(row.algorithm) },
    { key: 'metrics', header: 'Main result', cell: (row) => <span className="tnum text-ink-2">{headline(row)}</span> },
    { key: 'trained', header: 'Trained', align: 'right', sort: (row) => row.trained_at, cell: (row) => fmtStamp(row.trained_at) },
    {
      key: 'active',
      header: 'State',
      align: 'right',
      sort: (row) => Number(row.is_active),
      cell: (row) =>
        row.is_active ? (
          <Tag tone="good">In use</Tag>
        ) : isAdmin ? (
          <Button size="sm" onClick={() => setSwitching(row)}>
            Use this version
          </Button>
        ) : (
          <span className="text-ink-3">Older version</span>
        ),
    },
  ]
  return (
    <>
      <Section title="Every trained model" note="Select a model for all of its results and settings.">
        <QueryView query={models} what="the models" skeleton={<SkeletonRows rows={9} />}>
          {(rows) => <DataTable caption="Model versions" columns={columns} rows={rows} rowKey={(row) => row.id} />}
        </QueryView>
      </Section>
      {switching && (
        <ConfirmDialog
          title="Use this version?"
          action="Use it"
          busy={activate.isPending}
          error={activate.isError ? toApiError(activate.error).message : undefined}
          onConfirm={() => activate.mutate(switching)}
          onClose={() => setSwitching(null)}
        >
          {MODEL_LABEL[switching.name] ?? switching.name} will switch to version {switching.version} for everyone. The current version stays available.
        </ConfirmDialog>
      )}
      {open && (
        <Dialog title={MODEL_LABEL[open.name] ?? sentence(open.name)} onClose={() => setOpen(null)} wide>
          <p className="text-sm text-ink-2">
            {algorithmName(open.algorithm)}, version {open.version}, data version {open.data_version}
          </p>
          <div className="mt-5 grid gap-8 sm:grid-cols-2">
            <Pairs title="Results" rows={open.metrics} />
            <Pairs title="Settings" rows={open.params} />
          </div>
        </Dialog>
      )}
    </>
  )
}

function Pairs({ title, rows }: { title: string; rows: Record<string, unknown> }) {
  const entries = Object.entries(rows).filter(([, value]) => value !== null && typeof value !== 'object')
  return (
    <div>
      <h3>{title}</h3>
      <dl className="mt-2 text-sm">
        {entries.map(([key, value]) => (
          <div key={key} className="flex justify-between gap-4 border-b border-line py-1.5">
            <dt className="text-ink-2">{metricName(key)}</dt>
            <dd className="tnum min-w-0 text-right break-words">{fmtFigure(value)}</dd>
          </div>
        ))}
        {entries.length === 0 && <p className="text-ink-3">None recorded.</p>}
      </dl>
    </div>
  )
}

/* ------------------------------------------------------------------ training --- */

const PIPELINES: { value: Pipeline; label: string; note: string }[] = [
  { value: 'match_outcome', label: 'Match prediction', note: 'Five classic models on all league results. The best one on the validation seasons is put to use.' },
  { value: 'xg', label: 'Expected goals', note: 'Shot model on the event data of 2015/16.' },
  { value: 'players', label: 'Player profiles and styles', note: 'Scores, percentiles, styles and similar players.' },
  { value: 'anomaly', label: 'Outliers', note: 'Isolation forests for performances and matches.' },
  { value: 'deep', label: 'Deep learning', note: 'Form sequence model, role network and player autoencoder. Uses the GPU when there is one.' },
  { value: 'all', label: 'Everything', note: 'All of the above, one after the other.' },
]

function Training() {
  const { isAdmin } = useSession()
  const client = useQueryClient()
  const jobs = useQuery(q.jobs('training'))
  const runs = useQuery(q.experiments())
  const [pipeline, setPipeline] = useState<Pipeline>('match_outcome')
  const train = useMutation({
    mutationFn: () => api.train(pipeline),
    onSuccess: () => client.invalidateQueries({ queryKey: q.jobs('training').queryKey }),
  })
  const latest = jobs.data?.[0]
  const running = !!latest && !isFinished(latest.status)
  const wasRunning = useRef(false)
  useEffect(() => {
    if (wasRunning.current && !running) void client.invalidateQueries()
    wasRunning.current = running
  }, [running, client])

  return (
    <div className="space-y-4">
      <Section title="Train again" note="Training runs in the background. The app keeps using the current models until the new ones are ready.">
        {isAdmin ? (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <Select label="What to train" className="w-72" value={pipeline} onChange={(value) => setPipeline(value as Pipeline)} options={PIPELINES} />
              <Button variant="primary" busy={train.isPending || running} onClick={() => train.mutate()}>
                Start training
              </Button>
            </div>
            <p className="mt-2 text-sm text-ink-2">{PIPELINES.find((item) => item.value === pipeline)?.note}</p>
          </>
        ) : (
          <p className="text-sm text-ink-2">Only administrators can start a training run.</p>
        )}
        {train.isError && <Problem className="mt-3">{toApiError(train.error).message}</Problem>}
        {latest && (
          <div className="mt-5 border-t border-line pt-5">
            <JobProgress job={latest} />
          </div>
        )}
        {jobs.data && jobs.data.length > 1 && (
          <ul className="mt-5 text-sm">
            {jobs.data.slice(1, 8).map((job) => (
              <li key={job.id} className="flex flex-wrap items-center gap-3 border-t border-line py-2.5">
                <JobTag status={job.status} /> {job.title}
                <span className="ml-auto text-ink-3">{fmtStamp(job.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="Experiment log" note="Every run with its settings and results, as recorded by MLflow.">
        <QueryView query={runs} what="the experiment log" skeleton={<SkeletonRows rows={8} />}>
          {(rows) => <Experiments rows={rows} />}
        </QueryView>
      </Section>
    </div>
  )
}

const KEY_METRICS = ['test.log_loss', 'test_log_loss', 'cv.log_loss', 'log_loss', 'val_log_loss', 'validation_log_loss', 'test.variance_explained', 'silhouette']

function Experiments({ rows }: { rows: ExperimentRun[] }) {
  const [open, setOpen] = useState<ExperimentRun | null>(null)
  const best = (run: ExperimentRun) => KEY_METRICS.find((key) => key in run.metrics) ?? Object.keys(run.metrics)[0]
  const columns: Column<ExperimentRun>[] = [
    {
      key: 'name',
      header: 'Run',
      sort: (row) => row.name,
      cell: (row) => (
        <button type="button" className="py-1.5 font-semibold transition-colors hover:text-accent" onClick={() => setOpen(row)}>
          {row.name}
        </button>
      ),
    },
    {
      key: 'result',
      header: 'Main result',
      cell: (row) => {
        const key = best(row)
        return key ? (
          <span className="text-ink-2">
            {metricName(key)} <span className="tnum text-ink">{fmtFigure(row.metrics[key])}</span>
          </span>
        ) : (
          '–'
        )
      },
    },
    { key: 'status', header: 'Status', cell: (row) => sentence(row.status.toLowerCase()) },
    { key: 'duration', header: 'Duration', align: 'right', sort: (row) => row.duration_seconds, cell: (row) => fmtDuration(row.duration_seconds) },
    { key: 'started', header: 'Started', align: 'right', sort: (row) => row.started_at, cell: (row) => fmtStamp(row.started_at) },
  ]
  return (
    <>
      <DataTable caption="Experiment runs" columns={columns} rows={rows} rowKey={(row) => row.run_id} maxHeight="34rem" />
      {open && (
        <Dialog title={open.name} onClose={() => setOpen(null)} wide>
          <div className="grid gap-8 sm:grid-cols-2">
            <Pairs title="Results" rows={open.metrics} />
            <Pairs title="Settings" rows={open.params} />
          </div>
        </Dialog>
      )}
    </>
  )
}
