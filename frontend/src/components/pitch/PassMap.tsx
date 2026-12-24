import type { PassNetwork } from '@/types/api'
import { mirror, shortName, toPitch } from './geometry'
import { PitchStage, type Mark } from './PitchStage'

type Side = 'home' | 'away'
const COLOR: Record<Side, string> = { home: 'var(--color-home)', away: 'var(--color-away)' }

function NodeLabel({ x, y, r, name }: { x: number; y: number; r: number; name: string }) {
  return (
    <text
      x={x}
      y={y + r + 2.7}
      textAnchor="middle"
      fontSize="2.5"
      fontWeight="600"
      fill="var(--color-ink)"
      stroke="var(--color-pitch)"
      strokeWidth="0.7"
      paintOrder="stroke"
    >
      {shortName(name)}
    </text>
  )
}

const nodeRadius = (passes: number, most: number) => 1.5 + 1.9 * Math.sqrt(passes / Math.max(1, most))

/** Who passes to whom. Dot area is passes made, line width is passes between the pair, both ways. */
export function PassNetworkMap({
  network,
  side,
  label,
  minimum,
}: {
  network: PassNetwork
  side: Side
  label: string
  minimum: number
}) {
  const nodes = new Map(network.nodes.map((node) => [node.player_id, { ...node, ...toPitch(node) }]))
  const most = Math.max(...network.nodes.map((node) => node.passes), 1)
  const pairs = new Map<string, { a: number; b: number; count: number }>()
  for (const edge of network.edges) {
    if (!nodes.has(edge.source) || !nodes.has(edge.target)) continue
    const [a, b] = edge.source < edge.target ? [edge.source, edge.target] : [edge.target, edge.source]
    const pair = pairs.get(`${a}-${b}`)
    if (pair) pair.count += edge.count
    else pairs.set(`${a}-${b}`, { a, b, count: edge.count })
  }
  const links = [...pairs.values()].filter((pair) => pair.count >= minimum).sort((x, y) => x.count - y.count)
  const strongest = Math.max(...links.map((link) => link.count), 1)

  const marks: Mark[] = [...nodes.values()].map((node) => {
    const partners = [...pairs.values()]
      .filter((pair) => pair.a === node.player_id || pair.b === node.player_id)
      .sort((x, y) => y.count - x.count)
      .slice(0, 3)
      .map((pair) => ({ name: nodes.get(pair.a === node.player_id ? pair.b : pair.a)!.name, count: pair.count }))
    const r = nodeRadius(node.passes, most)
    return {
      id: node.player_id,
      x: node.x,
      y: node.y,
      label: `${node.name}, ${node.passes} passes. Most with ${partners.map((p) => `${p.name} ${p.count}`).join(', ')}`,
      tip: (
        <>
          <p className="text-sm font-semibold">{node.name}</p>
          <p className="tnum text-ink-2">{node.passes} passes</p>
          {partners.map((partner) => (
            <p key={partner.name} className="tnum">
              {partner.count} with {partner.name}
            </p>
          ))}
        </>
      ),
      draw: (active) => (
        <>
          <circle cx={node.x} cy={node.y} r={r + 1} fill="transparent" />
          <circle cx={node.x} cy={node.y} r={r} fill={COLOR[side]} stroke="var(--color-pitch)" strokeWidth="0.5" />
          {active && <circle cx={node.x} cy={node.y} r={r + 0.9} fill="none" stroke="var(--color-flag)" strokeWidth="0.55" />}
        </>
      ),
    }
  })

  return (
    <PitchStage
      label={label}
      marks={marks}
      directions={{ right: 'Attacking' }}
      under={links.map((link) => {
        const from = nodes.get(link.a)!
        const to = nodes.get(link.b)!
        return (
          <line
            key={`${link.a}-${link.b}`}
            x1={from.x}
            y1={from.y}
            x2={to.x}
            y2={to.y}
            stroke={COLOR[side]}
            strokeWidth={0.25 + 1.75 * (link.count / strongest)}
            strokeOpacity={0.25 + 0.5 * (link.count / strongest)}
            strokeLinecap="round"
          />
        )
      })}
      over={[...nodes.values()].map((node) => (
        <NodeLabel key={node.player_id} x={node.x} y={node.y} r={nodeRadius(node.passes, most)} name={node.name} />
      ))}
    />
  )
}

/** Both teams on one pitch at their average passing position. The away side attacks to the left. */
export function AveragePositionsMap({
  home,
  away,
  homeName,
  awayName,
}: {
  home: PassNetwork | null
  away: PassNetwork | null
  homeName: string
  awayName: string
}) {
  const entries = (['home', 'away'] as const).flatMap((side) =>
    ((side === 'home' ? home : away)?.nodes ?? []).map((node) => ({
      side,
      node,
      point: toPitch(side === 'home' ? node : mirror(node)),
    })),
  )
  const marks: Mark[] = entries.map(({ side, node, point }) => ({
    id: `${side}-${node.player_id}`,
    ...point,
    label: `${node.name}, ${side === 'home' ? homeName : awayName}, average position`,
    tip: (
      <>
        <p className="text-sm font-semibold">{node.name}</p>
        <p className="text-ink-2">{side === 'home' ? homeName : awayName}</p>
      </>
    ),
    draw: (active) => (
      <g transform={`translate(${point.x} ${point.y})`}>
        {side === 'home' ? (
          <circle r="1.9" fill={COLOR.home} stroke="var(--color-pitch)" strokeWidth="0.4" />
        ) : (
          <rect x="-1.7" y="-1.7" width="3.4" height="3.4" fill={COLOR.away} stroke="var(--color-pitch)" strokeWidth="0.4" />
        )}
        {active && <circle r="3" fill="none" stroke="var(--color-flag)" strokeWidth="0.55" />}
      </g>
    ),
  }))
  return (
    <PitchStage
      label={`Average positions of ${homeName} and ${awayName}`}
      marks={marks}
      directions={{ left: `${awayName} attack`, right: `${homeName} attack` }}
      over={entries.map(({ side, node, point }) => (
        <NodeLabel key={`${side}-${node.player_id}`} x={point.x} y={point.y} r={1.9} name={node.name} />
      ))}
    />
  )
}
