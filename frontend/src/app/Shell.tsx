import { useEffect, useState } from 'react'
import { NavLink, Outlet, ScrollRestoration, useNavigation } from 'react-router'
import { cx } from '@/lib/cx'
import { useSession } from './auth'
import { Icon, Wordmark, type IconName } from './icons'
import { useApplyPreferences } from './preferences'

interface Item {
  to: string
  label: string
  icon: IconName
}
const NAV: { group: string; items: Item[] }[] = [
  {
    group: 'Matches',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: 'dashboard' },
      { to: '/matches', label: 'Match analysis', icon: 'matches' },
      { to: '/predict', label: 'Match prediction', icon: 'predict' },
      { to: '/video', label: 'Video analysis', icon: 'video' },
    ],
  },
  {
    group: 'Players',
    items: [
      { to: '/players', label: 'Players', icon: 'players' },
      { to: '/compare', label: 'Compare', icon: 'compare' },
      { to: '/scouting', label: 'Scouting', icon: 'scouting' },
      { to: '/analyst', label: 'AI analyst', icon: 'analyst' },
    ],
  },
  {
    group: 'Models and data',
    items: [
      { to: '/explainability', label: 'Explainability', icon: 'explain' },
      { to: '/outliers', label: 'Outliers', icon: 'outliers' },
      { to: '/models', label: 'Models', icon: 'models' },
      { to: '/monitoring', label: 'Monitoring', icon: 'monitoring' },
      { to: '/datasets', label: 'Datasets', icon: 'datasets' },
    ],
  },
]

const COLLAPSE_KEY = 'sentinel.nav'

function NavItem({ item, collapsed, onNavigate }: { item: Item; collapsed: boolean; onNavigate?: () => void }) {
  return (
    <li>
      <NavLink
        to={item.to}
        onClick={onNavigate}
        title={collapsed ? item.label : undefined}
        className={({ isActive }) =>
          cx(
            'relative flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium lg:h-8.5',
            collapsed && 'justify-center px-0',
            isActive
              ? 'bg-raise text-ink before:absolute before:top-2 before:bottom-2 before:left-0 before:w-[3px] before:rounded-full before:bg-flag'
              : 'text-ink-2 hover:bg-raise/60 hover:text-ink',
          )
        }
      >
        <Icon name={item.icon} className="size-4 shrink-0" />
        <span className={collapsed ? 'sr-only' : undefined}>{item.label}</span>
      </NavLink>
    </li>
  )
}

function Navigation({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const { user, signOut } = useSession()
  return (
    <>
      <nav aria-label="Main" className="flex-1 overflow-y-auto px-2 pb-4">
        {NAV.map(({ group, items }) => (
          <div key={group} className="mt-5 first:mt-1">
            <p className={cx('mb-1 px-3 text-xs text-ink-3', collapsed && 'sr-only')}>{group}</p>
            {collapsed && <div aria-hidden="true" className="mx-3 mb-2 border-t border-line" />}
            <ul className="space-y-0.5">
              {items.map((item) => (
                <NavItem key={item.to} item={item} collapsed={collapsed} onNavigate={onNavigate} />
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="border-t border-line px-2 py-2">
        <ul>
          <NavItem
            item={{ to: '/settings', label: 'Settings', icon: 'settings' }}
            collapsed={collapsed}
            onNavigate={onNavigate}
          />
        </ul>
        {!collapsed && user && (
          <div className="mt-1 flex items-center justify-between gap-3 px-3 py-1.5 text-xs">
            <span className="min-w-0">
              <span className="block truncate text-ink">{user.display_name}</span>
              <span className="text-ink-3">{user.role === 'admin' ? 'Administrator' : 'Analyst'}</span>
            </span>
            <button type="button" onClick={signOut} className="shrink-0 py-1 link">
              Sign out
            </button>
          </div>
        )}
      </div>
    </>
  )
}

export default function Shell() {
  useApplyPreferences()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === 'collapsed')
  const [drawer, setDrawer] = useState(false)
  const loading = useNavigation().state === 'loading'

  useEffect(() => localStorage.setItem(COLLAPSE_KEY, collapsed ? 'collapsed' : 'open'), [collapsed])
  useEffect(() => {
    if (!drawer) return
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setDrawer(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [drawer])

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-flag focus:px-3 focus:py-2 focus:text-night"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-40 flex h-13 items-center justify-between border-b border-line bg-night px-4 lg:hidden">
        <NavLink to="/dashboard" aria-label="Sentinel AI, dashboard">
          <Wordmark />
        </NavLink>
        <button
          type="button"
          onClick={() => setDrawer(true)}
          aria-expanded={drawer}
          aria-controls="drawer"
          className="-mr-2 inline-flex h-11 items-center gap-2 px-2 text-sm font-medium"
        >
          <Icon name="menu" /> Menu
        </button>
      </header>

      {drawer && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            aria-label="Close menu"
            tabIndex={-1}
            className="absolute inset-0 bg-black/60"
            onClick={() => setDrawer(false)}
          />
          <div
            id="drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Menu"
            className="absolute inset-y-0 right-0 flex w-72 max-w-[85vw] flex-col border-l border-line bg-sheet"
          >
            <div className="flex h-13 items-center justify-end px-3">
              {/* eslint-disable-next-line jsx-a11y/no-autofocus -- moves focus into the dialog that just opened */}
              <button type="button" autoFocus aria-label="Close menu" onClick={() => setDrawer(false)} className="p-3">
                <Icon name="close" />
              </button>
            </div>
            <Navigation collapsed={false} onNavigate={() => setDrawer(false)} />
          </div>
        </div>
      )}

      <aside
        className={cx(
          'sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-sheet lg:flex',
          collapsed ? 'w-15' : 'w-56',
        )}
      >
        <div className={cx('flex h-15 items-center', collapsed ? 'justify-center' : 'justify-between pr-2 pl-5')}>
          {!collapsed && (
            <NavLink to="/dashboard" aria-label="Sentinel AI, dashboard">
              <Wordmark />
            </NavLink>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}
            className="rounded-md p-2.5 text-ink-3 hover:bg-raise hover:text-ink"
          >
            <Icon name="collapse" className={cx('size-3.5', collapsed && 'rotate-180')} />
          </button>
        </div>
        <Navigation collapsed={collapsed} />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <div
          aria-hidden="true"
          className={cx('fixed inset-x-0 top-0 z-50 h-0.5 bg-flag', loading ? 'animate-pulse' : 'hidden')}
        />
        <main id="main" className="min-w-0 flex-1" tabIndex={-1}>
          <Outlet />
        </main>
        <Attribution />
      </div>
      <ScrollRestoration />
    </div>
  )
}

export function Attribution({ className }: { className?: string }) {
  return (
    <footer className={cx('border-t border-line px-4 py-4 text-xs text-ink-3 sm:px-6 lg:px-8', className)}>
      Results: openfootball (public domain). Event data: StatsBomb Open Data, for non-commercial research use. Player and
      shot data cover the 2015/16 season.
    </footer>
  )
}
