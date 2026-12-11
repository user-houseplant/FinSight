import { useId, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Download,
  HelpCircle,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react'
import { CsvUploadModal } from '../components/CsvUploadModal'
import { MLBenchmarkModal } from '../components/MLBenchmarkModal'
import { useAuth } from '../context/AuthContext'
import { apiRequest } from '../lib/api'
import { formatCurrency } from '../lib/format'
import type {
  AccountListResponse,
  Category,
  SeedDemoResponse,
  TransactionItem,
  TransactionListResponse,
} from '../types/api'

const TXN_TYPE_BADGES: Record<TransactionItem['txn_type'], { label: string; className: string }> = {
  income: { label: 'Income', className: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  expense: { label: 'Expense', className: 'bg-slate-800 text-slate-300 border-slate-700' },
  internal_transfer: { label: 'Transfer', className: 'bg-sky-500/15 text-sky-300 border-sky-500/30' },
  refund: { label: 'Refund', className: 'bg-teal-500/15 text-teal-300 border-teal-500/30' },
}

export function TransactionsPage() {
  const { user, refreshUser } = useAuth()
  const queryClient = useQueryClient()
  const searchInputId = useId()
  const tableCaptionId = useId()

  const [searchTerm, setSearchTerm] = useState('')
  const [accountFilter, setAccountFilter] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [typeFilter, setTypeFilter] = useState('')
  const [needsReviewOnly, setNeedsReviewOnly] = useState(false)
  const [page, setPage] = useState(1)
  const [applyToMerchant, setApplyToMerchant] = useState(true)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [benchmarkOpen, setBenchmarkOpen] = useState(false)
  const [expandedExplainId, setExpandedExplainId] = useState<string | null>(null)
  const [seedingDemo, setSeedingDemo] = useState(false)
  const [feedbackBanner, setFeedbackBanner] = useState<string | null>(null)

  const accountsQuery = useQuery({
    queryKey: ['accounts', user?.active_data_mode],
    queryFn: () => apiRequest<AccountListResponse>('/accounts'),
  })

  const categoriesQuery = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest<Category[]>('/categories'),
  })

  const queryParams = new URLSearchParams({
    page: String(page),
    page_size: '40',
  })
  if (searchTerm.trim()) queryParams.set('q', searchTerm.trim())
  if (accountFilter) queryParams.set('account_id', accountFilter)
  if (categoryFilter) queryParams.set('category_id', categoryFilter)
  if (typeFilter) queryParams.set('txn_type', typeFilter)
  if (needsReviewOnly) queryParams.set('needs_review', 'true')

  const txQuery = useQuery({
    queryKey: [
      'transactions',
      user?.active_data_mode,
      searchTerm,
      accountFilter,
      categoryFilter,
      typeFilter,
      needsReviewOnly,
      page,
    ],
    queryFn: () => apiRequest<TransactionListResponse>(`/transactions?${queryParams.toString()}`),
  })

  const currency = accountsQuery.data?.currency ?? user?.preferred_currency ?? 'INR'
  const isDemo = user?.active_data_mode === 'demo'

  async function handleCategoryChange(tx: TransactionItem, newCategoryId: string) {
    const res = await apiRequest<{ updated_similar_count: number }>(`/transactions/${tx.id}`, {
      method: 'PATCH',
      body: JSON.stringify({
        category_id: newCategoryId,
        apply_to_merchant: applyToMerchant,
      }),
    })
    if (res.updated_similar_count > 0 && tx.merchant) {
      setFeedbackBanner(
        `Saved rule for ${tx.merchant.canonical_name} and updated ${res.updated_similar_count} matching transaction(s).`,
      )
    } else {
      setFeedbackBanner('Transaction category updated.')
    }
    void queryClient.invalidateQueries({ queryKey: ['transactions'] })
  }

  async function handleSeedDemo() {
    setSeedingDemo(true)
    try {
      const res = await apiRequest<SeedDemoResponse>('/workspace/seed-demo', { method: 'POST' })
      await refreshUser()
      void queryClient.invalidateQueries({ queryKey: ['accounts'] })
      void queryClient.invalidateQueries({ queryKey: ['transactions'] })
      void queryClient.invalidateQueries({ queryKey: ['workspace-status'] })
      setFeedbackBanner(
        `Loaded ${res.transactions_created} realistic 12-month demo transactions across ${res.accounts_created} demo accounts.`,
      )
    } finally {
      setSeedingDemo(false)
    }
  }

  function handleExportCsv() {
    const data = txQuery.data?.items ?? []
    if (data.length === 0) return
    const headers = ['Date', 'Merchant', 'Clean Description', 'Type', 'Category', 'Amount']
    const rows = data.map((t) => [
      t.txn_date,
      t.merchant?.canonical_name ?? '',
      t.clean_description,
      t.txn_type,
      t.category?.name ?? 'Other',
      `${t.direction === 'debit' ? '-' : ''}${t.amount}`,
    ])
    const csv = [headers, ...rows]
      .map((r) => r.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(','))
      .join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `finsight_${user?.active_data_mode ?? 'real'}_page_${page}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  const totalPages = txQuery.data ? Math.max(1, Math.ceil(txQuery.data.total / txQuery.data.page_size)) : 1

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
            Transaction Ledger
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Normalized merchants, automatic type detection, and inline category overrides.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => setBenchmarkOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl border border-sky-500/40 bg-sky-500/10 px-3.5 py-2 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/20"
          >
            <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
            <span>ML Benchmark</span>
          </button>

          <button
            type="button"
            onClick={() => void handleSeedDemo()}
            disabled={seedingDemo}
            className="inline-flex items-center gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/20 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{seedingDemo ? 'Loading Demo...' : 'Load 12M Demo Dataset'}</span>
          </button>

          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!txQuery.data?.items.length}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-semibold text-slate-200 transition hover:bg-slate-800 disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Export View</span>
          </button>

          <button
            type="button"
            onClick={() => setUploadOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
          >
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Import CSV</span>
          </button>
        </div>
      </div>

      {feedbackBanner ? (
        <div
          role="status"
          className="flex items-center justify-between rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2.5 text-sm text-emerald-200"
        >
          <span>{feedbackBanner}</span>
          <button
            type="button"
            onClick={() => setFeedbackBanner(null)}
            className="text-xs font-semibold text-emerald-300 hover:underline"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {/* Search & Filters */}
      <search className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-5">
          <div className="lg:col-span-2">
            <label htmlFor={searchInputId} className="visually-hidden">
              Search merchant or narration
            </label>
            <div className="relative">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-500"
                aria-hidden="true"
              />
              <input
                id={searchInputId}
                type="search"
                value={searchTerm}
                onChange={(e) => {
                  setSearchTerm(e.target.value)
                  setPage(1)
                }}
                placeholder="Search merchant or raw bank narration..."
                className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2 pr-3 pl-9 text-sm text-slate-100 placeholder:text-slate-500"
              />
            </div>
          </div>

          <select
            aria-label="Filter by account"
            value={accountFilter}
            onChange={(e) => {
              setAccountFilter(e.target.value)
              setPage(1)
            }}
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          >
            <option value="">All Accounts</option>
            {accountsQuery.data?.accounts.map((acc) => (
              <option key={acc.id} value={acc.id}>
                {acc.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value)
              setPage(1)
            }}
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          >
            <option value="">All Categories</option>
            {categoriesQuery.data?.map((cat) => (
              <option key={cat.id} value={cat.id}>
                {cat.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by transaction type"
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value)
              setPage(1)
            }}
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          >
            <option value="">All Types</option>
            <option value="expense">Expense</option>
            <option value="income">Income</option>
            <option value="internal_transfer">Transfer</option>
            <option value="refund">Refund</option>
          </select>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 pt-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                setNeedsReviewOnly((prev) => !prev)
                setPage(1)
              }}
              aria-pressed={needsReviewOnly}
              className={[
                'inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-medium transition',
                needsReviewOnly
                  ? 'border-amber-500 bg-amber-500/20 text-amber-200'
                  : 'border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-600',
              ].join(' ')}
            >
              <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Needs Review ({txQuery.data?.needs_review_count ?? 0})</span>
            </button>

            <label className="inline-flex cursor-pointer items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={applyToMerchant}
                onChange={(e) => setApplyToMerchant(e.target.checked)}
                className="accent-emerald-500"
              />
              <span>Remember category edits for all transactions from the same merchant</span>
            </label>
          </div>

          <span className="tabular-nums text-slate-400">
            {txQuery.data?.total ?? 0} transaction(s) in {isDemo ? 'Demo' : 'Live'} mode
          </span>
        </div>
      </search>

      {/* Transactions Table */}
      <div
        tabIndex={0}
        role="region"
        aria-labelledby={tableCaptionId}
        className="max-h-[65vh] overflow-auto rounded-2xl border border-slate-800 bg-slate-900/60"
      >
        <table className="w-full border-collapse text-left text-sm">
          <caption id={tableCaptionId} className="visually-hidden">
            Normalized transaction ledger
          </caption>
          <thead className="sticky top-0 z-10 border-b border-slate-800 bg-slate-950/95 text-xs tracking-wide text-slate-400 uppercase backdrop-blur">
            <tr>
              <th scope="col" className="px-4 py-3 font-semibold">Date</th>
              <th scope="col" className="px-4 py-3 font-semibold">Merchant & Narration</th>
              <th scope="col" className="px-4 py-3 font-semibold">Type</th>
              <th scope="col" className="px-4 py-3 font-semibold">Category</th>
              <th scope="col" className="px-4 py-3 font-semibold">Confidence</th>
              <th scope="col" className="px-4 py-3 text-right font-semibold">Amount</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {txQuery.isLoading ? (
              <tr>
                <td colSpan={6} className="px-4 py-10 text-center text-slate-400">
                  Loading transactions...
                </td>
              </tr>
            ) : txQuery.data && txQuery.data.items.length > 0 ? (
              txQuery.data.items.map((tx) => {
                const badge = TXN_TYPE_BADGES[tx.txn_type]
                const isLowConf =
                  !tx.is_category_overridden &&
                  tx.prediction_confidence !== null &&
                  tx.prediction_confidence < 0.65

                return (
                  <tr key={tx.id} className="transition hover:bg-slate-800/35">
                    <td className="tabular-nums px-4 py-3 text-xs text-slate-400 whitespace-nowrap">
                      {tx.txn_date}
                    </td>
                    <td className="max-w-md px-4 py-3">
                      <div className="flex items-center gap-2">
                        <p className="font-medium text-slate-100">
                          {tx.merchant?.canonical_name ?? tx.clean_description}
                        </p>
                        {tx.metadata_json?.explanation ? (
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedExplainId((prev) => (prev === tx.id ? null : tx.id))
                            }
                            aria-expanded={expandedExplainId === tx.id}
                            aria-label={`Explain category for ${tx.merchant?.canonical_name ?? tx.clean_description}`}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-[10px] font-medium text-slate-400 hover:border-sky-500/40 hover:text-sky-300"
                          >
                            <HelpCircle className="h-3 w-3" aria-hidden="true" />
                            <span>Why</span>
                          </button>
                        ) : null}
                      </div>
                      <p className="truncate text-xs text-slate-500" title={tx.raw_description}>
                        {tx.raw_description}
                      </p>
                      {expandedExplainId === tx.id && tx.metadata_json ? (
                        <div className="mt-2 rounded-lg border border-sky-500/30 bg-sky-950/25 px-2.5 py-2 text-xs text-slate-200">
                          <p className="font-medium text-sky-200">
                            {tx.metadata_json.explanation}
                          </p>
                          {tx.metadata_json.top_factors && tx.metadata_json.top_factors.length > 0 ? (
                            <div className="mt-1.5 flex flex-wrap gap-1.5">
                              {tx.metadata_json.top_factors.map((f, i) => (
                                <span
                                  key={i}
                                  className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-300"
                                >
                                  {f.feature} (+{f.contribution})
                                </span>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <span
                        className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${badge.className}`}
                      >
                        {badge.label}
                      </span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <select
                        aria-label={`Category for ${tx.merchant?.canonical_name ?? tx.clean_description}`}
                        value={tx.category?.id ?? ''}
                        onChange={(e) => void handleCategoryChange(tx, e.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                      >
                        {categoriesQuery.data?.map((cat) => (
                          <option key={cat.id} value={cat.id}>
                            {cat.name}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-4 py-3 text-xs whitespace-nowrap">
                      {tx.is_category_overridden ? (
                        <span className="inline-flex items-center gap-1 text-emerald-300">
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Verified</span>
                        </span>
                      ) : isLowConf ? (
                        <span className="inline-flex items-center gap-1 text-amber-300">
                          <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Review ({Math.round((tx.prediction_confidence ?? 0) * 100)}%)</span>
                        </span>
                      ) : (
                        <span className="tabular-nums text-slate-400">
                          {Math.round((tx.prediction_confidence ?? 0.9) * 100)}%
                        </span>
                      )}
                    </td>
                    <td
                      className={[
                        'tabular-nums px-4 py-3 text-right font-semibold whitespace-nowrap',
                        tx.txn_type === 'internal_transfer'
                          ? 'text-slate-400'
                          : tx.direction === 'credit'
                            ? 'text-emerald-400'
                            : 'text-slate-100',
                      ].join(' ')}
                    >
                      {tx.direction === 'credit' ? '+' : '-'}
                      {formatCurrency(tx.amount, currency)}
                    </td>
                  </tr>
                )
              })
            ) : (
              <tr>
                <td colSpan={6} className="px-4 py-12 text-center">
                  <p className="text-sm font-medium text-slate-200">No transactions found</p>
                  <p className="mt-1 text-xs text-slate-400">
                    Import a bank CSV statement or click "Load 12M Demo Dataset" to explore normalized transactions.
                  </p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {totalPages > 1 ? (
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      ) : null}

      <CsvUploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        accounts={accountsQuery.data?.accounts ?? []}
        onImported={() => {
          void queryClient.invalidateQueries({ queryKey: ['transactions'] })
          void queryClient.invalidateQueries({ queryKey: ['accounts'] })
          void queryClient.invalidateQueries({ queryKey: ['workspace-status'] })
          void queryClient.invalidateQueries({ queryKey: ['upload-batches'] })
        }}
      />

      <MLBenchmarkModal open={benchmarkOpen} onClose={() => setBenchmarkOpen(false)} />
    </div>
  )
}
