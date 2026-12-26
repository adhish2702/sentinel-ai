import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, ScrollRestoration, useLocation, useNavigation } from 'react-router'
import { q } from '@/api/queries'
import { Popover } from '@/components/ui/Popover'
import { Monogram } from '@/components/ui/Stat'
import { cx } from '@/lib/cx'
import { fmtDate } from '@/lib/format'
import { useSession } from './auth'
import { Icon, Wordmark, type IconName } from './icons'
import { isActive, NAV, type NavEntry } from './nav'
import { Notifications } from './Notifications'
import { useApplyPreferences } from './preferences'
import { SearchDialog } from './Search'
import { TabBar } from './TabBar'

const COLLAPSE_KEY = 'sentinel.nav'

function NavItem({ entry, collapsed }: { entry: NavEntry; collapsed: boolean }) {
  const active = isActive(entry, useLocation().pathname)
  return (
    <li>
      <Link
        to={entry.to}
        title={collapsed ? entry.label : undefined}
        aria-current={active ? 'page' : undefined}
        className={cx(
          'group relative flex h-10 items-center gap-3 overflow-hidden rounded-md px-3 text-sm font-medium whitespace-nowrap transition-colors -outline-offset-2',
          active ? 'bg-accent/10 text-ink' : 'text-ink-2 hover:bg-raise hover:text-ink',
        )}
      >
        <span
          aria-hidden="true"
          className={cx('absolute top-2.5 bottom-2.5 left-0 w-[3px] rounded-r-full bg-accent transition-transform duration-200', !active && 'scale-y-0')}
        />
        <Icon name={entry.icon} className={cx('size-4.5 shrink-0 transition-colors', active ? 'text-accent' : 'group-hover:text-ink')} />
        <span className={cx('transition-opacity duration-150', collapsed && 'opacity-0')}>{entry.label}</span>
      </Link>
    </li>
  )
}

function Navigation({ collapsed = false }: { collapsed?: boolean }) {
  const { data: filters } = useQuery(q.filters())
  return (
    <>
      <nav aria-label="Main" className="flex-1 overflow-x-hidden overflow-y-auto px-3 pb-4 [scrollbar-width:thin]">
        {NAV.map((entries) => (
          <ul key={entries[0]!.to} className="space-y-0.5 border-line py-2.5 not-first:border-t first:pt-1">
            {entries.map((entry) => (
              <NavItem key={entry.to} entry={entry} collapsed={collapsed} />
            ))}
          </ul>
        ))}
      </nav>
      <p
        className={cx(
          'border-t border-line px-6 py-3.5 text-xs whitespace-nowrap text-ink-3 transition-opacity duration-150',
          collapsed && 'invisible opacity-0',
        )}
      >
        {filters ? `Results to ${fmtDate(filters.data_through)}` : 'Loading the data status'}
      </p>
    </>
  )
}

/** The same navigation on a small screen: a native dialog, so focus and Escape are taken care of. It comes from
    the side where the menu button is, and on a phone from the tab bar at the bottom. */
function Drawer({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    if (dialog && !dialog.open) dialog.showModal?.()
    return () => dialog?.close?.()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label="Menu"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      // The backdrop belongs to the dialog itself, so a click on it lands here.
      onPointerDown={(event) => {
        const box = event.currentTarget.getBoundingClientRect()
        if (event.target === event.currentTarget && (event.clientX > box.right || event.clientY < box.top)) onClose()
      }}
      className="drawer m-0 border-0 border-line bg-deck p-0 text-ink max-md:mt-auto max-md:max-h-[86dvh] max-md:w-full max-md:max-w-none max-md:rounded-t-lg max-md:border-t max-md:pb-(--inset-bottom) md:h-dvh md:max-h-none md:w-72 md:border-r lg:hidden"
    >
      <div className="flex h-full max-h-[inherit] flex-col md:pt-(--inset-top)">
        <div className="flex h-16 shrink-0 items-center justify-between pr-3 pl-5">
          <Wordmark />
          <button type="button" aria-label="Close menu" onClick={onClose} className="grid size-10 place-items-center rounded-md text-ink-2 hover:bg-raise hover:text-ink">
            <Icon name="close" />
          </button>
        </div>
        <Navigation />
      </div>
    </dialog>
  )
}

const QUICK: { to: string; label: string; icon: IconName }[] = [
  { to: '/predict', label: 'Predict a match', icon: 'predict' },
  { to: '/compare', label: 'Compare players', icon: 'compare' },
  { to: '/video', label: 'Analyse a video', icon: 'video' },
  { to: '/analyst', label: 'Ask the analyst', icon: 'analyst' },
]

const ROW = 'flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left text-sm transition-colors hover:bg-edge/45'
const TOOL = 'grid size-10 place-items-center rounded-md text-ink-2 transition-colors hover:bg-raise hover:text-ink'

