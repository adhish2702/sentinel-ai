import { Link, useLocation } from 'react-router'
import { cx } from '@/lib/cx'
import { Icon, type IconName } from './icons'
import { isActive, NAV } from './nav'

/** The areas people open on the way. Everything else is one tap further, in the full menu. */
const SHORT: Record<string, string> = { '/dashboard': 'Overview', '/matches': 'Matches', '/players': 'Players', '/analyst': 'Analyst' }
const TABS = NAV.flat().filter((entry) => entry.to in SHORT)

function Face({ icon, label, active }: { icon: IconName; label: string; active: boolean }) {
  return (
    <>
      <span className={cx('grid h-7 w-14 place-items-center rounded-full transition-colors duration-200', active && 'bg-accent/14 text-accent')}>
        <Icon name={icon} className="size-5" />
      </span>
      {label}
    </>
  )
}

const TAB = 'flex h-full w-full flex-col items-center justify-center gap-0.5 text-xs font-medium -outline-offset-2'

/** Navigation at the thumb, on phones only. `.tabbar` in index.css reserves its height for the page. */
export function TabBar({ open, onMore }: { open: boolean; onMore: () => void }) {
  const { pathname } = useLocation()
  const current = TABS.find((entry) => isActive(entry, pathname))
  return (
    <nav aria-label="Main areas" className="tabbar fixed inset-x-0 bottom-0 z-40 border-t border-line bg-deck md:hidden">
      <ul className="mx-auto grid h-full max-w-lg grid-cols-5">
        {TABS.map((entry) => (
          <li key={entry.to}>
            <Link to={entry.to} aria-current={entry === current ? 'page' : undefined} className={cx(TAB, entry === current ? 'text-ink' : 'text-ink-2')}>
              <Face icon={entry.icon} label={SHORT[entry.to]!} active={entry === current} />
            </Link>
          </li>
        ))}
        <li>
          <button type="button" onClick={onMore} aria-haspopup="dialog" aria-expanded={open} className={cx(TAB, current ? 'text-ink-2' : 'text-ink')}>
            <Face icon="menu" label="More" active={!current} />
          </button>
        </li>
      </ul>
    </nav>
  )
}
