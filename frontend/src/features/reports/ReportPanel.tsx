import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Dialog } from '@/components/ui/Dialog'
import { Tag } from '@/components/ui/Marks'
import { cx } from '@/lib/cx'
import { fmtNum, fmtStamp, sentence } from '@/lib/format'
import { Markdown } from '@/lib/markdown'
import type { Json, Report, SourceRef } from '@/types/api'

/** A citation marker. Opens the evidence behind the sentence it follows. */
function CiteButton({ id, onOpen }: { id: string; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Open source ${id}`}
      className="mx-0.5 rounded-sm bg-raise px-1 align-[0.1em] text-[0.72em] leading-4 font-semibold text-ink-2 transition-colors hover:bg-cyan hover:text-night"
    >
      {id}
    </button>
  )
}

function cell(value: Json | undefined): string {
  if (value === null || value === undefined) return '–'
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : fmtNum(value)
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  return typeof value === 'object' ? JSON.stringify(value) : value
}

export function SourceTable({ rows, label }: { rows: Record<string, Json>[]; label: string }) {
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter((key) => key !== 'id' && !key.endsWith('_id'))
  const numeric = (key: string) => rows.every((row) => row[key] === null || typeof row[key] === 'number')
  return (
    <div className="max-h-96 overflow-auto" role="region" aria-label={label} tabIndex={0}>
      <table className="w-full text-sm">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            {columns.map((key) => (
              <th
                key={key}
                scope="col"
                className={cx('border-b border-edge py-1.5 pr-4 font-medium whitespace-nowrap text-ink-2', numeric(key) ? 'text-right' : 'text-left')}
              >
                {sentence(key)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {columns.map((key) => (
                <td key={key} className={cx('border-b border-line py-1.5 pr-4', numeric(key) ? 'text-right' : 'text-left')}>
                  {cell(row[key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function SourceDialog({ source, onClose }: { source: SourceRef; onClose: () => void }) {
  return (
    <Dialog title={`${source.id}. ${source.title}`} onClose={onClose} wide={!!source.data?.length}>
      <p className="mb-2 text-xs text-ink-3">
        {source.kind === 'query' ? 'Result of a database query' : 'Passage from an indexed document'}
        {source.score !== null && `, relevance ${fmtNum(source.score)}`}
      </p>
      <p className="text-sm whitespace-pre-line text-ink-2">{source.detail}</p>
      {source.data && source.data.length > 0 && (
        <div className="mt-4">
          <SourceTable rows={source.data} label={source.title} />
        </div>
      )}
      {source.link && /^\/(?!\/)/.test(source.link) && (
        <p className="mt-4 text-sm">
          <Link to={source.link} className="link">
            Open this in the app
          </Link>
        </p>
      )}
    </Dialog>
  )
}

/** Markdown with working citations, plus the list of sources. Shared by reports and the AI analyst. */
export function CitedText({ content, sources, footer, wide }: { content: string; sources: SourceRef[]; footer?: ReactNode; wide?: boolean }) {
  const [open, setOpen] = useState<SourceRef | null>(null)
  const byId = new Map(sources.map((source) => [source.id, source]))
  return (
    <>
      <div className={cx('prose-report', wide && 'prose-wide')}>
        <Markdown
          text={content}
          cite={(id, key) => {
            const source = byId.get(id)
            return source ? <CiteButton key={key} id={id} onOpen={() => setOpen(source)} /> : <span key={key}>[{id}]</span>
          }}
        />
      </div>
      {sources.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-1.5 border-t border-line pt-3 text-xs" aria-label="Sources">
          {sources.map((source) => (
            <li key={source.id}>
              <button
                type="button"
                onClick={() => setOpen(source)}
                className="flex items-baseline gap-1.5 rounded-md border border-line bg-raise/60 px-2 py-1 text-left text-ink-2 transition-colors hover:border-rim hover:text-ink"
              >
                <span className="font-semibold text-cyan">{source.id}</span> {source.title}
              </button>
            </li>
          ))}
        </ul>
      )}
      {footer}
      {open && <SourceDialog source={open} onClose={() => setOpen(null)} />}
    </>
  )
}

export function FallbackTag() {
  return (
    <Tag tone="warn" title="No language model is configured. The text is assembled from query results with fixed wording.">
      Written without a language model
    </Tag>
  )
}

export function ReportPanel({ report }: { report: Report }) {
  return (
    <article aria-label={report.title}>
      <header className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-1">
        <h3 className="text-lg">{report.title}</h3>
        {report.is_fallback ? <FallbackTag /> : <Tag>{report.provider}</Tag>}
        <span className="text-xs text-ink-3">{fmtStamp(report.generated_at)}</span>
      </header>
      <CitedText wide content={report.content} sources={report.sources} />
    </article>
  )
}
