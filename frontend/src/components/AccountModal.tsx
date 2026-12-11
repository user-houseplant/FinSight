import { useEffect, useId, useState, type FormEvent } from 'react'
import { ModalDialog } from './ModalDialog'
import { apiRequest, ApiError } from '../lib/api'
import type { Account } from '../types/api'

interface AccountModalProps {
  open: boolean
  onClose: () => void
  onSaved: () => void
  defaultCurrency: string
  editingAccount?: Account | null
}

export function AccountModal({
  open,
  onClose,
  onSaved,
  defaultCurrency,
  editingAccount,
}: AccountModalProps) {
  const nameId = useId()
  const typeId = useId()
  const institutionId = useId()
  const balanceId = useId()

  const [name, setName] = useState('')
  const [accountType, setAccountType] = useState<Account['account_type']>('savings')
  const [institution, setInstitution] = useState('')
  const [balance, setBalance] = useState('0.00')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (editingAccount) {
      setName(editingAccount.name)
      setAccountType(editingAccount.account_type)
      setInstitution(editingAccount.institution ?? '')
      setBalance(editingAccount.current_balance)
    } else {
      setName('')
      setAccountType('savings')
      setInstitution('')
      setBalance('0.00')
    }
    setError(null)
  }, [editingAccount, open])

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    if (!form.checkValidity()) {
      const firstInvalid = form.querySelector<HTMLElement>(':invalid')
      firstInvalid?.focus()
      return
    }

    setSubmitting(true)
    setError(null)
    try {
      if (editingAccount) {
        await apiRequest(`/accounts/${editingAccount.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            name,
            account_type: accountType,
            institution: institution || null,
            current_balance: balance,
          }),
        })
      } else {
        await apiRequest('/accounts', {
          method: 'POST',
          body: JSON.stringify({
            name,
            account_type: accountType,
            institution: institution || null,
            currency: defaultCurrency,
            current_balance: balance,
          }),
        })
      }
      onSaved()
      onClose()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to save account')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title={editingAccount ? 'Edit Account' : 'Add Financial Account'}
      description="Logical accounts anchor your balance projections without storing bank credentials."
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {error ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200"
          >
            {error}
          </div>
        ) : null}

        <div>
          <label htmlFor={nameId} className="mb-1.5 block text-sm font-medium text-slate-200">
            Account Name <span aria-hidden="true" className="text-rose-400">*</span>
          </label>
          <input
            id={nameId}
            name="name"
            type="text"
            required
            maxLength={120}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., HDFC Primary Savings"
            className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100 placeholder:text-slate-500"
          />
          <p className="fs-error-msg mt-1 text-xs text-rose-300">
            Enter an account name (1–120 characters).
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={typeId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Account Type
            </label>
            <select
              id={typeId}
              name="account_type"
              value={accountType}
              onChange={(e) => setAccountType(e.target.value as Account['account_type'])}
              className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100"
            >
              <option value="savings">Savings</option>
              <option value="checking">Checking / Current</option>
              <option value="credit_card">Credit Card</option>
              <option value="wallet">Wallet / UPI</option>
            </select>
          </div>

          <div>
            <label htmlFor={institutionId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Institution (Optional)
            </label>
            <input
              id={institutionId}
              name="institution"
              type="text"
              maxLength={120}
              value={institution}
              onChange={(e) => setInstitution(e.target.value)}
              placeholder="e.g., HDFC Bank"
              className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100 placeholder:text-slate-500"
            />
          </div>
        </div>

        <div>
          <label htmlFor={balanceId} className="mb-1.5 block text-sm font-medium text-slate-200">
            Current Balance ({defaultCurrency})
          </label>
          <input
            id={balanceId}
            name="current_balance"
            type="text"
            inputMode="decimal"
            required
            pattern="^-?\d+(\.\d{1,2})?$"
            value={balance}
            onChange={(e) => setBalance(e.target.value)}
            className="fs-input tabular-nums w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100"
          />
          <p className="fs-error-msg mt-1 text-xs text-rose-300">
            Enter a valid amount with up to 2 decimal places (e.g., 125000.00).
          </p>
        </div>

        <div className="flex items-center justify-end gap-3 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-300 transition hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-60"
          >
            {submitting ? 'Saving...' : editingAccount ? 'Save Changes' : 'Create Account'}
          </button>
        </div>
      </form>
    </ModalDialog>
  )
}
