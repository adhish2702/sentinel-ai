import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { q } from '@/api/queries'
import { useSession } from '@/app/auth'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { FileDrop } from '@/components/ui/FileDrop'
import { Tag } from '@/components/ui/Marks'
import { Page, Section } from '@/components/ui/Page'
import { QueryView } from '@/components/ui/States'
import { fmtBytes, fmtInt, fmtStamp, sentence } from '@/lib/format'
import type { Dataset } from '@/types/api'

export function DatasetTag({ status }: { status: string }) {
  return <Tag tone={status === 'ingested' ? 'good' : status === 'invalid' || status === 'failed' ? 'bad' : 'plain'}>{sentence(status)}</Tag>
}

const columns: Column<Dataset>[] = [
  {
    key: 'name',
    header: 'Name',
    sort: (row) => row.name,
    cell: (row) => (
      <Link to={`/datasets/${row.id}`} className="inline-block max-w-[34rem] truncate align-middle font-semibold hover:underline" title={row.name}>
        {row.name}
      </Link>
    ),
  },
  { key: 'kind', header: 'Content', sort: (row) => row.kind, cell: (row) => sentence(row.kind) },
  { key: 'origin', header: 'Origin', cell: (row) => (row.origin === 'builtin' ? 'Built in' : 'Upload') },
  { key: 'rows', header: 'Rows', align: 'right', sort: (row) => row.row_count, cell: (row) => fmtInt(row.row_count) },
  { key: 'size', header: 'Size', align: 'right', sort: (row) => row.size_bytes, cell: (row) => fmtBytes(row.size_bytes) },
  { key: 'status', header: 'Status', cell: (row) => <DatasetTag status={row.status} /> },
  { key: 'added', header: 'Added', align: 'right', sort: (row) => row.created_at, cell: (row) => fmtStamp(row.created_at) },
]

export default function DatasetsPage() {
  const { isAdmin } = useSession()
  const navigate = useNavigate()
  const client = useQueryClient()
  const datasets = useQuery(q.datasets())
  const [progress, setProgress] = useState<number | null>(null)
  const upload = useMutation({
    mutationFn: (file: File) => {
      setProgress(0)
      return api.uploadDataset(file, setProgress)
    },
    onSuccess: (dataset) => {
      void client.invalidateQueries({ queryKey: q.datasets().queryKey })
      void navigate(`/datasets/${dataset.id}`)
    },
    onSettled: () => setProgress(null),
  })
  return (
    <Page title="Datasets" intro="Where every figure in this app comes from, under which licence, and what the checks found.">
      <QueryView query={datasets} what="the datasets">
        {(rows) => <DataTable caption="Datasets" columns={columns} rows={rows} rowKey={(row) => row.id} />}
      </QueryView>
      <Section title="Add match results" className="mt-12" note="An uploaded file is checked first. Nothing reaches the database until you ingest it.">
        {isAdmin ? (
          <FileDrop
            title="Upload a CSV file"
            hint={
              <>
                Up to 50 MB. Needed columns: <code>Div, Date, HomeTeam, AwayTeam, FTHG, FTAG, FTR</code>, the format of football-data.co.uk.
              </>
            }
            accept=".csv"
            maxBytes={50 * 1024 * 1024}
            progress={progress}
            error={upload.isError ? toApiError(upload.error).message : undefined}
            onFile={(file) => upload.mutate(file)}
          />
        ) : (
          <p className="text-sm text-ink-2">Only administrators can add data.</p>
        )}
      </Section>
    </Page>
  )
}
