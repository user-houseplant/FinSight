import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Landmark,
  Lightbulb,
  PiggyBank,
  Plus,
  RefreshCw,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Wallet,
  X,
} from 'lucide-react'
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { AccountModal } from '../components/AccountModal'
import { AnalyticsControls, type MonthsWindow } from '../components/AnalyticsControls'
import { useAuth } from '../context/AuthContext'
import { apiRequest } from '../lib/api'
import { formatAccountType, formatCompactCurrency, formatCurrency } from '../lib/format'
import type {
  Account,
  AccountListResponse,
  AnalyticsSummary,
  CategoryBreakdownItem,
  ExplainableInsightItem,
  MonthlyCashflowPoint,
  SeedDemoResponse,
} from '../types/api'

function DeltaBadge({ pct, invertGood = false }: { pct: number | null; invertGood?: boolean }) {
  if (pct === null) return null
  const isPositive = pct >= 0
  const isGood = invertGood ? !isPositive : isPositive
  return (
    <span
      className={[
        'inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums',
        isGood ? 'bg-emerald-500/15 text-emerald-300' : 'bg-rose-500/15 text-rose-300',
      ].join(' ')}
    >
      {isPositive ? (
        <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
      ) : (
        <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
      )}
      {Math.abs(pct).toFixed(1)}% MoM
    </span>
  )
}

