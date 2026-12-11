import type { Account } from '../types/api'

export type MonthsWindow = 3 | 6 | 12 | null

interface AnalyticsControlsProps {
  months: MonthsWindow
  onMonthsChange: (m: MonthsWindow) => void
  accountId: string
  onAccountChange: (id: string) => void
  accounts: Account[]
}

const WINDOW_OPTIONS: { label: string; value: MonthsWindow }[] = [
  { label: '3M', value: 3 },
  { label: '6M', value: 6 },
  { label: '12M', value: 12 },
  { label: 'All', value: null },
]

export function AnalyticsControls({
  months,
  onMonthsChange,
  accountId,
  onAccountChange,
  accounts,
}: AnalyticsControlsProps) {
  return (
    <div className="flex flex-wrap items-center gap-2.5">
      <div
        role="group"
        aria-label="Analysis time window"
        className="inline-flex rounded-xl border border-slate-800 bg-slate-900 p-1"
      >
        {WINDOW_OPTIONS.map((opt) => {
          const active = months === opt.value
          return (
            <button
              key={opt.label}
              type="button"
              onClick={() => onMonthsChange(opt.value)}
              aria-pressed={active}
              className={[
                'rounded-lg px-3 py-1.5 text-xs font-semibold transition',
                active
                  ? 'bg-emerald-500 text-slate-950'
                  : 'text-slate-400 hover:text-slate-100',
              ].join(' ')}
            >
              {opt.label}
            </button>
          )
        })}
      </div>

      <select
        aria-label="Filter analytics by account"
        value={accountId}
        onChange={(e) => onAccountChange(e.target.value)}
        className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200"
      >
        <option value="">All Accounts</option>
        {accounts.map((acc) => (
          <option key={acc.id} value={acc.id}>
            {acc.name}
          </option>
        ))}
      </select>
    </div>
  )
}
