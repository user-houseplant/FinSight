import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Cpu,
  RefreshCw,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useAuth } from '../context/AuthContext'
import { apiRequest } from '../lib/api'
import { formatCompactCurrency, formatCurrency } from '../lib/format'
import type { ForecastResponse } from '../types/api'

const HORIZONS: (30 | 60 | 90 | 180)[] = [30, 60, 90, 180]

export function ForecastingPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [horizon, setHorizon] = useState<30 | 60 | 90 | 180>(90)
  const [regenerating, setRegenerating] = useState(false)

  const forecastQuery = useQuery({
    queryKey: ['forecast-latest', user?.active_data_mode, horizon],
    queryFn: () => apiRequest<ForecastResponse>(`/forecasts/latest?horizon_days=${horizon}`),
  })

  async function handleRegenerate() {
    setRegenerating(true)
    try {
      await apiRequest<ForecastResponse>(`/forecasts/generate?horizon_days=${horizon}`, {
        method: 'POST',
      })
      void queryClient.invalidateQueries({ queryKey: ['forecast-latest'] })
    } finally {
      setRegenerating(false)
    }
  }

  const fc = forecastQuery.data
  const currency = fc?.currency ?? user?.preferred_currency ?? 'INR'

  // Unify historical tail + future projection on one timeline
  const unifiedSeries = [
    ...(fc?.historical_tail ?? []).map((h) => ({
      date: h.date.slice(5),
      actualBalance: h.actual_balance,
      predBalance: null as number | null,
      bandRange: null as [number, number] | null,
    })),
    ...(fc?.points ?? []).map((p) => ({
      date: p.date.slice(5),
      actualBalance: null as number | null,
      predBalance: Number.parseFloat(p.pred_balance),
      bandRange: [
        Number.parseFloat(p.balance_lower_80),
        Number.parseFloat(p.balance_upper_80),
      ] as [number, number],
    })),
  ]

  // Bridge last actual point into first predicted line for continuous visual join
  if (fc?.historical_tail.length && fc.points.length) {
    const lastHistIdx = fc.historical_tail.length - 1
    unifiedSeries[lastHistIdx].predBalance = unifiedSeries[lastHistIdx].actualBalance
  }

  const monthlyBarData = (fc?.monthly_breakdown ?? []).map((m) => ({
    month: m.month_key,
    income: Number.parseFloat(m.pred_income),
    recurringExpense: Number.parseFloat(m.pred_recurring_expense),
    variableExpense: Number.parseFloat(m.pred_variable_expense),
  }))

  const benchmarkModels =
    fc?.backtest_info?.models && fc.backtest_info.models.length > 0
      ? fc.backtest_info.models
      : fc?.global_benchmark?.models ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
            Cash Flow Forecasting Lab
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Hybrid recurring-schedule + XGBoost residual balance projections across 30–180 days.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div
            role="group"
            aria-label="Forecast horizon"
            className="inline-flex rounded-xl border border-slate-800 bg-slate-900 p-1"
          >
            {HORIZONS.map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHorizon(h)}
                aria-pressed={horizon === h}
                className={[
                  'rounded-lg px-3 py-1.5 text-xs font-semibold transition',
                  horizon === h
                    ? 'bg-emerald-500 text-slate-950'
                    : 'text-slate-400 hover:text-slate-100',
                ].join(' ')}
              >
                {h}D
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => void handleRegenerate()}
            disabled={regenerating}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-semibold text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{regenerating ? 'Forecasting...' : 'Regenerate'}</span>
          </button>
        </div>
      </div>

      {fc?.backtest_info?.is_cold_start ? (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <strong>Cold-Start Notice:</strong> Fewer than 45 days of history ({fc.backtest_info.history_days ?? 0} day(s)). Using deterministic recurring schedule + baseline averages with wider uncertainty bands.
        </div>
      ) : null}

      {/* KPI Strip */}
      <section aria-label="Forecast summary" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Projected {horizon}D Balance</span>
            <Wallet className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {fc ? formatCurrency(fc.projected_end_balance, currency) : '—'}
          </p>
          <p className="tabular-nums mt-1.5 text-xs text-slate-400">
            Starting from {fc ? formatCurrency(fc.starting_balance, currency) : '—'}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Projected Income</span>
            <TrendingUp className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-emerald-300">
            {fc ? formatCurrency(fc.total_projected_income, currency) : '—'}
          </p>
          <p className="mt-1.5 text-xs text-slate-400">Over next {horizon} days</p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Projected Expenses</span>
            <TrendingDown className="h-4 w-4 text-rose-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {fc ? formatCurrency(fc.total_projected_expense, currency) : '—'}
          </p>
          <p className="tabular-nums mt-1.5 text-xs text-slate-400">
            {fc ? formatCompactCurrency(fc.total_projected_recurring_expense, currency) : '—'} recurring ·{' '}
            {fc ? formatCompactCurrency(fc.total_projected_variable_expense, currency) : '—'} variable
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Deficit / Buffer Risk</span>
            <ShieldAlert
              className={`h-4 w-4 ${(fc?.deficit_periods.length ?? 0) > 0 ? 'text-rose-400' : 'text-emerald-400'}`}
              aria-hidden="true"
            />
          </div>
          <p className="mt-3 text-2xl font-semibold text-slate-50">
            {(fc?.deficit_periods.length ?? 0) > 0
              ? `${fc!.deficit_periods.length} Warning(s)`
              : 'Healthy Buffer'}
          </p>
          <p className="tabular-nums mt-1.5 text-xs text-slate-400">
            Min projected: {fc ? formatCurrency(fc.min_projected_balance, currency) : '—'}
          </p>
        </div>
      </section>

      {/* Deficit Warnings */}
      {fc && fc.deficit_periods.length > 0 ? (
        <section className="rounded-2xl border border-rose-500/35 bg-rose-500/10 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-rose-200">
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            <span>Projected Cash Flow Deficit Windows</span>
          </div>
          <ul className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {fc.deficit_periods.map((d, idx) => (
              <li
                key={idx}
                className="flex items-center justify-between rounded-xl border border-rose-500/25 bg-slate-950/70 px-4 py-2.5 text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-100">{d.period}</span>
                  <p className="text-slate-400">{d.reason}</p>
                </div>
                <span className="tabular-nums font-semibold text-rose-300">
                  -{formatCurrency(d.shortfall, currency)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {/* Historical + Projected Balance Chart */}
      <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-100">
              Account Balance Trajectory (Actual + {horizon}-Day Forecast)
            </h2>
            <figcaption className="mt-0.5 text-xs text-slate-400">
              Solid line shows trailing actual balance; dashed line and shaded region show projected balance with 80% confidence interval.
            </figcaption>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/30 bg-sky-500/10 px-3 py-1 text-xs font-medium text-sky-300">
            <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{fc?.selected_model ?? 'Loading...'}</span>
          </span>
        </div>

        <div className="mt-5 h-80 w-full">
          {unifiedSeries.length > 0 ? (
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={unifiedSeries} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="date"
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  minTickGap={24}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tickFormatter={(v: number) => formatCompactCurrency(v, currency)}
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  width={68}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                  formatter={(value: unknown, name: string) => {
                    if (Array.isArray(value)) {
                      return [
                        `${formatCurrency(value[0] as number, currency)} – ${formatCurrency(value[1] as number, currency)}`,
                        '80% Confidence Band',
                      ]
                    }
                    return [formatCurrency(value as number, currency), name]
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <ReferenceLine y={0} stroke="#f43f5e" strokeDasharray="4 4" />
                <Area
                  type="monotone"
                  dataKey="bandRange"
                  name="80% Confidence Band"
                  stroke="none"
                  fill="#10b981"
                  fillOpacity={0.14}
                />
                <Line
                  type="monotone"
                  dataKey="actualBalance"
                  name="Actual Historical"
                  stroke="#38bdf8"
                  strokeWidth={2.5}
                  dot={false}
                />
                <Line
                  type="monotone"
                  dataKey="predBalance"
                  name="Forecasted Balance"
                  stroke="#10b981"
                  strokeWidth={2.5}
                  strokeDasharray="6 4"
                  dot={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              {forecastQuery.isLoading ? 'Generating cash flow forecast...' : 'No transaction history yet.'}
            </div>
          )}
        </div>
      </figure>

      {/* Projected Monthly Breakdown + Model Benchmark Table */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <figure className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-base font-semibold text-slate-100">
            Projected Monthly Income vs. Expenses
          </h2>
          <figcaption className="mt-0.5 text-xs text-slate-400">
            Separates deterministic recurring commitments from ML-projected variable spending.
          </figcaption>

          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={monthlyBarData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis dataKey="month" tick={{ fill: '#94a3b8', fontSize: 12 }} axisLine={false} tickLine={false} />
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
                <Bar dataKey="income" name="Projected Income" fill="#10b981" radius={[6, 6, 0, 0]} maxBarSize={26} />
                <Bar dataKey="recurringExpense" name="Recurring Exp." stackId="exp" fill="#6366f1" maxBarSize={26} />
                <Bar dataKey="variableExpense" name="Variable Exp." stackId="exp" fill="#f43f5e" radius={[6, 6, 0, 0]} maxBarSize={26} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </figure>

        {/* Walk-Forward Model Arena Scorecard */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-base font-semibold text-slate-100">
            Walk-Forward Forecasting Model Arena
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Out-of-sample 30-day rolling evaluation comparing statistical, ML, and hybrid approaches.
          </p>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase">
                  <th scope="col" className="py-2.5 pr-3">Model</th>
                  <th scope="col" className="py-2.5 pr-3 text-right">Daily MAE</th>
                  <th scope="col" className="py-2.5 pr-3 text-right">Weekly sMAPE</th>
                  <th scope="col" className="py-2.5 text-right">30D Bal. Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {benchmarkModels.map((m, idx) => (
                  <tr key={m.model_name} className={idx === 0 ? 'bg-emerald-500/8' : ''}>
                    <td className="py-2.5 pr-3 font-medium text-slate-100">
                      {m.model_name}
                      {idx === 0 ? (
                        <span className="ml-2 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                          Best
                        </span>
                      ) : null}
                    </td>
                    <td className="tabular-nums py-2.5 pr-3 text-right text-slate-300">
                      {formatCurrency(m.daily_expense_mae, currency)}
                    </td>
                    <td className="tabular-nums py-2.5 pr-3 text-right text-slate-300">
                      {m.weekly_expense_smape.toFixed(1)}%
                    </td>
                    <td className="tabular-nums py-2.5 text-right font-semibold text-slate-100">
                      {formatCurrency(m.balance_30d_mae, currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  )
}
