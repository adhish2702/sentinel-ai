import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { useSession } from '@/app/auth'
import { Icon, type IconName } from '@/app/icons'
import { q } from '@/api/queries'
import { Section } from '@/components/ui/Page'
import { fmtAgo } from '@/lib/format'
import { readRecent, type RecentKind } from '@/lib/recent'

const ICON: Record<RecentKind | 'video' | 'question', IconName> = {
  match: 'matches',
  player: 'players',
  report: 'report',
  prediction: 'predict',
  video: 'video',
  question: 'analyst',
}
const START: { icon: IconName; to: string; title: string; note: string }[] = [
  { icon: 'matches', to: '/matches?events=1', title: 'Analyse a match', note: 'Shot maps, pass networks and a written summary' },
  { icon: 'players', to: '/players', title: 'Open a player profile', note: 'Percentiles, strengths and a scouting report' },
  { icon: 'video', to: '/video', title: 'Analyse a video', note: 'Find and follow the players in your footage' },
]

/** Your matches, players and reports on this device, together with your videos and questions on the server. */
export function Activity({ wide }: { wide?: boolean }) {
  const { user } = useSession()
  const [local] = useState(() => readRecent(user?.id))
  const videos = useQuery(q.videos())
  const chats = useQuery(q.chatSessions())
  const items = [
    ...local.map((item) => ({ ...item, icon: ICON[item.kind] })),
    ...(videos.data ?? []).map(({ job }) => ({ icon: ICON.video, to: `/video/${job.id}`, title: job.title, note: 'Video analysis', at: job.created_at })),
    ...(chats.data ?? []).map((chat) => ({ icon: ICON.question, to: `/analyst/${chat.id}`, title: chat.title, note: 'Conversation with the analyst', at: chat.created_at })),
  ]
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
    .slice(0, 8)
  return (
    <Section title="Recent activity" note="Matches, players and reports you opened on this device, your videos and your questions.">
      <ul className={wide ? '-mx-2 grid gap-x-6 sm:grid-cols-2' : '-mx-2'}>
        {[...items, ...(items.length < 5 ? START : [])].map((item) => (
          <li key={`${item.icon}-${item.to}`}>
            <Link to={item.to} className="flex items-center gap-3 rounded-md p-2 transition-colors hover:bg-raise">
              <span className="grid size-8 shrink-0 place-items-center rounded-md bg-raise text-ink-2">
                <Icon name={item.icon} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{item.title}</span>
                <span className="block truncate text-xs text-ink-2">{item.note}</span>
              </span>
              {'at' in item && <span className="shrink-0 text-xs text-ink-3">{fmtAgo(item.at as string)}</span>}
            </Link>
          </li>
        ))}
      </ul>
    </Section>
  )
}
