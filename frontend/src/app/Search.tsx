import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { q } from '@/api/queries'
import { Monogram } from '@/components/ui/Stat'
import { cx } from '@/lib/cx'
import { useDebounced } from '@/lib/useDebounced'
import { Icon } from './icons'
import { PAGES } from './nav'

interface Hit {
  key: string
  group: 'Pages' | 'Players' | 'Teams'
  to: string
  title: string
  note: string
  mark: ReactNode
}

const fold = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

/**
 * One box for everything: pages at once, players and teams from the database as you type.
 * With `onPick` it hands over the name of a player or team instead of opening a page.
 */
export function SearchDialog({ onClose, onPick }: { onClose: () => void; onPick?: (name: string) => void }) {
  const label = onPick ? 'Search players and teams' : 'Search players, teams and pages'
  const id = useId()
  const navigate = useNavigate()
  const dialog = useRef<HTMLDialogElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const [text, setText] = useState('')
  const [index, setIndex] = useState(0)
  const term = useDebounced(text.trim(), 180)
  const enabled = term.length >= 2
  const players = useQuery({ ...q.players({ search: term, page_size: 5, sort: 'minutes', order: 'desc' }), enabled })
  const teams = useQuery({ ...q.teams({ search: term }), enabled })

  useEffect(() => {
    const element = dialog.current
    if (element && !element.open) element.showModal?.()
    return () => element?.close?.()
  }, [])

  const hits = useMemo(() => {
    const needle = fold(text.trim())
    const pages: Hit[] = (onPick ? [] : PAGES).filter((page) => fold(`${page.label} ${page.words ?? ''}`).includes(needle))
      .slice(0, needle ? 4 : 8)
      .map((page) => ({
        key: page.to,
        group: 'Pages',
        to: page.to,
        title: page.label,
        note: page.hint,
        mark: (
          <span className="grid size-8 shrink-0 place-items-center rounded-md border border-line bg-deck text-ink-2">
            <Icon name={page.icon} />
          </span>
        ),
      }))
    if (needle.length < 2) return pages
    const people: Hit[] = (players.data?.items ?? []).map((player) => ({
      key: `player-${player.id}`,
      group: 'Players',
      to: `/players/${player.id}`,
      title: player.name,
      note: `${player.position}, ${player.team.name}`,
      mark: <Monogram name={player.name} className="size-8 text-xs" />,
    }))
    const clubs: Hit[] = (teams.data ?? []).slice(0, 5).map((team) => ({
      key: `team-${team.id}`,
      group: 'Teams',
      to: `/teams/${team.id}`,
      title: team.name,
      note: team.country,
      mark: (
        <span className="grid size-8 shrink-0 place-items-center rounded-md border border-line bg-deck text-ink-2">
          <Icon name="matches" />
        </span>
      ),
    }))
    return [...pages, ...people, ...clubs]
  }, [text, players.data, teams.data, onPick])

  const active = Math.min(index, Math.max(0, hits.length - 1))
  const typed = text.trim()
  const searching = typed.length >= 2 && (typed !== term || players.isFetching || teams.isFetching)
  const failed = players.isError || teams.isError
  function open(hit: Hit) {
    onClose()
    if (onPick) onPick(hit.title)
    else void navigate(hit.to)
  }
  function move(next: number) {
    const target = (next + hits.length) % Math.max(1, hits.length)
    setIndex(target)
    list.current?.querySelector(`[data-index="${target}"]`)?.scrollIntoView?.({ block: 'nearest' })
  }

  return (
    <dialog
      ref={dialog}
      aria-label="Search"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="sheet-dialog mx-auto mt-[12dvh] mb-auto w-[min(94vw,38rem)] overflow-hidden rounded-lg border border-edge bg-sheet p-0 text-ink shadow-float"
    >
      <div className="flex items-center gap-3 border-b border-line px-4">
        <Icon name="search" className="size-4.5 shrink-0 text-ink-3" />
        <input
          // eslint-disable-next-line jsx-a11y/no-autofocus -- the dialog exists only to type into this box
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-activedescendant={hits.length ? `${id}-${active}` : undefined}
          aria-label={label}
          autoComplete="off"
          spellCheck={false}
          placeholder={label}
          className="h-14 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-ink-3"
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            setIndex(0)
          }}
          onKeyDown={(event) => {
            if (event.key === 'ArrowDown') {
              event.preventDefault()
              move(active + 1)
            } else if (event.key === 'ArrowUp') {
              event.preventDefault()
              move(active - 1)
            } else if (event.key === 'Enter' && hits[active]) {
              event.preventDefault()
              open(hits[active])
            }
          }}
        />
        <button type="button" onClick={onClose} aria-label="Close search" className="rounded-md p-2 text-ink-3 transition-colors hover:bg-raise hover:text-ink">
          <Icon name="close" />
        </button>
      </div>
      <ul ref={list} id={`${id}-list`} role="listbox" aria-label="Results" className="max-h-[56dvh] overflow-y-auto p-2">
        {hits.map((hit, position) => (
          <li key={hit.key} role="presentation">
            {hits[position - 1]?.group !== hit.group && <p className="px-2.5 pt-2.5 pb-1 text-xs text-ink-3">{hit.group}</p>}
            {/* The input owns the keyboard: options are reached with the arrow keys, not with Tab. */}
            {/* eslint-disable-next-line jsx-a11y/click-events-have-key-events */}
            <div
              id={`${id}-${position}`}
              data-index={position}
              role="option"
              tabIndex={-1}
              aria-selected={position === active}
              onMouseEnter={() => setIndex(position)}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => open(hit)}
              className={cx('flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-2', position === active && 'bg-raise')}
            >
              {hit.mark}
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{hit.title}</span>
                <span className="block truncate text-xs text-ink-2">{hit.note}</span>
              </span>
              {position === active && <Icon name="right" className="size-3.5 text-accent" />}
            </div>
          </li>
        ))}
      </ul>
      {hits.length === 0 && (
        <p className="px-5 pt-1 pb-6 text-sm text-ink-2">
          {searching
            ? 'Searching'
            : typed.length < 2
              ? 'Type at least two letters of a name.'
              : failed
                ? 'The search is not available right now. Try again in a moment.'
                : `Nothing matches “${typed}”. Player data covers 2015/16 in four leagues.`}
        </p>
      )}
      <p aria-live="polite" className="sr-only">
        {searching ? 'Searching' : `${hits.length} results`}
      </p>
    </dialog>
  )
}
