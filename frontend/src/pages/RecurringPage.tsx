import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CalendarClock,
  Check,
  Pause,
  Repeat,
  RotateCcw,
  Sparkles,
  TrendingUp,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { apiRequest } from '../lib/api'
import { formatCurrency } from '../lib/format'
import type {
  RecurringGroupItem,
  RecurringListResponse,
  UpcomingPaymentItem,
} from '../types/api'

type TabFilter = 'active' | 'needs_confirm' | 'inactive'

export function RecurringPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<TabFilter>('active')
  const [upcomingDays, setUpcomingDays] = useState<30 | 60 | 90>(30)
  const [detecting, setDetecting] = useState(false)
  const [detectMessage, setDetectMessage] = useState<string | null>(null)

  const recurringQuery = useQuery({
    queryKey: ['recurring', user?.active_data_mode],
    queryFn: () => apiRequest<RecurringListResponse>('/recurring'),
  })

  const upcomingQuery = useQuery({
    queryKey: ['recurring-upcoming', user?.active_data_mode, upcomingDays],
    queryFn: () => apiRequest<UpcomingPaymentItem[]>(`/recurring/upcoming?days=${upcomingDays}`),
  })

  const currency = user?.preferred_currency ?? 'INR'

  async function handleDetect() {
    setDetecting(true)
    setDetectMessage(null)
    try {
      const res = await apiRequest<{
        detection: { detected_total: number; created: number; updated: number }
      }>('/recurring/detect', { method: 'POST' })
      setDetectMessage(
        `Analyzed ledger: ${res.detection.detected_total} recurring commitment(s) found (${res.detection.created} new, ${res.detection.updated} updated).`,
      )
      void queryClient.invalidateQueries({ queryKey: ['recurring'] })
      void queryClient.invalidateQueries({ queryKey: ['recurring-upcoming'] })
      void queryClient.invalidateQueries({ queryKey: ['analytics-splits'] })
    } finally {
      setDetecting(false)
    }
  }

  async function handleStatusChange(
    id: string,
    status: RecurringGroupItem['status'],
  ) {
    await apiRequest(`/recurring/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    })
    void queryClient.invalidateQueries({ queryKey: ['recurring'] })
    void queryClient.invalidateQueries({ queryKey: ['recurring-upcoming'] })
    void queryClient.invalidateQueries({ queryKey: ['analytics-splits'] })
  }

  const allItems = recurringQuery.data?.items ?? []
  const filteredItems = allItems.filter((item) => {
    if (tab === 'active') return item.status === 'detected' || item.status === 'confirmed'
    if (tab === 'needs_confirm') return item.status === 'detected'
    return item.status === 'paused' || item.status === 'dismissed'
  })

  const priceAlerts = allItems.filter(
    (item) =>
      (item.status === 'detected' || item.status === 'confirmed') &&
      item.last_amount_change_pct !== null &&
      Math.abs(item.last_amount_change_pct) >= 5.0,
  )

  const upcomingOutflowTotal = (upcomingQuery.data ?? [])
    .filter((u) => u.direction === 'debit')
    .reduce((acc, u) => acc + Number.parseFloat(u.expected_amount), 0)

  const summary = recurringQuery.data?.summary

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
            Recurring Commitments & Bills
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Automatic detection of subscriptions, EMIs, rent, utilities, and salary cadences.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleDetect()}
          disabled={detecting}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          <Sparkles className="h-4 w-4" aria-hidden="true" />
          <span>{detecting ? 'Detecting Patterns...' : 'Run Recurring Detection'}</span>
        </button>
      </div>

      {detectMessage ? (
        <div
          role="status"
          className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-sm text-emerald-200"
        >
          {detectMessage}
        </div>
      ) : null}

      {/* KPI Cards */}
      <section aria-label="Recurring commitment metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Monthly Commitments</span>
            <Repeat className="h-4 w-4 text-indigo-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {formatCurrency(summary?.monthly_recurring_expense ?? '0.00', currency)}
          </p>
          <p className="mt-1.5 text-xs text-slate-400">
            {summary?.active_count ?? 0} active recurring item(s)
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Annualized Projection</span>
            <CalendarClock className="h-4 w-4 text-sky-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-slate-50">
            {formatCurrency(summary?.annual_recurring_expense ?? '0.00', currency)}
          </p>
          <p className="mt-1.5 text-xs text-slate-400">12-month fixed outflow run-rate</p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Share of Monthly Spend</span>
            <TrendingUp className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-emerald-300">
            {summary?.recurring_share_of_spend_pct !== null &&
            summary?.recurring_share_of_spend_pct !== undefined
              ? `${summary.recurring_share_of_spend_pct.toFixed(1)}%`
              : '—'}
          </p>
          <p className="mt-1.5 text-xs text-slate-400">
            vs. trailing 3-month average spend
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-xs font-medium tracking-wide text-slate-400 uppercase">
            <span>Price-Change Alerts</span>
            <AlertTriangle className="h-4 w-4 text-amber-400" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-2xl font-semibold text-amber-300">
            {summary?.price_alert_count ?? 0}
          </p>
          <p className="mt-1.5 text-xs text-slate-400">Bills shifted by ≥5% vs. baseline</p>
        </div>
      </section>

      {/* Price Creep Alerts */}
      {priceAlerts.length > 0 ? (
        <section className="rounded-2xl border border-amber-500/35 bg-amber-500/10 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-200">
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            <span>Recurring Price & Bill Changes Detected</span>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {priceAlerts.map((item) => (
              <div
                key={item.id}
                className="rounded-xl border border-amber-500/25 bg-slate-950/70 px-4 py-3 text-xs"
              >
                <div className="flex items-center justify-between font-semibold text-slate-100">
                  <span>{item.title}</span>
                  <span
                    className={
                      (item.last_amount_change_pct ?? 0) > 0
                        ? 'text-rose-300 tabular-nums'
                        : 'text-emerald-300 tabular-nums'
                    }
                  >
                    {(item.last_amount_change_pct ?? 0) > 0 ? '+' : ''}
                    {item.last_amount_change_pct?.toFixed(1)}%
                  </span>
                </div>
                <p className="mt-1 text-slate-400">
                  Latest charge {formatCurrency(item.expected_amount, currency)} ({item.cadence})
                </p>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {/* Main Split: Commitments Table + Upcoming Timeline */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-base font-semibold text-slate-100">Detected & Confirmed Items</h2>
            <div className="inline-flex rounded-xl border border-slate-800 bg-slate-950 p-1 text-xs">
              {(
                [
                  { id: 'active', label: 'Active' },
                  { id: 'needs_confirm', label: 'Needs Confirmation' },
                  { id: 'inactive', label: 'Paused / Dismissed' },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setTab(t.id)}
                  aria-pressed={tab === t.id}
                  className={[
                    'rounded-lg px-3 py-1.5 font-medium transition',
                    tab === t.id
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'text-slate-400 hover:text-slate-200',
                  ].join(' ')}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs tracking-wide text-slate-400 uppercase">
                  <th scope="col" className="py-3 pr-3">Commitment</th>
                  <th scope="col" className="py-3 pr-3">Cadence</th>
                  <th scope="col" className="py-3 pr-3 text-right">Amount</th>
                  <th scope="col" className="py-3 pr-3 text-right">Monthly Eq.</th>
                  <th scope="col" className="py-3 pr-3">Next Due</th>
                  <th scope="col" className="py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {recurringQuery.isLoading ? (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-slate-400">
                      Loading recurring items...
                    </td>
                  </tr>
                ) : filteredItems.length > 0 ? (
                  filteredItems.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-800/30">
                      <td className="py-3 pr-3">
                        <div className="flex items-center gap-2">
                          {item.category_color ? (
                            <span
                              className="h-2.5 w-2.5 rounded-full"
                              style={{ backgroundColor: item.category_color }}
                              aria-hidden="true"
                            />
                          ) : null}
                          <span className="font-medium text-slate-100">{item.title}</span>
                          {item.direction === 'credit' ? (
                            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                              Income
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {item.occurrence_count} cycles · {Math.round(item.confidence * 100)}% conf
                        </p>
                      </td>
                      <td className="py-3 pr-3 text-xs text-slate-300 capitalize">{item.cadence}</td>
                      <td className="tabular-nums py-3 pr-3 text-right font-semibold text-slate-100">
                        {formatCurrency(item.expected_amount, currency)}
                      </td>
                      <td className="tabular-nums py-3 pr-3 text-right text-xs text-slate-300">
                        {formatCurrency(item.monthly_equivalent, currency)}
                      </td>
                      <td className="tabular-nums py-3 pr-3 text-xs text-slate-400 whitespace-nowrap">
                        {item.next_expected_date ?? '—'}
                      </td>
                      <td className="py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          {item.status === 'detected' ? (
                            <button
                              type="button"
                              onClick={() => void handleStatusChange(item.id, 'confirmed')}
                              aria-label={`Confirm ${item.title}`}
                              title="Confirm"
                              className="rounded-lg p-1.5 text-emerald-400 hover:bg-emerald-500/15"
                            >
                              <Check className="h-4 w-4" aria-hidden="true" />
                            </button>
                          ) : null}
                          {item.status === 'detected' || item.status === 'confirmed' ? (
                            <>
                              <button
                                type="button"
                                onClick={() => void handleStatusChange(item.id, 'paused')}
                                aria-label={`Pause ${item.title}`}
                                title="Pause"
                                className="rounded-lg p-1.5 text-amber-300 hover:bg-amber-500/15"
                              >
                                <Pause className="h-4 w-4" aria-hidden="true" />
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleStatusChange(item.id, 'dismissed')}
                                aria-label={`Dismiss ${item.title}`}
                                title="Dismiss false positive"
                                className="rounded-lg p-1.5 text-rose-400 hover:bg-rose-500/15"
                              >
                                <X className="h-4 w-4" aria-hidden="true" />
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              onClick={() => void handleStatusChange(item.id, 'confirmed')}
                              aria-label={`Restore ${item.title}`}
                              title="Restore"
                              className="rounded-lg p-1.5 text-emerald-400 hover:bg-emerald-500/15"
                            >
                              <RotateCcw className="h-4 w-4" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={6} className="py-10 text-center text-xs text-slate-400">
                      No items in this view. Click <strong>Run Recurring Detection</strong> to scan your transaction history.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        {/* Upcoming Payments Calendar */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-100">Upcoming Schedule</h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Expected outflow:{' '}
                <strong className="tabular-nums text-slate-200">
                  {formatCurrency(upcomingOutflowTotal, currency)}
                </strong>
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
              {([30, 60, 90] as const).map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setUpcomingDays(d)}
                  aria-pressed={upcomingDays === d}
                  className={[
                    'rounded-md px-2 py-1 font-medium',
                    upcomingDays === d ? 'bg-slate-800 text-slate-100' : 'text-slate-400',
                  ].join(' ')}
                >
                  {d}d
                </button>
              ))}
            </div>
          </div>

          <ul className="mt-4 max-h-[520px] space-y-2.5 overflow-y-auto pr-1">
            {(upcomingQuery.data ?? []).length > 0 ? (
              upcomingQuery.data!.map((u, idx) => (
                <li
                  key={`${u.recurring_group_id}-${u.expected_date}-${idx}`}
                  className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-xs"
                >
                  <div>
                    <p className="font-medium text-slate-100">{u.title}</p>
                    <p className="tabular-nums mt-0.5 text-slate-400">
                      {u.expected_date} · <span className="capitalize">{u.cadence}</span>
                    </p>
                  </div>
                  <span
                    className={[
                      'tabular-nums font-semibold',
                      u.direction === 'credit' ? 'text-emerald-400' : 'text-slate-100',
                    ].join(' ')}
                  >
                    {u.direction === 'credit' ? '+' : '-'}
                    {formatCurrency(u.expected_amount, currency)}
                  </span>
                </li>
              ))
            ) : (
              <li className="py-8 text-center text-xs text-slate-500">
                No upcoming scheduled payments yet.
              </li>
            )}
          </ul>
        </section>
      </div>
    </div>
  )
}
