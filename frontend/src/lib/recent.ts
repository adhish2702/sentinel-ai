import { useEffect } from 'react'
import { useSession } from '@/app/auth'

export type RecentKind = 'match' | 'player' | 'report' | 'prediction'
export interface RecentItem {
  kind: RecentKind
  to: string
  title: string
  note: string
  at: string
}

const LIMIT = 12
const key = (user?: number | string) => `sentinel.recent.${user ?? 'guest'}`

/** What this person opened on this device. The server keeps no such list, so neither does it pretend to. */
export function readRecent(user?: number | string): RecentItem[] {
  try {
    const items: unknown = JSON.parse(localStorage.getItem(key(user)) ?? '[]')
    return Array.isArray(items) ? (items as RecentItem[]).filter((item) => item?.to && item.title && item.at) : []
  } catch {
    return []
  }
}

export function remember(user: number | string | undefined, item: Omit<RecentItem, 'at'>) {
  const rest = readRecent(user).filter((other) => !(other.to === item.to && other.kind === item.kind))
  localStorage.setItem(key(user), JSON.stringify([{ ...item, at: new Date().toISOString() }, ...rest].slice(0, LIMIT)))
}

/** Remembers a page once its content is there. Pass null while it loads. */
export function useRemember(item: Omit<RecentItem, 'at'> | null) {
  const user = useSession().user?.id
  const { kind, to, title, note } = item ?? {}
  useEffect(() => {
    if (kind && to && title) remember(user, { kind, to, title, note: note ?? '' })
  }, [user, kind, to, title, note])
}
