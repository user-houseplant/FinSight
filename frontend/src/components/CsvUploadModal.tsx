import { useEffect, useId, useState, type ChangeEvent, type FormEvent } from 'react'
import { CheckCircle2, FileSpreadsheet, Upload } from 'lucide-react'
import { ModalDialog } from './ModalDialog'
import { apiRequest, ApiError } from '../lib/api'
import type {
  Account,
  ColumnMapping,
  UploadCommitResponse,
  UploadPreviewResponse,
} from '../types/api'

interface CsvUploadModalProps {
  open: boolean
  onClose: () => void
  accounts: Account[]
  onImported: () => void
}

export function CsvUploadModal({ open, onClose, accounts, onImported }: CsvUploadModalProps) {
  const accountSelectId = useId()
  const fileInputId = useId()

  const [selectedAccountId, setSelectedAccountId] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<UploadPreviewResponse | null>(null)
  const [mapping, setMapping] = useState<ColumnMapping | null>(null)
  const [commitResult, setCommitResult] = useState<UploadCommitResponse | null>(null)
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [committing, setCommitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (open) {
      setFile(null)
      setPreview(null)
      setMapping(null)
      setCommitResult(null)
      setError(null)
      setSelectedAccountId(accounts[0]?.id ?? '')
    }
  }, [open, accounts])

  async function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const picked = e.target.files?.[0]
    if (!picked) return
    setFile(picked)
    setError(null)
    setCommitResult(null)
    setLoadingPreview(true)

    try {
      const formData = new FormData()
      formData.append('file', picked)
      const res = await apiRequest<UploadPreviewResponse>('/uploads/preview', {
        method: 'POST',
        body: formData,
      })
      setPreview(res)
      setMapping(res.inferred_mapping)
    } catch (err) {
      setPreview(null)
      setMapping(null)
      setError(err instanceof ApiError ? err.message : 'Unable to parse CSV file')
    } finally {
      setLoadingPreview(false)
    }
  }

  async function handleCommit(e: FormEvent) {
    e.preventDefault()
    if (!file || !mapping || !selectedAccountId) {
      setError('Select a target account and a valid CSV file first.')
      return
    }
    setCommitting(true)
    setError(null)

    try {
      const formData = new FormData()
      formData.append('account_id', selectedAccountId)
      formData.append('mapping_json', JSON.stringify(mapping))
      formData.append('file', file)

      const result = await apiRequest<UploadCommitResponse>('/uploads/commit', {
        method: 'POST',
        body: formData,
      })
      setCommitResult(result)
      onImported()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to import CSV transactions')
    } finally {
      setCommitting(false)
    }
  }

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      size="lg"
      title="Import Bank Statement CSV"
      description="Upload a CSV statement to normalize merchants, deduplicate overlapping rows, and classify transactions."
    >
      {accounts.length === 0 ? (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
          Create at least one financial account on the Overview page before importing statements.
        </div>
      ) : commitResult ? (
        <div className="space-y-4">
          <div className="flex items-start gap-3 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" aria-hidden="true" />
            <div className="text-sm">
              <p className="font-semibold text-emerald-200">Import completed for {commitResult.filename}</p>
              <p className="mt-1 text-slate-300">
                Inserted <strong className="text-slate-50">{commitResult.inserted_rows}</strong> new transaction(s) and skipped{' '}
                <strong className="text-slate-50">{commitResult.duplicate_rows}</strong> duplicate(s).
              </p>
            </div>
          </div>

          {commitResult.skipped_warnings.length > 0 ? (
            <div className="rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-slate-400">
              <p className="font-semibold text-slate-300">Row warnings:</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {commitResult.skipped_warnings.slice(0, 5).map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="flex justify-end">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400"
            >
              Done
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleCommit} className="space-y-5">
          {error ? (
            <div role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">
              {error}
            </div>
          ) : null}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor={accountSelectId} className="mb-1.5 block text-sm font-medium text-slate-200">
                Target Account
              </label>
              <select
                id={accountSelectId}
                value={selectedAccountId}
                onChange={(e) => setSelectedAccountId(e.target.value)}
                className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
              >
                {accounts.map((acc) => (
                  <option key={acc.id} value={acc.id}>
                    {acc.name} ({acc.currency})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor={fileInputId} className="mb-1.5 block text-sm font-medium text-slate-200">
                CSV Statement File
              </label>
              <label
                htmlFor={fileInputId}
                className="flex min-h-[44px] cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-slate-600 bg-slate-950 px-3.5 py-2 text-sm text-slate-300 transition hover:border-emerald-500/60 hover:text-emerald-300"
              >
                <FileSpreadsheet className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{file ? file.name : 'Choose .csv file (max 10 MB)'}</span>
                <input
                  id={fileInputId}
                  type="file"
                  accept=".csv,text/csv"
                  onChange={handleFileChange}
                  className="visually-hidden"
                />
              </label>
            </div>
          </div>

          {loadingPreview ? (
            <p className="text-sm text-slate-400">Analyzing CSV columns and bank format...</p>
          ) : null}

          {preview && mapping ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-xs">
                <span className="text-slate-300">
                  Detected format:{' '}
                  <strong className="text-emerald-300">{preview.bank_format}</strong>
                </span>
                <span className="text-slate-400">{preview.total_rows} rows detected</span>
              </div>

              <fieldset className="grid grid-cols-2 gap-3 rounded-xl border border-slate-800 p-3.5 sm:grid-cols-3">
                <legend className="px-1 text-xs font-semibold text-slate-300">Column Mapping</legend>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Date Column</label>
                  <select
                    value={mapping.date_col}
                    onChange={(e) => setMapping({ ...mapping, date_col: e.target.value })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs text-slate-400">Description Column</label>
                  <select
                    value={mapping.description_col}
                    onChange={(e) => setMapping({ ...mapping, description_col: e.target.value })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs text-slate-400">Signed Amount</label>
                  <select
                    value={mapping.amount_col ?? ''}
                    onChange={(e) => setMapping({ ...mapping, amount_col: e.target.value || null })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">None (Use Debit/Credit)</option>
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs text-slate-400">Debit / Withdrawal</label>
                  <select
                    value={mapping.debit_col ?? ''}
                    onChange={(e) => setMapping({ ...mapping, debit_col: e.target.value || null })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">None</option>
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs text-slate-400">Credit / Deposit</label>
                  <select
                    value={mapping.credit_col ?? ''}
                    onChange={(e) => setMapping({ ...mapping, credit_col: e.target.value || null })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">None</option>
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs text-slate-400">Closing Balance</label>
                  <select
                    value={mapping.balance_col ?? ''}
                    onChange={(e) => setMapping({ ...mapping, balance_col: e.target.value || null })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">None</option>
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
              </fieldset>

              {/* Sample Preview Table */}
              <div className="max-h-48 overflow-auto rounded-xl border border-slate-800">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-slate-950 text-slate-400">
                    <tr>
                      {preview.columns.map((col) => (
                        <th key={col} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {preview.sample_rows.slice(0, 5).map((row, idx) => (
                      <tr key={idx} className="bg-slate-900/40">
                        {preview.columns.map((col) => (
                          <td key={col} className="px-3 py-1.5 text-slate-300 whitespace-nowrap">
                            {row[col] || '—'}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          <div className="flex justify-end gap-3 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-700 px-4 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={committing || !preview}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              <Upload className="h-4 w-4" aria-hidden="true" />
              <span>{committing ? 'Importing...' : 'Import Transactions'}</span>
            </button>
          </div>
        </form>
      )}
    </ModalDialog>
  )
}
