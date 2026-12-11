import { useId, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Trash2 } from 'lucide-react'
import { ModalDialog } from '../components/ModalDialog'
import { useAuth } from '../context/AuthContext'
import { apiRequest, ApiError } from '../lib/api'
import { formatAccountType, formatCurrency } from '../lib/format'
import type { AccountListResponse, PurgeDataResponse, UploadBatch, WorkspaceStatus } from '../types/api'

export function DataPrivacyPage() {
  const { user, switchDataMode } = useAuth()
  const queryClient = useQueryClient()
  const confirmId = useId()

  const [purgeOpen, setPurgeOpen] = useState(false)
  const [confirmText, setConfirmText] = useState('')
  const [purging, setPurging] = useState(false)
  const [purgeResult, setPurgeResult] = useState<string | null>(null)
  const [purgeError, setPurgeError] = useState<string | null>(null)

  const statusQuery = useQuery({
    queryKey: ['workspace-status', user?.active_data_mode],
    queryFn: () => apiRequest<WorkspaceStatus>('/workspace/status'),
  })

  const accountsQuery = useQuery({
    queryKey: ['accounts', user?.active_data_mode],
    queryFn: () => apiRequest<AccountListResponse>('/accounts'),
  })

  const batchesQuery = useQuery({
    queryKey: ['upload-batches', user?.active_data_mode],
    queryFn: () => apiRequest<UploadBatch[]>('/uploads'),
  })

  async function handleDeleteAccount(accountId: string) {
    await apiRequest<void>(`/accounts/${accountId}`, { method: 'DELETE' })
    void queryClient.invalidateQueries({ queryKey: ['accounts'] })
    void queryClient.invalidateQueries({ queryKey: ['workspace-status'] })
  }

  async function handleDeleteBatch(batchId: string) {
    await apiRequest<void>(`/uploads/${batchId}`, { method: 'DELETE' })
    void queryClient.invalidateQueries({ queryKey: ['upload-batches'] })
    void queryClient.invalidateQueries({ queryKey: ['transactions'] })
    void queryClient.invalidateQueries({ queryKey: ['workspace-status'] })
  }

  async function handlePurge(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (confirmText !== 'DELETE_MY_DATA') {
      setPurgeError('Type DELETE_MY_DATA exactly to confirm.')
      return
    }
    setPurging(true)
    setPurgeError(null)
    try {
      const res = await apiRequest<PurgeDataResponse>('/workspace/purge-real-data', {
        method: 'DELETE',
        body: JSON.stringify({ confirm: 'DELETE_MY_DATA' }),
      })
      setPurgeResult(
        `Deleted ${res.deleted_accounts} account(s), ${res.deleted_batches} batch(es), and ${res.deleted_transactions} transaction(s).`,
      )
      setConfirmText('')
      setPurgeOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['accounts'] })
      void queryClient.invalidateQueries({ queryKey: ['workspace-status'] })
    } catch (err) {
      setPurgeError(err instanceof ApiError ? err.message : 'Unable to purge data')
    } finally {
      setPurging(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-50">Data & Privacy Controls</h1>
        <p className="mt-1 text-sm text-slate-400">
          Manage workspace isolation, linked logical accounts, and permanent data deletion.
        </p>
      </div>

      {purgeResult ? (
        <div
          role="status"
          className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200"
        >
          {purgeResult}
        </div>
      ) : null}

      {/* Workspace Mode */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 className="text-base font-semibold text-slate-100">Workspace Data Mode</h2>
        <p className="mt-1 text-sm text-slate-400">
          Demo data and your uploaded real bank statements are strictly separated in PostgreSQL.
        </p>

        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => void switchDataMode('real')}
            aria-pressed={user?.active_data_mode === 'real'}
            className={[
              'rounded-xl border px-4 py-2.5 text-sm font-medium transition',
              user?.active_data_mode === 'real'
                ? 'border-emerald-500 bg-emerald-500/15 text-emerald-200'
                : 'border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-600',
            ].join(' ')}
          >
            Live Workspace ({statusQuery.data?.real_account_count ?? 0} accounts)
          </button>

          <button
            type="button"
            onClick={() => void switchDataMode('demo')}
            aria-pressed={user?.active_data_mode === 'demo'}
            className={[
              'rounded-xl border px-4 py-2.5 text-sm font-medium transition',
              user?.active_data_mode === 'demo'
                ? 'border-amber-500 bg-amber-500/15 text-amber-200'
                : 'border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-600',
            ].join(' ')}
          >
            Demo Workspace ({statusQuery.data?.demo_account_count ?? 0} accounts)
          </button>
        </div>
      </section>

      {/* Account Table */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 className="text-base font-semibold text-slate-100">
          Active Accounts ({user?.active_data_mode === 'demo' ? 'Demo' : 'Live'})
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs tracking-wide text-slate-400 uppercase">
                <th scope="col" className="py-3 pr-4">Account</th>
                <th scope="col" className="py-3 pr-4">Type</th>
                <th scope="col" className="py-3 pr-4">Balance</th>
                <th scope="col" className="py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {accountsQuery.data?.accounts.map((acc) => (
                <tr key={acc.id}>
                  <td className="py-3 pr-4 font-medium text-slate-100">
                    {acc.name}
                    {acc.institution ? (
                      <span className="ml-2 text-xs text-slate-400">({acc.institution})</span>
                    ) : null}
                  </td>
                  <td className="py-3 pr-4 text-slate-300">{formatAccountType(acc.account_type)}</td>
                  <td className="tabular-nums py-3 pr-4 font-medium text-slate-100">
                    {formatCurrency(acc.current_balance, acc.currency)}
                  </td>
                  <td className="py-3 text-right">
                    <button
                      type="button"
                      onClick={() => void handleDeleteAccount(acc.id)}
                      className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/15"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Delete</span>
                    </button>
                  </td>
                </tr>
              ))}
              {accountsQuery.data?.accounts.length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-sm text-slate-400">
                    No accounts in this workspace mode.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>

      {/* Upload Batches */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 className="text-base font-semibold text-slate-100">
          CSV Upload History ({user?.active_data_mode === 'demo' ? 'Demo' : 'Live'})
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          Deleting a batch removes only the transactions imported by that CSV upload.
        </p>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs tracking-wide text-slate-400 uppercase">
                <th scope="col" className="py-3 pr-4">File</th>
                <th scope="col" className="py-3 pr-4">Format</th>
                <th scope="col" className="py-3 pr-4">Inserted / Duplicates</th>
                <th scope="col" className="py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {batchesQuery.data?.map((batch) => (
                <tr key={batch.id}>
                  <td className="py-3 pr-4 font-medium text-slate-100">{batch.filename}</td>
                  <td className="py-3 pr-4 text-xs text-slate-400">{batch.bank_format ?? 'generic'}</td>
                  <td className="tabular-nums py-3 pr-4 text-xs text-slate-300">
                    {batch.inserted_rows} inserted · {batch.duplicate_rows} skipped
                  </td>
                  <td className="py-3 text-right">
                    <button
                      type="button"
                      onClick={() => void handleDeleteBatch(batch.id)}
                      className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/15"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Delete Batch</span>
                    </button>
                  </td>
                </tr>
              ))}
              {batchesQuery.data?.length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-sm text-slate-400">
                    No CSV uploads in this workspace mode.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>

      {/* Danger Zone */}
      <section className="rounded-2xl border border-rose-500/30 bg-rose-950/15 p-6">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" aria-hidden="true" />
          <div className="flex-1">
            <h2 className="text-base font-semibold text-rose-200">Delete Uploaded Financial Data</h2>
            <p className="mt-1 text-sm text-slate-300">
              Permanently erase all live accounts, uploaded CSV batches, transactions, recurring rules, forecasts, and insights for your user profile. Demo data is unaffected.
            </p>
            <button
              type="button"
              onClick={() => {
                setPurgeError(null)
                setConfirmText('')
                setPurgeOpen(true)
              }}
              className="mt-4 inline-flex items-center gap-2 rounded-xl border border-rose-500/50 bg-rose-500/20 px-4 py-2 text-sm font-semibold text-rose-100 transition hover:bg-rose-500/30"
            >
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              <span>Purge All Live Financial Data</span>
            </button>
          </div>
        </div>
      </section>

      <ModalDialog
        open={purgeOpen}
        onClose={() => setPurgeOpen(false)}
        title="Confirm Permanent Deletion"
        description="This action permanently deletes all live financial records and cannot be undone."
      >
        <form onSubmit={handlePurge} className="space-y-4">
          {purgeError ? (
            <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">
              {purgeError}
            </div>
          ) : null}

          <div>
            <label htmlFor={confirmId} className="mb-1.5 block text-sm font-medium text-slate-200">
              Type <code className="rounded bg-slate-800 px-1.5 py-0.5 text-rose-300">DELETE_MY_DATA</code> to confirm
            </label>
            <input
              id={confirmId}
              type="text"
              required
              autoFocus
              value={confirmText}
              onChange={(e) => setConfirmText(e.target.value)}
              className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={() => setPurgeOpen(false)}
              className="rounded-xl border border-slate-700 px-4 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={purging}
              className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-500 disabled:opacity-60"
            >
              {purging ? 'Deleting...' : 'Permanently Delete'}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  )
}
