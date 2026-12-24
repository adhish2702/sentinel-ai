import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react'
import { cx } from '@/lib/cx'

export function Label({ htmlFor, children, hint }: { htmlFor: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label htmlFor={htmlFor} className="mb-1 block text-xs font-medium text-ink-2">
      {children}
      {hint && <span className="font-normal text-ink-3"> {hint}</span>}
    </label>
  )
}

export interface Option {
  value: string
  label: string
}

export function Select({
  label,
  options,
  onChange,
  className,
  hideLabel,
  ...rest
}: Omit<SelectHTMLAttributes<HTMLSelectElement>, 'onChange'> & {
  label: string
  options: Option[]
  onChange: (value: string) => void
  hideLabel?: boolean
}) {
  const id = useId()
  return (
    <div className={className}>
      {!hideLabel && <Label htmlFor={id}>{label}</Label>}
      <select
        id={id}
        className="field"
        aria-label={hideLabel ? label : undefined}
        onChange={(event) => onChange(event.target.value)}
        {...rest}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  )
}

export function TextField({
  label,
  hint,
  error,
  className,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string; error?: string }) {
  const id = useId()
  const noteId = `${id}-note`
  return (
    <div className={className}>
      <Label htmlFor={id}>{label}</Label>
      <input
        id={id}
        className="field"
        aria-invalid={!!error}
        aria-describedby={hint || error ? noteId : undefined}
        {...rest}
      />
      {(error || hint) && (
        <p id={noteId} className={cx('mt-1 text-xs', error ? 'text-ink' : 'text-ink-3')}>
          {error ? <span className="border-l-2 border-loss pl-1.5">{error}</span> : hint}
        </p>
      )}
    </div>
  )
}

export function Checkbox({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: ReactNode
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}) {
  return (
    <label className="inline-flex min-h-8 cursor-pointer items-center gap-2 text-sm text-ink-2 has-checked:text-ink">
      <input
        type="checkbox"
        className="size-4 accent-(--color-flag)"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
      {label}
    </label>
  )
}

/** Mutually exclusive choice, kept as real radio buttons so arrow keys work. */
export function Segmented<V extends string>({
  label,
  value,
  options,
  onChange,
  className,
}: {
  label: string
  value: V
  options: { value: V; label: ReactNode; disabled?: boolean; title?: string }[]
  onChange: (value: V) => void
  className?: string
}) {
  const name = useId()
  return (
    <fieldset className={cx('min-w-0', className)}>
      <legend className="sr-only">{label}</legend>
      <div className="inline-flex max-w-full flex-wrap gap-px overflow-hidden rounded-md border border-line bg-line">
        {options.map((option) => (
          <label
            key={option.value}
            title={option.title}
            className={cx(
              'relative inline-flex h-9 items-center bg-sheet px-3 text-sm font-medium text-ink-2 sm:h-8',
              'has-checked:bg-raise has-checked:text-ink has-checked:shadow-[inset_0_-2px_0_var(--color-flag)]',
              'has-focus-visible:z-10 has-focus-visible:outline-2 has-focus-visible:outline-flag',
              option.disabled ? 'cursor-not-allowed opacity-50' : 'cursor-pointer hover:text-ink',
            )}
          >
            <input
              type="radio"
              name={name}
              className="sr-only"
              checked={value === option.value}
              disabled={option.disabled}
              onChange={() => onChange(option.value)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

export function FilterBar({ children, onReset }: { children: ReactNode; onReset?: () => void }) {
  return (
    <div className="mb-5 flex flex-wrap items-end gap-3 border-y border-line py-3" role="group" aria-label="Filters">
      {children}
      {onReset && (
        <button type="button" onClick={onReset} className="h-9 px-1 text-sm link">
          Clear filters
        </button>
      )}
    </div>
  )
}
