import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BookmarkPlus,
  CheckCircle2,
  Plus,
  ShieldAlert,
  SlidersHorizontal,
  Target,
  Trash2,
} from 'lucide-react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { GoalModal } from '../components/GoalModal'
import { useAuth } from '../context/AuthContext'
import { apiRequest } from '../lib/api'
import { formatCompactCurrency, formatCurrency } from '../lib/format'
import type {
  FinancialGoalItem,
  RecurringListResponse,
  SavedScenarioItem,
  SimulationRunResponse,
} from '../types/api'

const FEASIBILITY_BADGE: Record<FinancialGoalItem['feasibility_status'], { label: string; cls: string }> = {
  completed: { label: 'Completed', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/35' },
  on_track: { label: 'On Track', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  tight: { label: 'Tight', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
  shortfall: { label: 'Shortfall', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30' },
}

export function PlanningPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()

  const [goalModalOpen, setGoalModalOpen] = useState(false)
  const [editingGoal, setEditingGoal] = useState<FinancialGoalItem | null>(null)

  // What-If Simulator Controls
  const [scenarioName, setScenarioName] = useState('Custom What-If')
  const [horizonMonths, setHorizonMonths] = useState<6 | 12>(6)
  const [discretionaryCutPct, setDiscretionaryCutPct] = useState(0)
  const [expenseShockPct, setExpenseShockPct] = useState(0)
  const [incomeDelta, setIncomeDelta] = useState(0)
  const [purchaseAmount, setPurchaseAmount] = useState(0)
  const [purchaseMonth, setPurchaseMonth] = useState(1)
  const [cancelledIds, setCancelledIds] = useState<string[]>([])
  const [savingScenario, setSavingScenario] = useState(false)

  const goalsQuery = useQuery({
    queryKey: ['goals', user?.active_data_mode],
    queryFn: () => apiRequest<FinancialGoalItem[]>('/goals'),
  })

  const recurringQuery = useQuery({
    queryKey: ['recurring', user?.active_data_mode],
    queryFn: () => apiRequest<RecurringListResponse>('/recurring'),
  })

  const savedScenariosQuery = useQuery({
    queryKey: ['saved-scenarios', user?.active_data_mode],
    queryFn: () => apiRequest<SavedScenarioItem[]>('/simulations'),
  })

  const simQuery = useQuery({
    queryKey: [
      'simulation-run',
      user?.active_data_mode,
      horizonMonths,
      discretionaryCutPct,
      expenseShockPct,
      incomeDelta,
      purchaseAmount,
      purchaseMonth,
      cancelledIds.join(','),
    ],
    queryFn: () =>
      apiRequest<SimulationRunResponse>('/simulations/run', {
        method: 'POST',
        body: JSON.stringify({
          name: scenarioName,
          horizon_months: horizonMonths,
          discretionary_cut_pct: discretionaryCutPct,
          expense_shock_pct: expenseShockPct,
          income_change_monthly: String(incomeDelta),
          one_time_purchase_amount: String(purchaseAmount),
          one_time_purchase_month: purchaseMonth,
          safety_buffer_amount: '25000',
          cancelled_recurring_ids: cancelledIds,
        }),
      }),
  })

  const currency = simQuery.data?.currency ?? user?.preferred_currency ?? 'INR'

  function refreshGoals() {
    void queryClient.invalidateQueries({ queryKey: ['goals'] })
    void queryClient.invalidateQueries({ queryKey: ['simulation-run'] })
    void queryClient.invalidateQueries({ queryKey: ['insights'] })
  }

  async function handleDeleteGoal(id: string) {
    await apiRequest<void>(`/goals/${id}`, { method: 'DELETE' })
    refreshGoals()
  }

  async function handleSaveScenario() {
    setSavingScenario(true)
    try {
      await apiRequest('/simulations', {
        method: 'POST',
        body: JSON.stringify({
          name: scenarioName.trim() || 'Saved What-If',
          horizon_months: horizonMonths,
          discretionary_cut_pct: discretionaryCutPct,
          expense_shock_pct: expenseShockPct,
          income_change_monthly: String(incomeDelta),
          one_time_purchase_amount: String(purchaseAmount),
          one_time_purchase_month: purchaseMonth,
          safety_buffer_amount: '25000',
          cancelled_recurring_ids: cancelledIds,
        }),
      })
      void queryClient.invalidateQueries({ queryKey: ['saved-scenarios'] })
    } finally {
      setSavingScenario(false)
    }
  }

  async function handleDeleteScenario(id: string) {
    await apiRequest<void>(`/simulations/${id}`, { method: 'DELETE' })
    void queryClient.invalidateQueries({ queryKey: ['saved-scenarios'] })
  }

  function applyPreset(preset: 'purchase_50k' | 'shock_10' | 'cut_25' | 'reset') {
    if (preset === 'purchase_50k') {
      setScenarioName('Can I afford ₹50,000 purchase?')
      setDiscretionaryCutPct(0)
      setExpenseShockPct(0)
      setIncomeDelta(0)
      setPurchaseAmount(50000)
      setPurchaseMonth(1)
      setCancelledIds([])
    } else if (preset === 'shock_10') {
      setScenarioName('Monthly expenses +10% shock')
      setDiscretionaryCutPct(0)
      setExpenseShockPct(10)
      setIncomeDelta(0)
      setPurchaseAmount(0)
      setCancelledIds([])
    } else if (preset === 'cut_25') {
      setScenarioName('Cut discretionary spend 25%')
      setDiscretionaryCutPct(25)
      setExpenseShockPct(0)
      setIncomeDelta(0)
      setPurchaseAmount(0)
      setCancelledIds([])
    } else {
      setScenarioName('Custom What-If')
      setDiscretionaryCutPct(0)
      setExpenseShockPct(0)
      setIncomeDelta(0)
      setPurchaseAmount(0)
      setPurchaseMonth(1)
      setCancelledIds([])
    }
  }

  const sim = simQuery.data
  const chartData = (sim?.series ?? []).map((pt) => ({
    label: pt.month_label,
    baseline: Number.parseFloat(pt.baseline_balance),
    simulated: Number.parseFloat(pt.simulated_balance),
  }))

  const activeDebitRecurrings = (recurringQuery.data?.items ?? []).filter(
    (r) => r.direction === 'debit' && (r.status === 'detected' || r.status === 'confirmed'),
  )

  return (
    <div className="space-y-8">
      {/* Savings Goals Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
            Financial Planning & What-If Simulator
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Track goal feasibility and stress-test purchases, cost shocks, and spending cuts.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setEditingGoal(null)
            setGoalModalOpen(true)
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>New Savings Goal</span>
        </button>
      </div>

      {/* Savings Goals Grid */}
      <section aria-label="Savings goals" className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
        {(goalsQuery.data ?? []).length > 0 ? (
          goalsQuery.data!.map((goal) => {
            const badge = FEASIBILITY_BADGE[goal.feasibility_status]
            return (
              <div
                key={goal.id}
                className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-5"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Target className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                      <h2 className="text-base font-semibold text-slate-100">{goal.name}</h2>
                    </div>
                    <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${badge.cls}`}>
                      {badge.label}
                    </span>
                  </div>

                  <p className="tabular-nums mt-3 text-xl font-semibold text-slate-50">
                    {formatCurrency(goal.current_amount, currency)}{' '}
                    <span className="text-xs font-normal text-slate-400">
                      / {formatCurrency(goal.target_amount, currency)}
                    </span>
                  </p>

                  <div className="mt-2.5 h-2 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full rounded-full bg-emerald-500 transition-all"
                      style={{ width: `${Math.min(100, goal.progress_pct)}%` }}
                    />
                  </div>
                </div>

                <div className="mt-4 space-y-1.5 border-t border-slate-800/80 pt-3 text-xs text-slate-400">
                  <div className="flex justify-between">
                    <span>Monthly target</span>
                    <span className="tabular-nums font-medium text-slate-200">
                      {formatCurrency(goal.monthly_contribution, currency)}/mo
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>Estimated completion</span>
                    <span className="tabular-nums font-medium text-slate-200">
                      {goal.estimated_months_to_goal !== null
                        ? `${goal.estimated_months_to_goal} mo (${goal.projected_completion_date})`
                        : 'Increase savings'}
                    </span>
                  </div>
                  <div className="flex justify-end gap-3 pt-1">
                    <button
                      type="button"
                      onClick={() => {
                        setEditingGoal(goal)
                        setGoalModalOpen(true)
                      }}
                      className="font-medium text-emerald-400 hover:underline"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteGoal(goal.id)}
                      className="font-medium text-rose-400 hover:underline"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            )
          })
        ) : (
          <div className="col-span-full rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
            No savings goals yet. Click <strong>New Savings Goal</strong> to track targets like a ₹1,00,000 fund or emergency reserve.
          </div>
        )}
      </section>

      {/* Interactive What-If Workbench */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-2.5">
            <SlidersHorizontal className="h-5 w-5 text-emerald-400" aria-hidden="true" />
            <div>
              <h2 className="text-lg font-semibold text-slate-100">Interactive What-If Simulator</h2>
              <p className="text-xs text-slate-400">
                Seeded from your trailing 3-month baseline ({sim ? formatCurrency(sim.baseline_monthly_savings, currency) : '—'}/mo savings).
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => applyPreset('purchase_50k')}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-500/50"
            >
              Afford ₹50,000?
            </button>
            <button
              type="button"
              onClick={() => applyPreset('shock_10')}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-amber-500/50"
            >
              Expenses +10%
            </button>
            <button
              type="button"
              onClick={() => applyPreset('cut_25')}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-500/50"
            >
              Cut Discretionary 25%
            </button>
            <button
              type="button"
              onClick={() => applyPreset('reset')}
              className="rounded-lg border border-slate-800 px-2.5 py-1.5 text-xs text-slate-400 hover:text-slate-200"
            >
              Reset
            </button>
          </div>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Controls Column */}
          <div className="space-y-4 lg:col-span-5">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Scenario Name</label>
                <input
                  type="text"
                  value={scenarioName}
                  onChange={(e) => setScenarioName(e.target.value)}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Horizon</label>
                <div className="grid grid-cols-2 gap-1 rounded-xl border border-slate-700 bg-slate-950 p-1">
                  {([6, 12] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setHorizonMonths(m)}
                      className={`rounded-lg py-1 text-xs font-semibold ${horizonMonths === m ? 'bg-emerald-500 text-slate-950' : 'text-slate-400'}`}
                    >
                      {m}M
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <label className="font-medium text-slate-300">Cut Discretionary Spending</label>
                <span className="tabular-nums font-semibold text-emerald-300">{discretionaryCutPct}%</span>
              </div>
              <input
                type="range"
                min={0}
                max={60}
                step={5}
                value={discretionaryCutPct}
                onChange={(e) => setDiscretionaryCutPct(Number(e.target.value))}
                className="mt-1.5 w-full accent-emerald-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <label className="font-medium text-slate-300">Monthly Expense Inflation / Shock</label>
                <span className="tabular-nums font-semibold text-amber-300">
                  {expenseShockPct > 0 ? '+' : ''}{expenseShockPct}%
                </span>
              </div>
              <input
                type="range"
                min={-20}
                max={40}
                step={2}
                value={expenseShockPct}
                onChange={(e) => setExpenseShockPct(Number(e.target.value))}
                className="mt-1.5 w-full accent-amber-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <label className="font-medium text-slate-300">Monthly Income Change</label>
                <span className="tabular-nums font-semibold text-sky-300">
                  {incomeDelta >= 0 ? '+' : ''}{formatCurrency(incomeDelta, currency)}
                </span>
              </div>
              <input
                type="range"
                min={-30000}
                max={50000}
                step={2500}
                value={incomeDelta}
                onChange={(e) => setIncomeDelta(Number(e.target.value))}
                className="mt-1.5 w-full accent-sky-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  One-Time Purchase ({currency})
                </label>
                <input
                  type="number"
                  min={0}
                  step={5000}
                  value={purchaseAmount}
                  onChange={(e) => setPurchaseAmount(Math.max(0, Number(e.target.value) || 0))}
                  className="tabular-nums w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Purchase Month</label>
                <select
                  value={purchaseMonth}
                  onChange={(e) => setPurchaseMonth(Number(e.target.value))}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
                >
                  {Array.from({ length: horizonMonths }, (_, i) => i + 1).map((m) => (
                    <option key={m} value={m}>Month {m}</option>
                  ))}
                </select>
              </div>
            </div>

            {activeDebitRecurrings.length > 0 ? (
              <div>
                <p className="mb-1.5 text-xs font-medium text-slate-300">
                  Simulate Cancelling Subscriptions / Bills
                </p>
                <div className="max-h-28 space-y-1.5 overflow-y-auto rounded-xl border border-slate-800 bg-slate-950/70 p-2.5">
                  {activeDebitRecurrings.slice(0, 6).map((r) => {
                    const checked = cancelledIds.includes(r.id)
                    return (
                      <label key={r.id} className="flex cursor-pointer items-center justify-between text-xs text-slate-300">
                        <span className="flex items-center gap-2">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) => {
                              setCancelledIds((prev) =>
                                e.target.checked ? [...prev, r.id] : prev.filter((id) => id !== r.id),
                              )
                            }}
                            className="accent-emerald-500"
                          />
                          <span>{r.title}</span>
                        </span>
                        <span className="tabular-nums text-slate-400">
                          {formatCurrency(r.monthly_equivalent, currency)}/mo
                        </span>
                      </label>
                    )
                  })}
                </div>
              </div>
            ) : null}

            <button
              type="button"
              onClick={() => void handleSaveScenario()}
              disabled={savingScenario}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-4 py-2.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50"
            >
              <BookmarkPlus className="h-4 w-4" aria-hidden="true" />
              <span>{savingScenario ? 'Saving...' : 'Save Scenario'}</span>
            </button>
          </div>

          {/* Results Column */}
          <div className="space-y-5 lg:col-span-7">
            {/* Affordability Verdict */}
            {sim ? (
              <div
                className={[
                  'flex items-start gap-3 rounded-xl border p-4 text-sm',
                  sim.affordability_verdict === 'affordable'
                    ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-100'
                    : sim.affordability_verdict === 'tight'
                      ? 'border-amber-500/35 bg-amber-500/10 text-amber-100'
                      : 'border-rose-500/35 bg-rose-500/10 text-rose-100',
                ].join(' ')}
              >
                {sim.affordability_verdict === 'affordable' ? (
                  <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" aria-hidden="true" />
                ) : (
                  <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" aria-hidden="true" />
                )}
                <div>
                  <p className="font-semibold capitalize">Verdict: {sim.affordability_verdict}</p>
                  <p className="mt-0.5 text-xs opacity-90">{sim.affordability_reason}</p>
                </div>
              </div>
            ) : null}

            {/* Summary KPI comparison */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
                <p className="text-[11px] text-slate-400 uppercase">Simulated Monthly Savings</p>
                <p className="tabular-nums mt-1 text-lg font-semibold text-slate-50">
                  {sim ? formatCurrency(sim.simulated_monthly_savings, currency) : '—'}
                </p>
                <p className="tabular-nums text-xs text-slate-400">
                  Delta: {sim ? formatCurrency(sim.monthly_savings_delta, currency) : '—'}/mo
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
                <p className="text-[11px] text-slate-400 uppercase">{horizonMonths}M Total Savings</p>
                <p className="tabular-nums mt-1 text-lg font-semibold text-emerald-300">
                  {sim ? formatCurrency(sim.total_horizon_simulated_savings, currency) : '—'}
                </p>
                <p className="tabular-nums text-xs text-slate-400">
                  Baseline: {sim ? formatCompactCurrency(sim.total_horizon_baseline_savings, currency) : '—'}
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
                <p className="text-[11px] text-slate-400 uppercase">Projected End Balance</p>
                <p className="tabular-nums mt-1 text-lg font-semibold text-sky-300">
                  {sim ? formatCurrency(sim.end_balance_simulated, currency) : '—'}
                </p>
                <p className="tabular-nums text-xs text-slate-400">
                  Min: {sim ? formatCompactCurrency(sim.min_simulated_balance, currency) : '—'}
                </p>
              </div>
            </div>

            {/* Baseline vs Simulated Trajectory Chart */}
            <figure className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
              <figcaption className="mb-3 text-xs font-medium text-slate-300">
                Baseline vs. Simulated Balance Trajectory ({horizonMonths} Months)
              </figcaption>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                    <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                    <YAxis
                      tickFormatter={(v: number) => formatCompactCurrency(v, currency)}
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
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
                      formatter={(v: number, name: string) => [formatCurrency(v, currency), name]}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <ReferenceLine y={0} stroke="#f43f5e" strokeDasharray="4 4" />
                    <Line
                      type="monotone"
                      dataKey="baseline"
                      name="Baseline"
                      stroke="#64748b"
                      strokeWidth={2}
                      strokeDasharray="5 5"
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="simulated"
                      name="Simulated"
                      stroke="#10b981"
                      strokeWidth={2.5}
                      dot={{ r: 3, fill: '#10b981' }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </figure>

            {/* Goal Impact Table */}
            {sim && sim.goal_impacts.length > 0 ? (
              <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/50 p-3">
                <p className="mb-2 text-xs font-semibold text-slate-300">Impact on Financial Goals</p>
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th scope="col" className="py-1.5 pr-3">Goal</th>
                      <th scope="col" className="py-1.5 pr-3 text-right">Baseline ETA</th>
                      <th scope="col" className="py-1.5 pr-3 text-right">Simulated ETA</th>
                      <th scope="col" className="py-1.5 text-right">Change</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {sim.goal_impacts.map((gi) => (
                      <tr key={gi.goal_id}>
                        <td className="py-2 pr-3 font-medium text-slate-200">{gi.name}</td>
                        <td className="tabular-nums py-2 pr-3 text-right text-slate-400">
                          {gi.baseline_months !== null ? `${gi.baseline_months} mo` : '—'}
                        </td>
                        <td className="tabular-nums py-2 pr-3 text-right text-slate-100">
                          {gi.simulated_months !== null ? `${gi.simulated_months} mo` : 'Not feasible'}
                        </td>
                        <td className="tabular-nums py-2 text-right font-semibold">
                          {gi.months_delta !== null ? (
                            <span className={gi.months_delta < 0 ? 'text-emerald-300' : gi.months_delta > 0 ? 'text-rose-300' : 'text-slate-400'}>
                              {gi.months_delta > 0 ? '+' : ''}{gi.months_delta} mo
                            </span>
                          ) : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        </div>
      </section>

      {/* Saved Scenarios */}
      {(savedScenariosQuery.data ?? []).length > 0 ? (
        <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-base font-semibold text-slate-100">Saved Scenarios</h2>
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {savedScenariosQuery.data!.map((sc) => (
              <div
                key={sc.id}
                className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/70 p-4 text-xs"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-semibold text-slate-100">{sc.name}</h3>
                    <button
                      type="button"
                      onClick={() => void handleDeleteScenario(sc.id)}
                      aria-label={`Delete scenario ${sc.name}`}
                      className="text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <p className="mt-1.5 text-slate-400">{sc.results_summary_json.affordability_reason}</p>
                </div>
                <p className="tabular-nums mt-3 font-semibold text-emerald-300">
                  End Balance: {formatCurrency(sc.results_summary_json.end_balance_simulated ?? '0', currency)}
                </p>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      <GoalModal
        open={goalModalOpen}
        onClose={() => setGoalModalOpen(false)}
        onSaved={refreshGoals}
        currency={currency}
        editingGoal={editingGoal}
      />
    </div>
  )
}
