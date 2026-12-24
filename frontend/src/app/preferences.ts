import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { q } from '@/api/queries'
import { latestCompleteSeason } from '@/lib/season'
import { useSession } from './auth'

export type Density = 'comfortable' | 'compact'

export interface Preferences {
  default_competition_id: number | null
  reduced_motion: boolean
  table_density: Density
}

export function readPreferences(raw: Record<string, unknown> | undefined): Preferences {
  return {
    default_competition_id: typeof raw?.default_competition_id === 'number' ? raw.default_competition_id : null,
    reduced_motion: raw?.reduced_motion === true,
    table_density: raw?.table_density === 'compact' ? 'compact' : 'comfortable',
  }
}

export function usePreferences(): Preferences {
  return readPreferences(useSession().user?.preferences)
}

/** Applies density and motion to the whole document, where the stylesheet picks them up. */
export function useApplyPreferences() {
  const { table_density, reduced_motion } = usePreferences()
  useEffect(() => {
    const root = document.documentElement
    root.dataset.density = table_density
    root.dataset.motion = reduced_motion ? 'reduce' : 'system'
  }, [table_density, reduced_motion])
}

/** Reference data plus the scope a page opens on when the URL does not name one. */
export function useReference() {
  const { data: filters, ...rest } = useQuery(q.filters())
  const preferences = usePreferences()
  return {
    ...rest,
    filters,
    defaultCompetition: preferences.default_competition_id ?? undefined,
    defaultSeason: filters && latestCompleteSeason(filters.seasons, filters.data_through),
    eventSeason: filters?.event_seasons[0],
  }
}
