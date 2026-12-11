import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Award, Cpu, RefreshCw } from 'lucide-react'
import { ModalDialog } from './ModalDialog'
import { apiRequest } from '../lib/api'
import type { CategorizationReportResponse } from '../types/api'

interface MLBenchmarkModalProps {
  open: boolean
  onClose: () => void
}

export function MLBenchmarkModal({ open, onClose }: MLBenchmarkModalProps) {
  const queryClient = useQueryClient()
  const [reclassifying, setReclassifying] = useState(false)
  const [reclassMsg, setReclassMsg] = useState<string | null>(null)

  const reportQuery = useQuery({
    queryKey: ['ml-categorization-report'],
    queryFn: () => apiRequest<CategorizationReportResponse>('/ml/categorization-report'),
    enabled: open,
  })

  async function handleReclassify() {
    setReclassifying(true)
    setReclassMsg(null)
    try {
      const res = await apiRequest<{ reclassified_count: number }>(
        '/transactions/reclassify-unverified',
        { method: 'POST' },
      )
      setReclassMsg(`Re-evaluated ${res.reclassified_count} unverified transaction(s).`)
      void queryClient.invalidateQueries({ queryKey: ['transactions'] })
      void queryClient.invalidateQueries({ queryKey: ['ml-categorization-report'] })
    } finally {
      setReclassifying(false)
    }
  }

  const benchmark = reportQuery.data?.benchmark
  const feedback = reportQuery.data?.workspace_feedback

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      size="lg"
      title="ML Categorization Benchmark & Explainability"
      description="Unbiased 5-fold StratifiedGroupKFold evaluation grouped by merchant so models are tested strictly on unseen merchants."
    >
      {reportQuery.isLoading ? (
        <p className="text-sm text-slate-400">Loading model evaluation report...</p>
      ) : benchmark ? (
        <div className="space-y-5">
          {/* Summary Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <p className="text-[11px] text-slate-400 uppercase">Winning ML Model</p>
              <p className="mt-1 flex items-center gap-1.5 text-sm font-semibold text-emerald-300">
                <Award className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{benchmark.winning_model}</span>
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <p className="text-[11px] text-slate-400 uppercase">Eval Corpus</p>
              <p className="tabular-nums mt-1 text-sm font-semibold text-slate-100">
                {benchmark.dataset_rows.toLocaleString()} rows
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <p className="text-[11px] text-slate-400 uppercase">Merchant Groups</p>
              <p className="tabular-nums mt-1 text-sm font-semibold text-slate-100">
                {benchmark.distinct_merchants} brands
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <p className="text-[11px] text-slate-400 uppercase">Your Rules</p>
              <p className="tabular-nums mt-1 text-sm font-semibold text-sky-300">
                {feedback?.learned_merchant_rules ?? 0} saved
              </p>
            </div>
          </div>

          {/* Model Comparison Table */}
          <div className="overflow-x-auto rounded-xl border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950 text-slate-400 uppercase">
                <tr>
                  <th scope="col" className="px-3.5 py-2.5">Model</th>
                  <th scope="col" className="px-3.5 py-2.5 text-right">Macro-F1</th>
                  <th scope="col" className="px-3.5 py-2.5 text-right">Weighted-F1</th>
                  <th scope="col" className="px-3.5 py-2.5 text-right">Accuracy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {benchmark.models.map((m) => {
                  const isWinner = m.model_name === benchmark.winning_model
                  return (
                    <tr key={m.model_name} className={isWinner ? 'bg-emerald-500/8' : ''}>
                      <td className="px-3.5 py-2.5 font-medium text-slate-100">
                        <span className="inline-flex items-center gap-2">
                          <Cpu className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                          {m.model_name}
                          {isWinner ? (
                            <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                              Selected
                            </span>
                          ) : null}
                        </span>
                      </td>
                      <td className="tabular-nums px-3.5 py-2.5 text-right font-semibold text-slate-100">
                        {(m.macro_f1 * 100).toFixed(1)}%
                      </td>
                      <td className="tabular-nums px-3.5 py-2.5 text-right text-slate-300">
                        {(m.weighted_f1 * 100).toFixed(1)}%
                      </td>
                      <td className="tabular-nums px-3.5 py-2.5 text-right text-slate-300">
                        {(m.accuracy * 100).toFixed(1)}%
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {/* SHAP Global Feature Importance */}
          <div>
            <h2 className="text-xs font-semibold tracking-wide text-slate-300 uppercase">
              SHAP Contextual Feature Importance (XGBoost TreeExplainer)
            </h2>
            <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-3">
              {Object.entries(benchmark.tabular_shap_mean_abs)
                .slice(0, 6)
                .map(([feat, val]) => (
                  <div
                    key={feat}
                    className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
                  >
                    <span className="text-slate-300">{feat}</span>
                    <span className="tabular-nums font-semibold text-sky-300">{val.toFixed(3)}</span>
                  </div>
                ))}
            </div>
          </div>

          {reclassMsg ? (
            <div role="status" className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              {reclassMsg}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-3">
            <span className="text-xs text-slate-400">
              {feedback?.user_overridden_count ?? 0} manual override(s) · {feedback?.needs_review_count ?? 0} awaiting review
            </span>
            <button
              type="button"
              onClick={() => void handleReclassify()}
              disabled={reclassifying}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{reclassifying ? 'Re-running...' : 'Re-run ML on Unverified'}</span>
            </button>
          </div>
        </div>
      ) : (
        <p className="text-sm text-slate-400">
          ML benchmark report not generated yet.
        </p>
      )}
    </ModalDialog>
  )
}
