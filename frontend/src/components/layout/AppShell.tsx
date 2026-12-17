import { motion } from 'framer-motion'
import {
  BarChart3, Briefcase, CalendarClock, LayoutDashboard, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen,
  PlusCircle, Send, Settings, Sparkles, Sun, type LucideIcon,
} from 'lucide-react'
import { useEffect } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useOverview } from '@/api/hooks'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { useAppDispatch, useAppSelector } from '@/store'
import { setMobileNav, toggleSidebar } from '@/store/uiSlice'
import clsx from 'clsx'

interface NavEntry {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
}

const GROUPS: { title: string; items: NavEntry[] }[] = [
  {
    title: 'Work',
    items: [
      { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
      { to: '/jobs', label: 'Job Finder', icon: Briefcase },
      { to: '/add-job', label: 'Add Job', icon: PlusCircle },
      { to: '/ai-content', label: 'AI Content', icon: Sparkles },
      { to: '/queue', label: 'Post Queue', icon: CalendarClock },
    ],
  },
  {
    title: 'Results',
    items: [
      { to: '/published', label: 'Published', icon: Send },
      { to: '/analytics', label: 'Analytics', icon: BarChart3 },
    ],
  },
  { title: 'System', items: [{ to: '/settings', label: 'Settings', icon: Settings }] },
]

export function AppShell() {
  const dispatch = useAppDispatch()
  const collapsed = useAppSelector((s) => s.ui.sidebarCollapsed)
  const mobileOpen = useAppSelector((s) => s.ui.mobileNavOpen)
  const { resolved, toggle } = useTheme()
  const { passwordRequired, logout } = useAuth()
  const location = useLocation()
  const { data: overview } = useOverview()

  useEffect(() => {
    dispatch(setMobileNav(false))
  }, [location.pathname, dispatch])

  useEffect(() => {
    if (!mobileOpen) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && dispatch(setMobileNav(false))
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [mobileOpen, dispatch])

  const attention = overview ? overview.counts.pending_approval + overview.counts.failed : 0
  const badgeFor = (to: string) => (to === '/queue' && attention > 0 ? attention : 0)

  return (
    <div className={clsx('app', collapsed && 'collapsed')}>
      <a href="#main" className="sr-only">Skip to content</a>
      <div className={clsx('scrim', mobileOpen && 'open')} onClick={() => dispatch(setMobileNav(false))} aria-hidden />

      <aside className={clsx('sidebar', mobileOpen && 'open')} aria-label="Main navigation">
        <div className="brand">
          <span className="brand-mark"><CalendarClock size={20} aria-hidden /></span>
          <span className="brand-text">Job Scheduler</span>
        </div>

        <nav aria-label="Pages">
          {GROUPS.map((group) => (
            <div key={group.title}>
              <div className="nav-group">{group.title}</div>
              {group.items.map(({ to, label, icon: Icon, end }) => (
                <NavLink key={to} to={to} end={end} className={({ isActive }) => clsx('nav-item', isActive && 'active')} title={collapsed ? label : undefined}>
                  {({ isActive }) => (
                    <>
                      {isActive ? <motion.span layoutId="nav-active" className="nav-active-bg" transition={{ type: 'spring', stiffness: 500, damping: 40 }} /> : null}
                      <Icon size={20} aria-hidden />
                      <span className="nav-label">{label}</span>
                      {badgeFor(to) ? <span className="nav-count" aria-label={`${badgeFor(to)} need attention`}>{badgeFor(to)}</span> : null}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <button type="button" className="nav-item" onClick={toggle} title={collapsed ? (resolved === 'dark' ? 'Light mode' : 'Dark mode') : undefined} style={{ background: 'none', border: 0, cursor: 'pointer', font: 'inherit' }}>
            {resolved === 'dark' ? <Sun size={20} aria-hidden /> : <Moon size={20} aria-hidden />}
            <span className="nav-label">{resolved === 'dark' ? 'Light mode' : 'Dark mode'}</span>
          </button>
          {passwordRequired ? (
            <button type="button" className="nav-item" onClick={logout} title={collapsed ? 'Sign out' : undefined} style={{ background: 'none', border: 0, cursor: 'pointer', font: 'inherit' }}>
              <LogOut size={20} aria-hidden />
              <span className="nav-label">Sign out</span>
            </button>
          ) : null}
          <button type="button" className="nav-item hide-mobile" onClick={() => dispatch(toggleSidebar())} aria-pressed={collapsed} title={collapsed ? 'Expand menu' : undefined} style={{ background: 'none', border: 0, cursor: 'pointer', font: 'inherit' }}>
            {collapsed ? <PanelLeftOpen size={20} aria-hidden /> : <PanelLeftClose size={20} aria-hidden />}
            <span className="nav-label">Collapse menu</span>
          </button>
        </div>
      </aside>

      <div className="main">
        <div className="topbar">
          <Button variant="ghost" icon={Menu} aria-label="Open menu" aria-expanded={mobileOpen} onClick={() => dispatch(setMobileNav(true))} />
          <strong>Job Scheduler</strong>
        </div>
        <main id="main" className="page" tabIndex={-1}>
          <motion.div key={location.pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18, ease: 'easeOut' }}>
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  )
}
