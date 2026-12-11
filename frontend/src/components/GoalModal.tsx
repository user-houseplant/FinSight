import { useEffect, useId, useState, type FormEvent } from 'react'
import { ModalDialog } from './ModalDialog'
import { apiRequest, ApiError } from '../lib/api'
import type { FinancialGoalItem } from '../types/api'

interface GoalModalProps {
  open: boolean
  onClose: () => void
  onSaved: () => void
  currency: string
  editingGoal?: FinancialGoalItem | null
}

export function GoalModal({ open, onClose, onSaved, currency, editingGoal }: GoalModalProps) {
  const nameId = useId()
  const targetId = useId()
  const currentId = useId()
  const contribId = useId()
  const dateId = useId()

  const [name, setName] = useState('')
  const [targetAmount, setTargetAmount] = useState('100000')
  const [currentAmount, setCurrentAmount] = useState('0')
  const [monthlyContrib, setMonthlyContrib] = useState('15000')
  const [targetDate, setTargetDate] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (editingGoal) {
      setName(editingGoal.name)
      setTargetAmount(editingGoal.target_amount)
      setCurrentAmount(editingGoal.current_amount)
      setMonthlyContrib(editingGoal.monthly_contribution)
      setTargetDate(editingGoal.target_date ?? '')
    } else {
      setName('')
      setTargetAmount('100000')
      setCurrentAmount('0')
      setMonthlyContrib('15000')
      setTargetDate('')
    }
    setError(null)
  }, [editingGoal, open])

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!e.currentTarget.checkValidity()) {
      e.currentTarget.querySelector<HTMLElement>(':invalid')?.focus()
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const body = {
        name,
        target_amount: targetAmount,
        current_amount: currentAmount,
        monthly_contribution: monthlyContrib,
        target_date: targetDate || null,
      }
      if (editingGoal) {
        await apiRequest(`/goals/${editingGoal.id}`, {
          method: 'PATCH',
          body: JSON.stringify(body),
        })
      } else {
        await apiRequest('/goals', {
          method: 'POST',
          body: JSON.stringify(body),
        })
      }
      onSaved()
      onClose()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to save goal')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title={editingGoal ? 'Edit Savings Goal' : 'Create Financial Goal'}
      description="Track progress and evaluate feasibility against your actual savings velocity."
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {error ? (
          <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">
            {error}
          </div>
        ) : null}

        <div>
          <label htmlFor={nameId} className="mb-1.5 block text-sm font-medium text-slate-200">
            Goal Name <span aria-hidden="true" className="text-rose-400">*</span>
          </label>
          <input
            id={nameId}
            type="text"
            required
            maxLength={160}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., Emergency Fund"
            className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-slate-100"
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor={targetId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Target Amount ({currency})
            </label>
            <input
              id={targetId}
              type="text"
              inputMode="decimal"
              required
              pattern="^\d+(\.\d{1,2})?$"
              value={targetAmount}
              onChange={(e) => setTargetAmount(e.target.value)}
              className="fs-input tabular-nums w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-slate-100"
            />
          </div>

          <div>
            <label htmlFor={currentId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Saved So Far ({currency})
            </label>
            <input
              id={currentId}
              type="text"
              inputMode="decimal"
              required
              pattern="^\d+(\.\d{1,2})?$"
              value={currentAmount}
              onChange={(e) => setCurrentAmount(e.target.value)}
              className="fs-input tabular-nums w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-slate-100"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor={contribId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Monthly Contribution ({currency})
            </label>
            <input
              id={contribId}
              type="text"
              inputMode="decimal"
              required
              pattern="^\d+(\.\d{1,2})?$"
              value={monthlyContrib}
              onChange={(e) => setMonthlyContrib(e.target.value)}
              className="fs-input tabular-nums w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-slate-100"
            />
          </div>

          <div>
            <label htmlFor={dateId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Target Date (Optional)
            </label>
            <input
              id={dateId}
              type="date"
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-slate-100"
            />
          </div>
        </div>

        <div className="flex justify-end gap-3 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-slate-700 px-4 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-60"
          >
            {submitting ? 'Saving...' : editingGoal ? 'Save Goal' : 'Create Goal'}
          </button>
        </div>
      </form>
    </ModalDialog>
  )
}
