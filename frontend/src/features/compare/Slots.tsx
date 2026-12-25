import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/Button'
import { PositionMark } from '@/components/ui/Marks'
import { Monogram } from '@/components/ui/Stat'
import { ScoreDial } from '@/features/players/PlayerCard'
import { PlayerSearch } from '@/features/players/PlayerSearch'
import { cx } from '@/lib/cx'
import type { PlayerDetail } from '@/types/api'
import { PAIR_COLORS } from './Gaps'

const NAMES = ['First player', 'Second player', 'Third player', 'Fourth player', 'Fifth player']

/** One place per player. Two are always there; a third to fifth opens once the ones before are taken. */
export function Slots({ ids, players, max, onChange }: { ids: number[]; players: PlayerDetail[]; max: number; onChange: (ids: number[]) => void }) {
  const [editing, setEditing] = useState<number | null>(null)
  const list = useRef<HTMLOListElement>(null)
  const picked = useRef(false)
  const chosen = ids.join()
  useEffect(() => {
    if (!picked.current) return
    picked.current = false
    // The field just used is gone: go on to the second player, or stay near the list.
    const next = chosen.includes(',') ? null : list.current?.querySelector('input')
    ;(next ?? list.current)?.focus({ preventScroll: true })
  }, [chosen])
  const count = Math.max(2, Math.min(max, ids.length + 1))
  return (
    <ol
      ref={list}
      tabIndex={-1}
      className="mb-4 grid grid-cols-[repeat(auto-fit,minmax(min(100%,17rem),1fr))] gap-4 outline-none"
      aria-label="Players to compare"
    >
      {Array.from({ length: count }, (_, index) => {
        const id = ids[index]
        const player = players.find((item) => item.id === id)
        const search = id === undefined || editing === index
        const color = ids.length === 2 ? PAIR_COLORS[index] : undefined
        return (
          <li key={id ?? `empty-${index}`} className={cx('relative flex min-h-32 flex-col justify-center overflow-visible p-4', id === undefined ? 'rounded-lg border border-dashed border-edge' : 'panel')}>
            {color && <span aria-hidden="true" className="absolute inset-y-4 left-0 w-1 rounded-r-full" style={{ background: color }} />}
            {search ? (
              <div className="flex items-end gap-2">
                <PlayerSearch
                  label={index > 1 && id === undefined ? 'Add another player' : NAMES[index]!}
                  className="min-w-0 flex-1"
                  exclude={ids}
                  onSelect={(choice) => {
                    picked.current = true
                    onChange(id === undefined ? [...ids, choice.id] : ids.map((item) => (item === id ? choice.id : item)))
                    setEditing(null)
                  }}
                />
                {id !== undefined && (
                  <Button variant="quiet" onClick={() => setEditing(null)}>
                    Cancel
                  </Button>
                )}
              </div>
            ) : (
              <div className="flex items-start gap-3">
                <Monogram name={player?.name ?? '?'} className="size-12 text-base" />
                <div className="min-w-0 flex-1">
                  <h2 className="font-sans text-base leading-5 font-semibold tracking-normal">
                    {player ? (
                      <Link to={`/players/${player.id}`} className="hover:underline">
                        {player.name}
                      </Link>
                    ) : (
                      `Player ${id}`
                    )}
                  </h2>
                  {player && (
                    <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-ink-2">
                      <PositionMark group={player.position_group} /> {player.team.name}
                      <span className="text-ink-3">{player.cluster_label ?? 'No style, under 900 minutes'}</span>
                    </p>
                  )}
                  <p className="mt-2.5 flex gap-4 text-xs">
                    <button type="button" className="link" onClick={() => setEditing(index)}>
                      Change<span className="sr-only"> {player?.name}</span>
                    </button>
                    <button type="button" className="link" onClick={() => onChange(ids.filter((item) => item !== id))}>
                      Remove<span className="sr-only"> {player?.name}</span>
                    </button>
                  </p>
                </div>
                {player && <ScoreDial player={player} />}
              </div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
