import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { AnalyticsControls, type MonthsWindow } from '../components/AnalyticsControls'
import { useAuth } from '../context/AuthContext'
import { apiRequest } from '../lib/api'
import { formatCompactCurrency, formatCurrency } from '../lib/format'
import type {
  AccountListResponse,
  AnalyticsSplits,
  AnalyticsSummary,
  CategoryBreakdownItem,
  MerchantSpendItem,
  MonthlyCashflowPoint,
} from '../types/api'

export function AnalyticsPage() {
  const { user } = useAuth()
  const [months, setMonths] = useState<MonthsWindow>(6)
  const [accountId, setAccountId] = useState('')
  const [stackMode, setStackMode] = useState<'essential' | 'fixed'>('essential')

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

  const merchantsQuery = useQuery({
    queryKey: ['analytics-merchants', user?.active_data_mode, months, accountId],
    queryFn: () => apiRequest<MerchantSpendItem[]>(`/analytics/merchants?${qs.toString()}&limit=10`),
  })

  const splitsQuery = useQuery({
    queryKey: ['analytics-splits', user?.active_data_mode, months, accountId],
    queryFn: () => apiRequest<AnalyticsSplits>(`/analytics/splits?${qs.toString()}`),
  })

  const currency = summaryQuery.data?.currency ?? user?.preferred_currency ?? 'INR'

  const seriesData = (seriesQuery.data ?? []).map((pt) => ({
    label: pt.label,
    essential: Number.parseFloat(pt.essential_expense),
    discretionary: Number.parseFloat(pt.discretionary_expense),
    fixed: Number.parseFloat(pt.fixed_expense),
    variable: Number.parseFloat(pt.variable_expense),
    savingsRate: pt.savings_rate_pct ?? 0,
  }))

  const weekdayData = (splitsQuery.data?.weekday_pattern ?? []).map((w) => ({
    day: w.weekday_label,
    total: Number.parseFloat(w.total_amount),
    count: w.transaction_count,
  }))

  const merchantData = (merchantsQuery.data ?? []).slice(0, 8).map((m) => ({
    name: m.canonical_name,
    total: Number.parseFloat(m.total_amount),
    share: m.share_pct,
  }))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
            Spending & Cash Flow Analytics
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Structural spend breakdowns, category MoM changes, merchant concentration, and weekly rhythm.
          </p>
        </div>

        <AnalyticsControls
          months={months}
          onMonthsChange={setMonths}
          accountId={accountId}
          onAccountChange={setAccountId}
          accounts={accountsQuery.data?.accounts ?? []}
        />
      </div>

      {/* Structural Split Cards */}
      <section aria-label="Structural spending splits" className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">Essential vs. Discretionary</h2>
            <span className="tabular-nums text-xs text-slate-400">
              {splitsQuery.data?.essential_pct ?? 0}% / {splitsQuery.data?.discretionary_pct ?? 0}%
            </span>
          </div>
          <div className="mt-3 flex h-3 overflow-hidden rounded-full bg-slate-800">
            <div
              className="bg-teal-500 transition-all"
              style={{ width: `${splitsQuery.data?.essential_pct ?? 0}%` }}
            />
            <div
              className="bg-amber-500 transition-all"
              style={{ width: `${splitsQuery.data?.discretionary_pct ?? 0}%` }}
            />
          </div>
          <div className="mt-3 flex justify-between text-xs">
            <span className="text-teal-300 tabular-nums">
              Essential: {formatCurrency(splitsQuery.data?.essential_amount ?? '0', currency)}
            </span>
            <span className="text-amber-300 tabular-nums">
              Discretionary: {formatCurrency(splitsQuery.data?.discretionary_amount ?? '0', currency)}
            </span>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">Fixed Commitments vs. Variable</h2>
            <span className="tabular-nums text-xs text-slate-400">
              {splitsQuery.data?.fixed_pct ?? 0}% / {splitsQuery.data?.variable_pct ?? 0}%
            </span>
          </div>
          <div className="mt-3 flex h-3 overflow-hidden rounded-full bg-slate-800">
            <div
              className="bg-indigo-500 transition-all"
              style={{ width: `${splitsQuery.data?.fixed_pct ?? 0}%` }}
            />
            <div
              className="bg-pink-500 transition-all"
              style={{ width: `${splitsQuery.data?.variable_pct ?? 0}%` }}
            />
          </div>
          <div className="mt-3 flex justify-between text-xs">
            <span className="text-indigo-300 tabular-nums">
              Fixed: {formatCurrency(splitsQuery.data?.fixed_amount ?? '0', currency)}
            </span>
            <span className="text-pink-300 tabular-nums">
              Variable: {formatCurrency(splitsQuery.data?.variable_amount ?? '0', currency)}
            </span>
          </div>
        </div>
      </section>

      {/* Stacked Spending Trend + Savings Rate Trend */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-100">Monthly Spending Structure</h2>
              <figcaption className="mt-0.5 text-xs text-slate-400">
                Compare essential vs. discretionary or fixed vs. variable monthly outflows.
              </figcaption>
            </div>
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setStackMode('essential')}
                aria-pressed={stackMode === 'essential'}
                className={[
                  'rounded-md px-2.5 py-1 font-medium',
                  stackMode === 'essential' ? 'bg-slate-800 text-slate-100' : 'text-slate-400',
                ].join(' ')}
              >
                Essential/Disc.
              </button>
              <button
                type="button"
                onClick={() => setStackMode('fixed')}
                aria-pressed={stackMode === 'fixed'}
                className={[
                  'rounded-md px-2.5 py-1 font-medium',
                  stackMode === 'fixed' ? 'bg-slate-800 text-slate-100' : 'text-slate-400',
                ].join(' ')}
              >
                Fixed/Variable
              </button>
            </div>
          </div>

          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={seriesData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 12 }} axisLine={false} tickLine={false} />
                <YAxis
                  tickFormatter={(v: number) => formatCompactCurrency(v, currency)}
                  tick={{ fill: '#94a3b8', fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                  width={60}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                  formatter={(v: number, name: string) => [formatCurrency(v, currency), name]}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                {stackMode === 'essential' ? (
                  <>
                    <Bar dataKey="essential" name="Essential" stackId="a" fill="#14b8a6" maxBarSize={32} />
                    <Bar dataKey="discretionary" name="Discretionary" stackId="a" fill="#f59e0b" radius={[6, 6, 0, 0]} maxBarSize={32} />
                  </>
                ) : (
                  <>
                    <Bar dataKey="fixed" name="Fixed Commitments" stackId="a" fill="#6366f1" maxBarSize={32} />
                    <Bar dataKey="variable" name="Variable Spend" stackId="a" fill="#ec4899" radius={[6, 6, 0, 0]} maxBarSize={32} />
                  </>
                )}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </figure>

        <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-base font-semibold text-slate-100">Monthly Savings Rate Trajectory</h2>
          <figcaption className="mt-0.5 text-xs text-slate-400">
            Percentage of net monthly income retained after expenses.
          </figcaption>

          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={seriesData}>
                <defs>
                  <linearGradient id="srFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 12 }} axisLine={false} tickLine={false} />
                <YAxis
                  tickFormatter={(v: number) => `${v}%`}
                  tick={{ fill: '#94a3b8', fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                  width={48}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                  formatter={(v: number) => [`${v.toFixed(1)}%`, 'Savings Rate']}
                />
                <Area
                  type="monotone"
                  dataKey="savingsRate"
                  stroke="#10b981"
                  strokeWidth={2.5}
                  fill="url(#srFill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </figure>
      </div>

      {/* Category Variance Table */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 className="text-base font-semibold text-slate-100">
          Category Breakdown & Month-over-Month Change
        </h2>
        <p className="mt-0.5 text-xs text-slate-400">
          Compares {summaryQuery.data?.current_month_label ?? 'latest month'} against{' '}
          {summaryQuery.data?.previous_month_label ?? 'prior month'}.
        </p>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs tracking-wide text-slate-400 uppercase">
                <th scope="col" className="py-3 pr-4">Category</th>
                <th scope="col" className="py-3 pr-4">Type</th>
                <th scope="col" className="py-3 pr-4 text-right">Window Spend</th>
                <th scope="col" className="py-3 pr-4 text-right">Share</th>
                <th scope="col" className="py-3 pr-4 text-right">Latest Month</th>
                <th scope="col" className="py-3 text-right">MoM Change</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(categoriesQuery.data ?? []).map((cat) => (
                <tr key={cat.slug} className="hover:bg-slate-800/30">
                  <td className="py-3 pr-4 font-medium text-slate-100">
                    <span className="inline-flex items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: cat.color_hex }}
                        aria-hidden="true"
                      />
                      {cat.name}
                    </span>
                  </td>
                  <td className="py-3 pr-4 text-xs text-slate-400 capitalize">{cat.essential_type}</td>
                  <td className="tabular-nums py-3 pr-4 text-right font-semibold text-slate-100">
                    {formatCurrency(cat.total_amount, currency)}
                  </td>
                  <td className="tabular-nums py-3 pr-4 text-right text-slate-300">
                    {cat.share_pct.toFixed(1)}%
                  </td>
                  <td className="tabular-nums py-3 pr-4 text-right text-slate-300">
                    {formatCurrency(cat.current_month_amount, currency)}
                  </td>
                  <td className="tabular-nums py-3 text-right">
                    {cat.mom_change_pct === null ? (
                      <span className="text-xs text-slate-500">—</span>
                    ) : (
                      <span
                        className={[
                          'inline-flex rounded-full px-2 py-0.5 text-xs font-semibold',
                          cat.mom_change_pct > 5
                            ? 'bg-rose-500/15 text-rose-300'
                            : cat.mom_change_pct < -5
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : 'bg-slate-800 text-slate-300',
                        ].join(' ')}
                      >
                        {cat.mom_change_pct > 0 ? '+' : ''}
                        {cat.mom_change_pct.toFixed(1)}%
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Top Merchants + Day-of-Week Spending */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-base font-semibold text-slate-100">Largest Merchants</h2>
          <figcaption className="mt-0.5 text-xs text-slate-400">
            Top merchants driving expense concentration in your ledger.
          </figcaption>

          <div className="mt-4 h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={merchantData} layout="vertical" margin={{ left: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                <XAxis
                  type="number"
                  tickFormatter={(v: number) => formatCompactCurrency(v, currency)}
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={120}
                  tick={{ fill: '#cbd5e1', fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                  formatter={(v: number) => [formatCurrency(v, currency), 'Total Spend']}
                />
                <Bar dataKey="total" fill="#38bdf8" radius={[0, 6, 6, 0]} maxBarSize={20} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </figure>

        <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-base font-semibold text-slate-100">Day-of-Week Spending Pattern</h2>
          <figcaption className="mt-0.5 text-xs text-slate-400">
            Total spend distribution across weekdays vs. weekends.
          </figcaption>

          <div className="mt-4 h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={weekdayData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis dataKey="day" tick={{ fill: '#94a3b8', fontSize: 12 }} axisLine={false} tickLine={false} />
                <YAxis
                  tickFormatter={(v: number) => formatCompactCurrency(v, currency)}
                  tick={{ fill: '#94a3b8', fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                  width={60}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                  formatter={(v: number) => [formatCurrency(v, currency), 'Total Spend']}
                />
                <Bar dataKey="total" radius={[6, 6, 0, 0]} maxBarSize={32}>
                  {weekdayData.map((entry, index) => (
                    <Cell
                      key={entry.day}
                      fill={index >= 5 ? '#f59e0b' : '#10b981'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </figure>
      </div>
    </div>
  )
}
