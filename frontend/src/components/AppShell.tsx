import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  Activity,
  ArrowLeftRight,
  BarChart3,
  Database,
  LayoutDashboard,
  LogOut,
  Repeat,
  ShieldCheck,
  Target,
  TrendingUp,
  Upload,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

const NAV_ITEMS = [
  { to: '/overview', label: 'Overview', icon: LayoutDashboard },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/forecasting', label: 'Forecasting Lab', icon: TrendingUp },
  { to: '/recurring', label: 'Recurring', icon: Repeat },
  { to: '/planning', label: 'Planning & What-If', icon: Target },
  { to: '/settings/data', label: 'Data & Privacy', icon: Database },
]

const ROUTE_TITLES: Record<string, string> = {
  '/overview': 'Overview',
  '/transactions': 'Transactions',
  '/analytics': 'Analytics',
  '/forecasting': 'Forecasting Lab',
  '/recurring': 'Recurring Commitments',
  '/planning': 'Planning & Simulator',
  '/settings/data': 'Data & Privacy',
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout, switchDataMode } = useAuth()
  const location = useLocation()
  const [switchingMode, setSwitchingMode] = useState(false)

  const pageTitle = ROUTE_TITLES[location.pathname] ?? 'Workspace'
  const isDemo = user?.active_data_mode === 'demo'

  useEffect(() => {
    document.title = `${pageTitle} | FinSight`
  }, [pageTitle])

  async function handleToggleMode() {
    if (!user || switchingMode) return
    setSwitchingMode(true)
    try {
      await switchDataMode(isDemo ? 'real' : 'demo')
    } finally {
      setSwitchingMode(false)
    }
  }

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      <a
        href="#main-content"
        className="visually-hidden focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-emerald-500 focus:px-4 focus:py-2 focus:font-semibold focus:text-slate-950"
      >
        Skip to main content
      </a>

      {/* Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/80 bg-slate-900/60 lg:flex">
        <div className="flex items-center gap-3 border-b border-slate-800/80 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30">
            <Activity className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <span className="block text-base font-semibold tracking-tight text-slate-50">
              FinSight
            </span>
            <span className="block text-[11px] font-medium tracking-wider text-slate-400 uppercase">
              Finance Intelligence
            </span>
          </div>
        </div>

        <nav aria-label="Primary" className="flex-1 space-y-1 px-3 py-4">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                [
                  'flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition',
                  isActive
                    ? 'bg-emerald-500/12 text-emerald-300 ring-1 ring-emerald-500/25'
                    : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100',
                ].join(' ')
              }
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800/80 p-4">
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
            <div className="flex items-center gap-2 text-xs font-medium text-emerald-400">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              <span>Local-First Privacy</span>
            </div>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              Zero banking credentials stored. Calculations run deterministically on isolated data.
            </p>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-slate-950/85 px-4 py-3.5 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3">
            <span className="text-sm font-semibold text-slate-100 lg:hidden">FinSight</span>
            <span className="text-xs text-slate-500 lg:hidden">/</span>
            <span className="text-sm font-medium text-slate-300">{pageTitle}</span>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={handleToggleMode}
              disabled={switchingMode}
              aria-pressed={isDemo}
              className={[
                'inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition',
                isDemo
                  ? 'border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/20'
                  : 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/15',
              ].join(' ')}
            >
              <span
                className={[
                  'h-2 w-2 rounded-full',
                  isDemo ? 'bg-amber-400' : 'bg-emerald-400',
                ].join(' ')}
                aria-hidden="true"
              />
              <span>{isDemo ? 'Demo Workspace' : 'Live Workspace'}</span>
            </button>

            <NavLink
              to="/transactions"
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Upload CSV</span>
            </NavLink>

            <div className="hidden items-center gap-2 border-l border-slate-800 pl-3 sm:flex">
              <span className="text-xs font-medium text-slate-300">{user?.full_name}</span>
              <button
                type="button"
                onClick={() => void logout()}
                aria-label="Sign out"
                className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </div>
        </header>

        {/* Mobile navigation bar */}
        <nav
          aria-label="Mobile"
          className="flex gap-1 overflow-x-auto border-b border-slate-800/80 bg-slate-900/50 px-3 py-2 lg:hidden"
        >
          {NAV_ITEMS.map(({ to, label }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                [
                  'shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition',
                  isActive
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'text-slate-400 hover:text-slate-200',
                ].join(' ')
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>

        <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  )
}
