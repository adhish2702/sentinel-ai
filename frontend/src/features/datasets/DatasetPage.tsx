import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { isFinished, q } from '@/api/queries'
import { useSession } from '@/app/auth'
import { Icon } from '@/app/icons'
import { Button } from '@/components/ui/Button'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { ConfirmDialog } from '@/components/ui/Dialog'
import { Page, Problem, Section } from '@/components/ui/Page'
import { QueryView } from '@/components/ui/States'
import { JobProgress } from '@/features/jobs/JobProgress'
import { cx } from '@/lib/cx'
import { fmtBytes, fmtInt, fmtPct, fmtStamp, plural, sentence } from '@/lib/format'
import type { ColumnProfile, Dataset, Json } from '@/types/api'
import { DatasetTag } from './DatasetsPage'

export default function DatasetPage() {
  const id = Number(useParams().id)
  const { isAdmin } = useSession()
  const navigate = useNavigate()
  const client = useQueryClient()
  const dataset = useQuery(q.dataset(id))
  const [jobId, setJobId] = useState<string>()
  const [removing, setRemoving] = useState(false)
  const jobs = useQuery({ ...q.jobs('ingestion'), enabled: isAdmin })
  const job = jobs.data?.find((item) => item.id === jobId) ?? jobs.data?.find((item) => !isFinished(item.status) && item.title === `Ingest ${dataset.data?.name}`)
  const running = !!job && !isFinished(job.status)

  const ingest = useMutation({
    mutationFn: () => api.ingestDataset(id),
    onSuccess: (started) => {
      setJobId(started.id)
      return client.invalidateQueries({ queryKey: q.jobs('ingestion').queryKey })
    },
  })
  const remove = useMutation({
    mutationFn: () => api.deleteDataset(id),
    onSuccess: async () => {
      void navigate('/datasets', { replace: true })
      await client.invalidateQueries({ queryKey: q.datasets().queryKey })
    },
  })
  // New matches change nearly every page, so drop the whole cache once an ingestion ends.
  const wasRunning = useRef(false)
  useEffect(() => {
    if (wasRunning.current && !running) void client.invalidateQueries()
    wasRunning.current = running
  }, [running, client])

  const data = dataset.data
  const upload = data?.origin === 'upload'
  const ingestible = upload && data.kind === 'match_results' && data.status !== 'invalid' && data.status !== 'ingested'
  return (
    <Page
      title={data?.name ?? 'Dataset'}
      back={{ to: '/datasets', label: 'Dataset Management' }}
      intro={data && `${data.origin === 'builtin' ? 'Built in' : 'Uploaded'}, added ${fmtStamp(data.created_at)}`}
      actions={
        <div className="flex flex-wrap gap-2">
          {isAdmin && upload && (
            <Button onClick={() => setRemoving(true)} disabled={running}>
              <Icon name="trash" className="size-4" />
              Delete
            </Button>
          )}
          {isAdmin && ingestible && (
            <Button variant="primary" busy={ingest.isPending || running} onClick={() => ingest.mutate()}>
              Ingest the matches
            </Button>
          )}
        </div>
      }
    >
      {ingest.isError && <Problem className="mb-4">{toApiError(ingest.error).message}</Problem>}
      {job && (
        <div className="mb-4 panel p-4 sm:p-5">
          <JobProgress job={job} />
        </div>
      )}
      <QueryView query={dataset} what="this dataset">
        {(value) => <Details data={value} />}
      </QueryView>
      {removing && data && (
        <ConfirmDialog
          title="Delete this dataset?"
          action="Delete"
          busy={remove.isPending}
          error={remove.isError ? toApiError(remove.error).message : undefined}
          onConfirm={() => remove.mutate()}
          onClose={() => setRemoving(false)}
        >
          The uploaded file and its checks will be gone for good. {data.status === 'ingested' && 'Matches that were already ingested stay in the database.'}
        </ConfirmDialog>
      )}
    </Page>
  )
}

/** Figures of the check that have no section of their own. */
const HANDLED = new Set(['columns', 'issues', 'sample', 'sample_rows'])
const LABEL: Record<string, string> = {
  rows_in: 'Rows read',
  rows_valid: 'Valid rows',
  duplicates: 'Duplicate rows',
  duplicate_fixtures: 'Fixtures listed twice',
  files: 'Source files',
}

