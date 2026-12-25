import { useId, useRef, useState, type ReactNode } from 'react'
import { Icon } from '@/app/icons'
import { cx } from '@/lib/cx'
import { fmtBytes, fmtShare } from '@/lib/format'
import { Button } from './Button'
import { Problem } from './Page'

/** A file picker that also accepts a dropped file. The server checks the content again. */
export function FileDrop({
  title,
  hint,
  accept,
  maxBytes,
  progress,
  error,
  extra,
  onFile,
  onCancel,
}: {
  title: string
  hint: ReactNode
  /** Accept list for the file dialog, for example ".mp4,.mov". */
  accept: string
  maxBytes: number
  /** Share sent so far, 0-1, while an upload runs. */
  progress: number | null
  error?: string
  /** Another way to begin, next to the file button. */
  extra?: ReactNode
  onFile: (file: File) => void
  onCancel?: () => void
}) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [problem, setProblem] = useState<string>()
  const busy = progress !== null

  function take(file: File | undefined) {
    if (!file || busy) return
    const suffix = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    const allowed = accept.split(',')
    if (!allowed.includes(suffix)) return setProblem(`This file type is not supported. Use ${allowed.map((item) => item.slice(1).toUpperCase()).join(', ')}.`)
    if (file.size > maxBytes) return setProblem(`The file is ${fmtBytes(file.size)}. The limit is ${fmtBytes(maxBytes)}.`)
    if (file.size === 0) return setProblem('The file is empty.')
    setProblem(undefined)
    onFile(file)
  }
  const message = problem ?? error

  return (
    <div
      className={cx('rounded-lg border-[1.5px] border-dashed p-5 transition-colors sm:p-7', over ? 'border-accent bg-accent/8' : 'border-edge bg-sheet hover:border-rim')}
      onDragOver={(event) => {
        event.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault()
        setOver(false)
        take(event.dataTransfer.files[0])
      }}
    >
      <div className="flex flex-wrap items-center gap-x-5 gap-y-4">
        <span
          aria-hidden="true"
          className={cx('grid size-13 shrink-0 place-items-center rounded-full border transition-colors', over ? 'border-accent text-accent' : 'border-edge bg-raise text-ink-2')}
        >
          <Icon name="upload" className="size-5.5" />
        </span>
        <div className="min-w-0 flex-1 basis-60">
          <label htmlFor={id} className="text-base font-semibold">
            {over ? 'Drop the file to start' : title}
          </label>
          <div className="mt-0.5 text-sm text-ink-2">{hint}</div>
        </div>
        <input
          ref={input}
          id={id}
          type="file"
          accept={accept}
          disabled={busy}
          className="sr-only"
          tabIndex={-1}
          onChange={(event) => {
            take(event.target.files?.[0])
            event.target.value = ''
          }}
        />
        <div className="flex flex-wrap gap-2">
          {busy ? (
            onCancel && <Button onClick={onCancel}>Stop upload</Button>
          ) : (
            <>
              {extra}
              <Button variant="primary" onClick={() => input.current?.click()}>
                Choose a file
              </Button>
            </>
          )}
        </div>
      </div>
      {busy && (
        <div className="mt-5" role="status">
          <ProgressBar value={progress} label="Upload" />
          <p className="mt-1.5 tnum text-xs text-ink-2">{progress < 1 ? `${fmtShare(progress)} sent` : 'Checking the file'}</p>
        </div>
      )}
      {message && !busy && <Problem className="mt-4">{message}</Problem>}
    </div>
  )
}

export function ProgressBar({ value, label }: { value: number; label: string }) {
  const percent = Math.round(Math.min(1, Math.max(0, value)) * 100)
  return (
    <div role="progressbar" aria-label={label} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="h-1.5 rounded-full bg-line">
      <div className="h-full rounded-full bg-accent transition-[width] duration-300" style={{ width: `${percent}%` }} />
    </div>
  )
}