function QuickActions() {
  return (
    <Popover
      label="Start something new"
      triggerClassName="inline-flex h-9.5 items-center gap-2 rounded-md border border-edge bg-raise px-3 text-sm font-semibold transition-colors hover:border-ink-3 max-sm:hidden"
      className="w-56 p-1.5"
      trigger={
        <>
          <Icon name="plus" className="size-3.5 text-accent" /> New
        </>
      }
    >
      <ul>
        {QUICK.map((item) => (
          <li key={item.to}>
            <Link to={item.to} className={ROW}>
              <Icon name={item.icon} className="size-4 text-ink-2" />
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </Popover>
  )
}

function Account() {
  const { user, signOut } = useSession()
  if (!user) return null
  return (
    <Popover
      label="Your account"
      triggerClassName="rounded-full p-1 transition-opacity hover:opacity-85"
      className="w-60 p-1.5"
      trigger={<Monogram name={user.display_name} className="size-8.5 text-xs" />}
    >
      <div className="border-b border-edge/60 px-2.5 pt-1.5 pb-3">
        <p className="truncate text-sm font-semibold">{user.display_name}</p>
        <p className="text-xs text-ink-2">{user.role === 'admin' ? 'Administrator' : 'Analyst'}</p>
      </div>
      <div className="pt-1.5">
        <Link to="/settings" className={ROW}>
          <Icon name="settings" className="size-4 text-ink-2" /> Settings
        </Link>
        <button type="button" onClick={signOut} className={ROW}>
          <Icon name="signout" className="size-4 text-ink-2" /> Sign out
        </button>
      </div>
    </Popover>
  )
}

/** Ctrl K, Command K or a slash outside of a text box open the search. */
function useSearchKey(open: () => void) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement && (event.target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName))
      const combination = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k'
      if (!combination && (event.key !== '/' || typing || event.ctrlKey || event.metaKey || event.altKey)) return
      event.preventDefault()
      open()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])
}

export default function Shell() {
  useApplyPreferences()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === 'collapsed')
  const [drawer, setDrawer] = useState(false)
  const [search, setSearch] = useState(false)
  const loading = useNavigation().state === 'loading'
  const { pathname } = useLocation()
  const [place, setPlace] = useState(pathname)
  if (place !== pathname) {
    setPlace(pathname)
    setDrawer(false)
  }

  useEffect(() => localStorage.setItem(COLLAPSE_KEY, collapsed ? 'collapsed' : 'open'), [collapsed])
  useSearchKey(() => setSearch(true))

  return (
    <div className="flex min-h-dvh">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-accent focus:px-3 focus:py-2 focus:text-night"
      >
        Skip to content
      </a>
      {/* Floodlight from the far corner: the only decoration behind the panels. */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{ background: 'radial-gradient(70rem 34rem at 88% -14%, rgb(56 198 232 / 0.075), transparent 70%)' }}
      />

      <aside
        className={cx(
          'sticky top-0 z-30 hidden h-dvh shrink-0 flex-col overflow-hidden border-r border-line bg-deck transition-[width] duration-250 ease-out lg:flex',
          collapsed ? 'w-[4.25rem]' : 'w-64',
        )}
      >
        <Link to="/dashboard" aria-label="Sentinel AI, overview" className="flex h-16 shrink-0 items-center overflow-hidden px-5 -outline-offset-4">
          <Wordmark compact={collapsed} />
        </Link>
        <Navigation collapsed={collapsed} />
      </aside>

      <div className="relative flex min-w-0 flex-1 flex-col pb-(--tabs)">
        <header className="sticky top-0 z-40 flex h-[calc(4rem+var(--inset-top))] items-center pt-(--inset-top) gap-2 border-b border-line bg-night/88 px-3 backdrop-blur-md sm:gap-3 sm:px-5 lg:px-6">
          <button type="button" onClick={() => setDrawer(true)} aria-label="Open menu" aria-expanded={drawer} className={cx(TOOL, 'max-md:hidden lg:hidden')}>
            <Icon name="menu" className="size-5" />
          </button>
          <Link to="/dashboard" aria-label="Sentinel AI, overview" className="flex max-md:pl-1.5 lg:hidden">
            <Wordmark compact />
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}
            aria-expanded={!collapsed}
            title={collapsed ? 'Expand navigation' : 'Collapse navigation'}
            className={cx(TOOL, 'max-lg:hidden')}
          >
            <Icon name="sidebar" className="size-4.5" />
          </button>
          <button
            type="button"
            onClick={() => setSearch(true)}
            aria-label="Search players, teams and pages"
            className="flex h-10 min-w-0 items-center gap-3 rounded-md text-sm text-ink-3 transition-colors hover:text-ink-2 max-sm:ml-auto max-sm:size-10 max-sm:justify-center max-sm:text-ink-2 sm:w-full sm:max-w-md sm:border sm:border-line sm:bg-deck sm:px-3.5 sm:hover:border-edge"
          >
            <Icon name="search" className="size-4.5 shrink-0" />
            <span className="truncate max-sm:hidden">Search players, teams and pages</span>
            <kbd className="ml-auto shrink-0 rounded-sm border border-edge px-1.5 py-0.5 font-sans text-xs text-ink-3 max-md:hidden">Ctrl K</kbd>
          </button>
          <div className="flex shrink-0 items-center gap-1 sm:ml-auto sm:gap-2">
            <QuickActions />
            <Notifications />
            <Account />
          </div>
          <div aria-hidden="true" className={cx('absolute inset-x-0 -bottom-px h-0.5 origin-left bg-accent transition-[scale,opacity] duration-500', loading ? 'scale-x-90 opacity-100' : 'scale-x-0 opacity-0')} />
        </header>
        <main id="main" className="relative min-w-0 flex-1" tabIndex={-1}>
          <Outlet />
        </main>
        <Attribution />
      </div>
      <TabBar open={drawer} onMore={() => setDrawer(true)} />
      {drawer && <Drawer onClose={() => setDrawer(false)} />}
      {search && <SearchDialog onClose={() => setSearch(false)} />}
      <ScrollRestoration />
    </div>
  )
}

export function Attribution({ className }: { className?: string }) {
  return (
    <footer className={cx('relative border-t border-line px-4 py-4 text-xs text-ink-3 sm:px-6 lg:px-8', className)}>
      Results: openfootball (public domain). Event data: StatsBomb Open Data, for non-commercial research use. Player and
      shot data cover the 2015/16 season.
    </footer>
  )
}