function Details({ data }: { data: Dataset }) {
  const { profile } = data
  const figures = Object.entries(profile).filter((entry): entry is [string, number] => !HANDLED.has(entry[0]) && typeof entry[1] === 'number')
  const columns = profile.columns ?? []
  const rows = profile.sample_rows ?? profile.sample ?? []
  const issues = (profile.issues ?? []).map((issue) =>
    typeof issue === 'string' ? { severity: 'info', message: issue, rows: 0 } : { severity: String(issue.severity ?? 'info'), message: String(issue.message ?? ''), rows: Number(issue.rows ?? 0) },
  )
  return (
    <div className="space-y-4">
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Section title="About this dataset">
          <dl className="grid gap-x-8 gap-y-0.5 text-sm sm:gap-y-3 sm:grid-cols-[9rem_minmax(0,1fr)]">
            <Fact label="Status">
              <DatasetTag status={data.status} />
            </Fact>
            <Fact label="Content">{sentence(data.kind)}</Fact>
            <Fact label="Rows">{fmtInt(data.row_count)}</Fact>
            {data.size_bytes !== null && <Fact label="Size">{fmtBytes(data.size_bytes)}</Fact>}
            {figures
              .filter(([key, value]) => !(key === 'rows_in' && value === data.row_count))
              .map(([key, value]) => (
                <Fact key={key} label={LABEL[key] ?? sentence(key)}>
                  {fmtInt(value)}
                </Fact>
              ))}
            {data.licence && <Fact label="Licence">{data.licence}</Fact>}
            {data.source_url && (
              <Fact label="Source">
                <a href={data.source_url} target="_blank" rel="noreferrer" className="link break-all">
                  {data.source_url}
                </a>
              </Fact>
            )}
            {data.sha256 && (
              <Fact label="Fingerprint">
                <code className="text-xs break-all text-ink-2">{data.sha256}</code>
              </Fact>
            )}
          </dl>
        </Section>

        <Section title="What the checks found">
          {issues.length === 0 ? (
            <p className="flex items-center gap-2.5 text-sm">
              <Icon name="check" className="size-4 text-accent" />
              No problems.
            </p>
          ) : (
            <ul className="space-y-2 text-sm">
              {issues.map((issue) => (
                <li key={issue.message} className="flex gap-2.5">
                  <Icon
                    name={issue.severity === 'info' ? 'insight' : 'alert'}
                    className={cx('mt-0.5 size-4 shrink-0', issue.severity === 'error' ? 'text-loss' : issue.severity === 'warning' ? 'text-warn' : 'text-cyan')}
                  />
                  <span className="min-w-0">
                    <span className="font-semibold">{sentence(issue.severity)}.</span> {issue.message}
                    {issue.rows > 0 && <span className="text-ink-2"> ({plural(issue.rows, 'row')})</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      {columns.length > 0 && (
        <Section title="Columns" note={plural(columns.length, 'column')}>
          <DataTable caption="Columns" columns={COLUMNS} rows={columns} rowKey={(row) => row.name} maxHeight="30rem" />
        </Section>
      )}
      {rows.length > 0 && (
        <Section title="First rows">
          <DataTable
            caption="First rows"
            columns={(columns.length > 0 ? columns.map((column) => column.name) : Object.keys(rows[0]!)).map((key) => ({ key, header: key, cell: (row: Record<string, Json>) => show(row[key]) }))}
            rows={rows}
            rowKey={(row) => rows.indexOf(row)}
          />
        </Section>
      )}
    </div>
  )
}

const show = (value: Json | undefined) => (value === null || value === undefined || value === '' ? '–' : String(value))

const typeName = (dtype: string) =>
  /^u?int/i.test(dtype) ? 'Whole number' : /^float/i.test(dtype) ? 'Number' : /^(str|object|category)/.test(dtype) ? 'Text' : /^datetime/.test(dtype) ? 'Date' : /^bool/.test(dtype) ? 'Yes or no' : dtype

const COLUMNS: Column<ColumnProfile>[] = [
  { key: 'name', header: 'Name', sort: (row) => row.name, cell: (row) => <code>{row.name}</code> },
  { key: 'type', header: 'Type', cell: (row) => typeName(row.dtype) },
  { key: 'missing', header: 'Missing', align: 'right', sort: (row) => row.missing_pct, cell: (row) => fmtPct(row.missing_pct) },
  { key: 'unique', header: 'Different values', align: 'right', sort: (row) => row.unique, cell: (row) => fmtInt(row.unique) },
  { key: 'min', header: 'Lowest', align: 'right', cell: (row) => show(row.min) },
  { key: 'max', header: 'Highest', align: 'right', cell: (row) => show(row.max) },
]

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-ink-2">{label}</dt>
      <dd className="max-sm:mb-2.5">{children}</dd>
    </>
  )
}
