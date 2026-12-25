import { ChartWithTable } from '@/components/charts/ChartWithTable'
import { shortName } from '@/components/pitch/geometry'
import { Tip } from '@/components/pitch/PitchStage'
import { useRoving } from '@/components/pitch/useRoving'
import { fmtNum } from '@/lib/format'
import { useWidth } from '@/lib/useWidth'
import type { MatchDetail } from '@/types/api'
import { cumulativeXg, stepPath } from './cumulativeXg'

const HEIGHT = 210
const PAD = { top: 22, right: 46, bottom: 24, left: 34 }

/** Cumulative xG of both teams. Focusing a shot here lights it up on the pitch, and the other way round. */
export function XgTimeline({
  match,
  activeId,
  onActive,
}: {
  match: MatchDetail
  activeId: string | null
  onActive: (id: string | null) => void
}) {
  const [ref, width] = useWidth()
  const home = cumulativeXg(match.shots, match.home_team.id)
  const away = cumulativeXg(match.shots, match.away_team.id)
  const all = [
    ...home.map((point) => ({ ...point, side: 'home' as const })),
    ...away.map((point) => ({ ...point, side: 'away' as const })),
  ].sort((a, b) => a.clock - b.clock)
  const roving = useRoving(all.length)
  if (all.length === 0) return null

  const end = Math.max(94, ...all.map((point) => point.clock + 1))
  const top = Math.max(1, Math.ceil(Math.max(home.at(-1)?.total ?? 0, away.at(-1)?.total ?? 0) * 1.08 * 2) / 2)
  const x = (clock: number) => PAD.left + (clock / end) * (width - PAD.left - PAD.right)
  const y = (xg: number) => HEIGHT - PAD.bottom - (xg / top) * (HEIGHT - PAD.top - PAD.bottom)
  const step = top > 3 ? 1 : 0.5
  const ticks = Array.from({ length: Math.floor(top / step) + 1 }, (_, index) => index * step)
  const color = { home: 'var(--color-home)', away: 'var(--color-away)' }
  const shown = all.find((point) => point.shot.id === activeId)
  const finals = [
    { side: 'home' as const, value: home.at(-1)?.total ?? 0 },
    { side: 'away' as const, value: away.at(-1)?.total ?? 0 },
  ]
  // Keep the two end labels apart when the totals are close.
  const gap = y(finals[1]!.value) - y(finals[0]!.value)
  const nudge = Math.abs(gap) < 15 ? (15 - Math.abs(gap)) / 2 : 0
  const homeAbove = gap >= 0

  return (
    <ChartWithTable
      label={`Cumulative expected goals. ${match.home_team.name} finished on ${fmtNum(finals[0]!.value)}, ${match.away_team.name} on ${fmtNum(finals[1]!.value)}.`}
      columns={['Shot', 'Team', 'Minute', 'xG', 'Team total', 'Outcome']}
      rows={all.map((point) => [
        point.shot.player_name,
        point.side === 'home' ? match.home_team.name : match.away_team.name,
        point.shot.minute,
        fmtNum(point.shot.xg),
        fmtNum(point.total),
        point.shot.outcome,
      ])}
      controls={<p className="text-xs text-ink-3">Dots are goals from shots. Own goals carry no xG and are not drawn.</p>}
    >
      <div ref={ref} className="relative">
        <svg width={width} height={HEIGHT} className="block max-w-full" role="group" aria-label="Shots in playing order">
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} stroke="var(--color-line)" />
              <text x={PAD.left - 7} y={y(tick) + 4} textAnchor="end" fontSize="11.5" fill="var(--color-ink-3)">
                {tick.toFixed(1)}
              </text>
            </g>
          ))}
          {[0, 15, 30, 45, 60, 75, 90].map((minute) => (
            <text key={minute} x={x(minute)} y={HEIGHT - 6} textAnchor="middle" fontSize="11.5" fill="var(--color-ink-3)">
              {minute === 0 ? 'Kick-off' : `${minute}'`}
            </text>
          ))}
          <line x1={x(45)} x2={x(45)} y1={PAD.top} y2={HEIGHT - PAD.bottom} stroke="var(--color-edge)" />
          {(['home', 'away'] as const).map((side) => (
            <path
              key={side}
              d={stepPath(side === 'home' ? home : away, end, x, y)}
              fill="none"
              stroke={color[side]}
              strokeWidth="2.25"
              strokeLinejoin="round"
            />
          ))}
          {finals.map(({ side, value }) => (
            <text
              key={side}
              x={width - PAD.right + 6}
              y={y(value) + 4 + (side === 'home' ? (homeAbove ? -nudge : nudge) : homeAbove ? nudge : -nudge)}
              fontSize="13"
              fontWeight="700"
              fill="var(--color-ink)"
            >
              {fmtNum(value)}
            </text>
          ))}
          {all.map((point, index) => {
            const active = point.shot.id === activeId
            const cx = x(point.clock)
            const cy = y(point.total)
            const flipLabel = cx > width - 110
            return (
              <g
                key={point.shot.id}
                data-mark=""
                role="img"
                aria-label={`${point.shot.minute} minutes, ${point.shot.player_name}, ${point.shot.outcome}, ${fmtNum(point.shot.xg)} xG`}
                onMouseEnter={() => onActive(point.shot.id)}
                onMouseLeave={() => onActive(null)}
                onFocus={() => onActive(point.shot.id)}
                onBlur={() => onActive(null)}
                {...roving(index)}
              >
                <circle cx={cx} cy={cy} r="11" fill="transparent" />
                {point.shot.is_goal ? (
                  <>
                    <circle cx={cx} cy={cy} r="5" fill={color[point.side]} stroke="var(--color-ink)" strokeWidth="1.6" />
                    {width > 520 && (
                      <text
                        x={cx + (flipLabel ? -9 : 0)}
                        y={cy - 10}
                        textAnchor={flipLabel ? 'end' : 'middle'}
                        fontSize="11.5"
                        fontWeight="600"
                        fill="var(--color-ink)"
                        stroke="var(--color-sheet)"
                        strokeWidth="3"
                        paintOrder="stroke"
                      >
                        {shortName(point.shot.player_name)}
                      </text>
                    )}
                  </>
                ) : (
                  <circle cx={cx} cy={cy} r="2.2" fill={color[point.side]} />
                )}
                {active && <circle cx={cx} cy={cy} r="8.5" fill="none" stroke="var(--color-accent)" strokeWidth="2" />}
              </g>
            )
          })}
        </svg>
        {shown && (
          <Tip x={x(shown.clock) / width} y={y(shown.total) / HEIGHT}>
            <p className="text-sm font-semibold">
              {shown.shot.player_name} <span className="font-normal text-ink-2">{shown.shot.minute}'</span>
            </p>
            <p className="tnum text-ink-2">
              {shown.shot.outcome}, {fmtNum(shown.shot.xg)} xG, total {fmtNum(shown.total)}
            </p>
          </Tip>
        )}
      </div>
    </ChartWithTable>
  )
}
