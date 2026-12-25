import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { PositionMark } from '@/components/ui/Marks'
import { Dial, Monogram } from '@/components/ui/Stat'
import { fmtInt, fmtNum } from '@/lib/format'
import type { PlayerRow } from '@/types/api'

export function ScoreDial({ player, className }: { player: PlayerRow; className?: string }) {
  if (player.performance_score === null) return null
  return (
    <Dial
      className={className ?? 'size-14 text-base'}
      value={player.performance_score / 100}
      label={`Performance score ${fmtNum(player.performance_score, 0)} of 100`}
      text={fmtNum(player.performance_score, 0)}
    />
  )
}

/** A player at a glance: who, where, how good and how much. */
export function PlayerCard({ player, highlight, action }: { player: PlayerRow; highlight?: { label: string; value: string }; action?: ReactNode }) {
  const figures =
    player.position_group === 'GK'
      ? [
          ['Matches', fmtInt(player.matches)],
          ['Starts', fmtInt(player.starts)],
          ['Minutes', fmtInt(player.minutes)],
        ]
      : [
          ['Goals', fmtInt(player.goals)],
          ['Assists', fmtInt(player.assists)],
          ['Minutes', fmtInt(player.minutes)],
        ]
  return (
    <article className="relative flex h-full flex-col gap-4 panel panel-link p-4">
      <div className="flex items-start gap-3">
        <Monogram name={player.name} className="size-12 text-base" />
        <div className="min-w-0 flex-1">
          {/* The link covers the card. Anything else that can be pressed sits above it. */}
          <h3 className="leading-5">
            <Link to={`/players/${player.id}`} className="after:absolute after:inset-0 after:rounded-lg">
              {player.name}
            </Link>
          </h3>
          <p className="mt-0.5 truncate text-sm text-ink-2">{player.team.name}</p>
        </div>
        <ScoreDial player={player} />
      </div>
      <p className="flex min-w-0 items-center gap-2 text-xs text-ink-2">
        <PositionMark group={player.position_group} />
        <span className="truncate">{player.cluster_label ?? player.position}</span>
      </p>
      <dl className="mt-auto grid grid-cols-3 gap-2 border-t border-line pt-3">
        {figures.map(([label, value]) => (
          <div key={label} className="flex flex-col">
            <dt className="text-xs text-ink-3">{label}</dt>
            <dd className="order-first tnum font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      {(highlight || action) && (
        <div className="flex items-end justify-between gap-3 text-xs text-ink-2">
          {action && <span className="relative z-10">{action}</span>}
          {highlight && (
            <span className="min-w-0 text-right">
              <span className="block tnum text-sm font-semibold text-accent">{highlight.value}</span>
              {highlight.label}
            </span>
          )}
        </div>
      )}
    </article>
  )
}
