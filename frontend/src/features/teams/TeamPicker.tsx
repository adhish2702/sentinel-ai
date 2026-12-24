import { useState } from 'react'
import { Combobox } from '@/components/ui/Combobox'
import type { TeamRef } from '@/types/api'

/** Accents and case do not matter when typing: "bayern munchen" finds Bayern München. */
const plain = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

export function TeamPicker({
  label,
  teams,
  selected,
  onSelect,
  loading,
  className,
}: {
  label: string
  teams: TeamRef[]
  selected?: TeamRef
  onSelect: (team: TeamRef) => void
  loading?: boolean
  className?: string
}) {
  const [text, setText] = useState('')
  const wanted = plain(text.trim())
  return (
    <Combobox
      label={label}
      className={className}
      placeholder="Choose a team"
      selectedText={selected?.name}
      query={text}
      onQuery={setText}
      items={teams.filter((team) => plain(team.name).includes(wanted)).slice(0, 60)}
      itemKey={(team) => team.id}
      renderItem={(team) => (
        <span className="flex justify-between gap-3">
          <span className="truncate">{team.name}</span>
          <span className="text-xs text-ink-3">{team.country}</span>
        </span>
      )}
      onSelect={onSelect}
      loading={loading}
      emptyText="No team with this name"
    />
  )
}