export function OverviewPage() {
  const { user, refreshUser } = useAuth()
  const queryClient = useQueryClient()
  const [months, setMonths] = useState<MonthsWindow>(6)
  const [accountId, setAccountId] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [editingAccount, setEditingAccount] = useState<Account | null>(null)
  const [seedingDemo, setSeedingDemo] = useState(false)
  const [expandedEvidenceId, setExpandedEvidenceId] = useState<string | null>(null)
  const [refreshingInsights, setRefreshingInsights] = useState(false)

  const accountsQuery = useQuery({
    queryKey: ['accounts', user?.active_data_mode],
    queryFn: () => apiRequest<AccountListResponse>('/accounts'),
  })

  const qs = new URLSearchParams()
  if (months !== null) qs.set('months', String(months))
  if (accountId) qs.set('account_id', accountId)

  const summaryQuery = useQuery({
    queryKey: ['analytics-summary', user?.active_data_mode, months, accountId],
    queryFn: () => apiRequest<AnalyticsSummary>(`/analytics/summary?${qs.toString()}`),
  })

  const seriesQuery = useQuery({
    queryKey: ['analytics-series', user?.active_data_mode, months, accountId],
    queryFn: () => apiRequest<MonthlyCashflowPoint[]>(`/analytics/cashflow-series?${qs.toString()}`),
  })

  const categoriesQuery = useQuery({
    queryKey: ['analytics-categories', user?.active_data_mode, months, accountId],
    queryFn: () => apiRequest<CategoryBreakdownItem[]>(`/analytics/categories?${qs.toString()}`),
  })

  const insightsQuery = useQuery({
    queryKey: ['insights', user?.active_data_mode],
    queryFn: () => apiRequest<ExplainableInsightItem[]>('/insights'),
  })

  const isDemo = user?.active_data_mode === 'demo'
  const currency = summaryQuery.data?.currency ?? accountsQuery.data?.currency ?? user?.preferred_currency ?? 'INR'
  const hasTransactions = (summaryQuery.data?.transaction_count ?? 0) > 0

  function refreshAll() {
    void queryClient.invalidateQueries({ queryKey: ['accounts'] })
    void queryClient.invalidateQueries({ queryKey: ['workspace-status'] })
    void queryClient.invalidateQueries({ queryKey: ['transactions'] })
    void queryClient.invalidateQueries({ queryKey: ['analytics-summary'] })
    void queryClient.invalidateQueries({ queryKey: ['analytics-series'] })
    void queryClient.invalidateQueries({ queryKey: ['analytics-categories'] })
    void queryClient.invalidateQueries({ queryKey: ['insights'] })
  }

  async function handleRefreshInsights() {
    setRefreshingInsights(true)
    try {
      await apiRequest('/insights/refresh', { method: 'POST' })
      void queryClient.invalidateQueries({ queryKey: ['insights'] })
    } finally {
      setRefreshingInsights(false)
    }
  }

  async function handleDismissInsight(id: string) {
    await apiRequest(`/insights/${id}/dismiss`, { method: 'PATCH' })
    void queryClient.invalidateQueries({ queryKey: ['insights'] })
  }

  async function handleTryDemo() {
    setSeedingDemo(true)
    try {
      await apiRequest<SeedDemoResponse>('/workspace/seed-demo', { method: 'POST' })
      await refreshUser()
      refreshAll()
    } finally {
      setSeedingDemo(false)
    }
  }

  const chartData = (seriesQuery.data ?? []).map((pt) => ({
    label: pt.label,
    income: Number.parseFloat(pt.income),
    expense: Number.parseFloat(pt.expense),
    netSavings: Number.parseFloat(pt.net_savings),
  }))

  const topCategories = (categoriesQuery.data ?? []).slice(0, 6)

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
            Financial Command Center
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            {isDemo
              ? 'Demo Workspace · Deterministic analytics on synthetic 12-month INR transactions.'
              : 'Live Workspace · Real-time deterministic analytics from your uploaded statements.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <AnalyticsControls
            months={months}
            onMonthsChange={setMonths}
            accountId={accountId}
            onAccountChange={setAccountId}
            accounts={accountsQuery.data?.accounts ?? []}
          />

          <button
            type="button"
            onClick={() => {
              setEditingAccount(null)
              setModalOpen(true)
            }}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Add Account</span>
          </button>
        </div>
      </div>

      {/* Empty State Onboarding Banner */}
      {!summaryQuery.isLoading && !hasTransactions ? (
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-5">
          <div>
            <h2 className="text-base font-semibold text-amber-100">
              No transactions in this workspace yet
            </h2>
            <p className="mt-1 text-sm text-amber-200/80">
              Import a bank CSV statement on the Transactions page, or load our 12-month Demo Dataset to explore live charts and insights immediately.
            </p>
          </div>
          <div className="flex flex-wrap gap-2.5">
            <button
              type="button"
              onClick={() => void handleTryDemo()}
              disabled={seedingDemo}
              className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-amber-300 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{seedingDemo ? 'Loading Demo...' : 'Explore 12M Demo Data'}</span>
            </button>
            <Link
              to="/transactions"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-800"
            >
              <span>Upload CSV</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        </section>
      ) : null}

      {/* Top 4 KPI Cards */}
      <section aria-label="Key financial indicators" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Net Anchored Balance</span>
            <Wallet className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {formatCurrency(accountsQuery.data?.total_balance ?? '0.00', currency)}
          </p>
          <p className="mt-2 text-xs text-slate-400">
            Across {accountsQuery.data?.accounts.length ?? 0} active {isDemo ? 'demo' : 'live'} account(s)
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Total Income</span>
            <TrendingUp className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-emerald-300">
            {formatCurrency(summaryQuery.data?.total_income ?? '0.00', currency)}
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-400">
            <span>Avg {formatCompactCurrency(summaryQuery.data?.monthly_avg_income ?? '0', currency)}/mo</span>
            <DeltaBadge pct={summaryQuery.data?.income_mom_pct ?? null} />
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Net Expenses</span>
            <TrendingDown className="h-4 w-4 text-rose-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {formatCurrency(summaryQuery.data?.total_expense ?? '0.00', currency)}
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-400">
            <span>Avg {formatCompactCurrency(summaryQuery.data?.monthly_avg_expense ?? '0', currency)}/mo</span>
            <DeltaBadge pct={summaryQuery.data?.expense_mom_pct ?? null} invertGood />
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Net Savings & Rate</span>
            <PiggyBank className="h-4 w-4 text-sky-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {formatCurrency(summaryQuery.data?.net_savings ?? '0.00', currency)}
          </p>
          <p className="mt-2 text-xs text-slate-400">
            Savings rate:{' '}
            <strong className="tabular-nums text-sky-300">
              {summaryQuery.data?.savings_rate_pct !== null && summaryQuery.data?.savings_rate_pct !== undefined
                ? `${summaryQuery.data.savings_rate_pct.toFixed(1)}%`
                : '—'}
            </strong>
          </p>
        </div>
      </section>

      {/* Main Chart + Category Breakdown Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-100">Income vs. Expense & Net Savings</h2>
              <figcaption className="mt-0.5 text-xs text-slate-400">
                Monthly cash flow excluding internal & credit-card transfers.
              </figcaption>
            </div>
            <Link
              to="/analytics"
              className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-400 hover:text-emerald-300"
            >
              <span>Deep Dive</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>

          <div className="mt-5 h-72 w-full">
            {chartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 12 }} axisLine={false} tickLine={false} />
                  <YAxis
                    tickFormatter={(v: number) => formatCompactCurrency(v, currency)}
                    tick={{ fill: '#94a3b8', fontSize: 12 }}
                    axisLine={false}
                    tickLine={false}
                    width={64}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '12px',
                      color: '#f8fafc',
                      fontSize: '12px',
                    }}
                    formatter={(value: number, name: string) => [formatCurrency(value, currency), name]}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
                  <Bar dataKey="income" name="Income" fill="#10b981" radius={[6, 6, 0, 0]} maxBarSize={28} />
                  <Bar dataKey="expense" name="Expenses" fill="#f43f5e" radius={[6, 6, 0, 0]} maxBarSize={28} />
                  <Line
                    type="monotone"
                    dataKey="netSavings"
                    name="Net Savings"
                    stroke="#38bdf8"
                    strokeWidth={2.5}
                    dot={{ r: 3, fill: '#38bdf8' }}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
                Import transactions or load demo data to render cash flow trends.
              </div>
            )}
          </div>
        </figure>

        {/* Top Categories Card */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-100">Top Expense Categories</h2>
            <Link to="/analytics" className="text-xs font-medium text-slate-400 hover:text-slate-200">
              All
            </Link>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">Share of total net spending in window.</p>

          <div className="mt-5 space-y-4">
            {topCategories.length > 0 ? (
              topCategories.map((cat) => (
                <div key={cat.slug} className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="flex items-center gap-2 font-medium text-slate-200">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: cat.color_hex }}
                        aria-hidden="true"
                      />
                      {cat.name}
                    </span>
                    <span className="tabular-nums text-slate-300">
                      {formatCurrency(cat.total_amount, currency)}{' '}
                      <span className="text-slate-500">({cat.share_pct.toFixed(1)}%)</span>
                    </span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full rounded-full transition-all"
                      style={{
                        width: `${Math.min(100, cat.share_pct)}%`,
                        backgroundColor: cat.color_hex,
                      }}
                    />
                  </div>
                </div>
              ))
            ) : (
              <p className="py-8 text-center text-xs text-slate-500">No expense categories yet.</p>
            )}
          </div>
        </section>
      </div>

      {/* Explainable Highlights + Connected Accounts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Lightbulb className="h-4 w-4 text-amber-400" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-100">Explainable Insights</h2>
            </div>
            <button
              type="button"
              onClick={() => void handleRefreshInsights()}
              disabled={refreshingInsights}
              aria-label="Refresh insights"
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshingInsights ? 'animate-spin' : ''}`} aria-hidden="true" />
            </button>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Audit-backed calculations directly from your ledger.
          </p>

          <ul className="mt-4 space-y-3 text-xs leading-relaxed text-slate-300">
            {(insightsQuery.data ?? []).length > 0 ? (
              insightsQuery.data!.map((ins) => (
                <li
                  key={ins.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-semibold text-slate-100">{ins.title}</p>
                    <button
                      type="button"
                      onClick={() => void handleDismissInsight(ins.id)}
                      aria-label={`Dismiss ${ins.title}`}
                      className="text-slate-500 hover:text-slate-200"
                    >
                      <X className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <p className="mt-1 text-slate-400">{ins.summary}</p>
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedEvidenceId((prev) => (prev === ins.id ? null : ins.id))
                    }
                    className="mt-2 text-[11px] font-semibold text-sky-400 hover:underline"
                  >
                    {expandedEvidenceId === ins.id ? 'Hide Calculation Evidence' : 'View Calculation Evidence'}
                  </button>
                  {expandedEvidenceId === ins.id ? (
                    <pre className="mt-2 overflow-x-auto rounded-lg border border-slate-800 bg-slate-900 p-2 text-[10px] text-slate-300">
                      {JSON.stringify(ins.evidence_json, null, 2)}
                    </pre>
                  ) : null}
                </li>
              ))
            ) : (
              <li className="text-slate-500">Insights will appear once transactions are loaded.</li>
            )}
          </ul>
        </section>

        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 lg:col-span-2">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-slate-100">Connected Accounts</h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Balance anchors for cash flow projections.
              </p>
            </div>
            <Link to="/settings/data" className="text-xs font-medium text-slate-400 hover:text-slate-200">
              Manage All
            </Link>
          </div>

          {accountsQuery.data && accountsQuery.data.accounts.length > 0 ? (
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {accountsQuery.data.accounts.map((account) => (
                <div
                  key={account.id}
                  className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 p-4"
                >
                  <div className="flex items-center gap-3">
                    <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-800 text-emerald-400">
                      <Landmark className="h-4 w-4" aria-hidden="true" />
                    </div>
                    <div>
                      <h3 className="text-sm font-semibold text-slate-100">{account.name}</h3>
                      <p className="text-xs text-slate-400">
                        {formatAccountType(account.account_type)}
                        {account.institution ? ` · ${account.institution}` : ''}
                      </p>
                    </div>
                  </div>
                  <div className="text-right">
                    <p className="tabular-nums text-sm font-semibold text-slate-50">
                      {formatCurrency(account.current_balance, account.currency)}
                    </p>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingAccount(account)
                        setModalOpen(true)
                      }}
                      className="mt-0.5 text-[11px] font-medium text-emerald-400 hover:underline"
                    >
                      Edit
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="mt-4 rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
              No accounts yet. Click <strong>Add Account</strong> to create your first account.
            </div>
          )}
        </section>
      </div>

      <AccountModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSaved={refreshAll}
        defaultCurrency={currency}
        editingAccount={editingAccount}
      />
    </div>
  )
}
