import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { q } from '@/api/queries'
import { Combobox } from '@/components/ui/Combobox'
import { PositionMark } from '@/components/ui/Marks'
import { useDebounced } from '@/lib/useDebounced'
import type { PlayerRow } from '@/types/api'

export function PlayerSearch({
  label,
  onSelect,
  exclude = [],
  className,
  placeholder = 'Type a name',
}: {
  label: string
  onSelect: (player: PlayerRow) => void
  exclude?: number[]
  className?: string
  placeholder?: string
}) {
  const [text, setText] = useState('')
  const search = useDebounced(text.trim())
  const players = useQuery(q.players({ search: search || undefined, sort: 'performance_score', page_size: 10 }))
  return (
    <Combobox
      label={label}
      className={className}
      placeholder={placeholder}
      query={text}
      onQuery={setText}
      items={(players.data?.items ?? []).filter((item) => !exclude.includes(item.id))}
      itemKey={(item) => item.id}
      renderItem={(item) => (
        <span className="flex items-center justify-between gap-3">
          <span className="min-w-0">
            <span className="block truncate">{item.name}</span>
            <span className="block truncate text-xs text-ink-2">{item.team.name}</span>
          </span>
          <PositionMark group={item.position_group} />
        </span>
      )}
      onSelect={onSelect}
      loading={players.isFetching}
      emptyText="No player with this name. Player data covers 2015/16 only."
      clearOnSelect
    />
  )
}
