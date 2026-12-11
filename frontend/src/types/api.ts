export type DataMode = 'real' | 'demo'

export interface User {
  id: string
  email: string
  full_name: string
  preferred_currency: string
  active_data_mode: DataMode
  created_at: string
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: User
}

export interface Account {
  id: string
  name: string
  account_type: 'checking' | 'savings' | 'credit_card' | 'wallet'
  institution: string | null
  currency: string
  current_balance: string
  balance_as_of_date: string | null
  is_demo: boolean
  created_at: string
}

export interface AccountListResponse {
  accounts: Account[]
  total_balance: string
  currency: string
  data_mode: DataMode
}

export interface WorkspaceStatus {
  active_data_mode: DataMode
  real_account_count: number
  demo_account_count: number
  real_transaction_count: number
  demo_transaction_count: number
}

export interface Category {
  id: string
  name: string
  slug: string
  essential_type: 'essential' | 'discretionary' | 'income' | 'transfer'
  color_hex: string
  is_system: boolean
}

export interface PurgeDataResponse {
  deleted_transactions: number
  deleted_batches: number
  deleted_accounts: number
  message: string
}

export interface ColumnMapping {
  date_col: string
  description_col: string
  amount_col?: string | null
  debit_col?: string | null
  credit_col?: string | null
  type_col?: string | null
  balance_col?: string | null
}

export interface UploadPreviewResponse {
  filename: string
  bank_format: string
  total_rows: number
  columns: string[]
  inferred_mapping: ColumnMapping
  sample_rows: Record<string, string>[]
}

export interface UploadCommitResponse {
  batch_id: string
  filename: string
  bank_format: string
  total_rows: number
  inserted_rows: number
  duplicate_rows: number
  skipped_warnings: string[]
  status: string
}

export interface UploadBatch {
  id: string
  account_id: string
  filename: string
  bank_format: string | null
  total_rows: number
  inserted_rows: number
  duplicate_rows: number
  status: string
  is_demo: boolean
  created_at: string
}

export interface TransactionItem {
  id: string
  account_id: string
  batch_id: string | null
  txn_date: string
  raw_description: string
  clean_description: string
  amount: string
  direction: 'debit' | 'credit'
  txn_type: 'income' | 'expense' | 'internal_transfer' | 'refund'
  prediction_confidence: number | null
  is_category_overridden: boolean
  is_demo: boolean
  metadata_json: {
    explanation?: string
    ml_model?: string
    top_factors?: { feature: string; contribution: number }[]
    row_number?: number
  } | null
  category: {
    id: string
    name: string
    slug: string
    essential_type: string
    color_hex: string
  } | null
  merchant: {
    id: string
    canonical_name: string
    normalized_key: string
  } | null
  created_at: string
}

export interface TransactionListResponse {
  items: TransactionItem[]
  total: number
  page: number
  page_size: number
  needs_review_count: number
}

export interface SeedDemoResponse {
  status: string
  active_data_mode: DataMode
  accounts_created: number
  transactions_created: number
}

export interface AnalyticsSummary {
  window_start: string | null
  window_end: string | null
  currency: string
  total_income: string
  total_expense: string
  gross_expense: string
  total_refunds: string
  net_savings: string
  savings_rate_pct: number | null
  monthly_avg_income: string
  monthly_avg_expense: string
  transaction_count: number
  excluded_transfer_count: number
  current_month_label: string | null
  previous_month_label: string | null
  current_month_income: string
  previous_month_income: string
  current_month_expense: string
  previous_month_expense: string
  income_mom_pct: number | null
  expense_mom_pct: number | null
  trailing_3m_avg_expense: string | null
  top_category_name: string | null
  top_category_amount: string
  top_merchant_name: string | null
  top_merchant_amount: string
  highlights: string[]
}

export interface MonthlyCashflowPoint {
  month_key: string
  label: string
  income: string
  expense: string
  net_savings: string
  savings_rate_pct: number | null
  essential_expense: string
  discretionary_expense: string
  fixed_expense: string
  variable_expense: string
}

export interface CategoryBreakdownItem {
  category_id: string | null
  name: string
  slug: string
  color_hex: string
  essential_type: string
  total_amount: string
  share_pct: number
  transaction_count: number
  current_month_amount: string
  previous_month_amount: string
  mom_change_pct: number | null
}

export interface MerchantSpendItem {
  merchant_id: string | null
  canonical_name: string
  category_name: string
  total_amount: string
  share_pct: number
  cumulative_share_pct: number
  transaction_count: number
  avg_ticket: string
}

export interface WeekdaySpendItem {
  weekday_index: number
  weekday_label: string
  total_amount: string
  transaction_count: number
  avg_ticket: string
}

export interface AnalyticsSplits {
  essential_amount: string
  discretionary_amount: string
  essential_pct: number
  discretionary_pct: number
  fixed_amount: string
  variable_amount: string
  fixed_pct: number
  variable_pct: number
  weekday_pattern: WeekdaySpendItem[]
}

export interface MLModelMetric {
  model_name: string
  accuracy: number
  macro_f1: number
  weighted_f1: number
  eval_time_sec: number
}

export interface CategorizationReportResponse {
  benchmark: {
    validation_strategy: string
    dataset_rows: number
    distinct_merchants: number
    categories_count: number
    winning_model: string
    models: MLModelMetric[]
    tabular_shap_mean_abs: Record<string, number>
  } | null
  workspace_feedback: {
    total_transactions: number
    user_overridden_count: number
    needs_review_count: number
    learned_merchant_rules: number
  }
}

export interface RecurringGroupItem {
  id: string
  merchant_id: string | null
  title: string
  direction: 'debit' | 'credit'
  cadence: 'weekly' | 'biweekly' | 'monthly' | 'quarterly' | 'annual'
  expected_amount: string
  monthly_equivalent: string
  amount_variance: string
  next_expected_date: string | null
  last_seen_date: string | null
  confidence: number
  status: 'detected' | 'confirmed' | 'dismissed' | 'paused'
  last_amount_change_pct: number | null
  category_name: string | null
  category_color: string | null
  occurrence_count: number
  is_demo: boolean
  created_at: string
}

export interface RecurringSummaryStats {
  monthly_recurring_expense: string
  annual_recurring_expense: string
  monthly_recurring_income: string
  recurring_share_of_spend_pct: number | null
  active_count: number
  price_alert_count: number
}

export interface RecurringListResponse {
  summary: RecurringSummaryStats
  items: RecurringGroupItem[]
}

export interface UpcomingPaymentItem {
  recurring_group_id: string
  title: string
  direction: 'debit' | 'credit'
  cadence: string
  expected_date: string
  expected_amount: string
  status: string
  category_name: string | null
}

export interface ForecastBacktestMetric {
  model_name: string
  daily_expense_mae: number
  daily_expense_rmse: number
  weekly_expense_smape: number
  balance_30d_mae: number
}

export interface ForecastPointItem {
  date: string
  pred_income: string
  pred_expense: string
  pred_net: string
  pred_balance: string
  balance_lower_80: string
  balance_upper_80: string
  recurring_expense: string
  variable_expense: string
}

export interface ForecastResponse {
  run_id: string
  selected_model: string
  horizon_days: 30 | 60 | 90 | 180
  starting_balance: string
  projected_end_balance: string
  min_projected_balance: string
  total_projected_income: string
  total_projected_expense: string
  total_projected_recurring_expense: string
  total_projected_variable_expense: string
  projected_net_cashflow: string
  currency: string
  backtest_info: {
    is_cold_start?: boolean
    history_days?: number
    daily_residual_sigma?: number
    models?: ForecastBacktestMetric[]
  }
  global_benchmark: {
    validation_strategy: string
    series_days: number
    winning_model: string
    models: ForecastBacktestMetric[]
  } | null
  deficit_periods: {
    period: string
    reason: string
    shortfall: string
  }[]
  monthly_breakdown: {
    month_key: string
    pred_income: string
    pred_recurring_expense: string
    pred_variable_expense: string
    pred_expense: string
    pred_net: string
    is_deficit: boolean
  }[]
  historical_tail: {
    date: string
    actual_income: number
    actual_expense: number
    actual_balance: number
  }[]
  points: ForecastPointItem[]
}

export interface FinancialGoalItem {
  id: string
  name: string
  target_amount: string
  current_amount: string
  remaining_amount: string
  progress_pct: number
  target_date: string | null
  monthly_contribution: string
  required_monthly_savings: string | null
  estimated_months_to_goal: number | null
  projected_completion_date: string | null
  feasibility_status: 'completed' | 'on_track' | 'tight' | 'shortfall'
  priority: number
  status: string
  is_demo: boolean
  created_at: string
}

export interface SimulationRunRequest {
  name?: string
  horizon_months: number
  discretionary_cut_pct: number
  expense_shock_pct: number
  income_change_monthly: string
  one_time_purchase_amount: string
  one_time_purchase_month: number
  safety_buffer_amount: string
  cancelled_recurring_ids: string[]
}

export interface SimulationRunResponse {
  currency: string
  horizon_months: number
  starting_balance: string
  baseline_monthly_income: string
  baseline_monthly_expense: string
  baseline_monthly_discretionary: string
  baseline_monthly_savings: string
  simulated_monthly_savings: string
  monthly_savings_delta: string
  total_horizon_baseline_savings: string
  total_horizon_simulated_savings: string
  end_balance_baseline: string
  end_balance_simulated: string
  min_simulated_balance: string
  affordability_verdict: 'affordable' | 'tight' | 'unaffordable'
  affordability_reason: string
  series: {
    month_index: number
    month_label: string
    baseline_balance: string
    simulated_balance: string
    baseline_savings: string
    simulated_savings: string
  }[]
  goal_impacts: {
    goal_id: string
    name: string
    baseline_months: number | null
    simulated_months: number | null
    months_delta: number | null
  }[]
}

export interface SavedScenarioItem {
  id: string
  name: string
  parameters_json: Record<string, unknown>
  results_summary_json: {
    affordability_verdict?: string
    affordability_reason?: string
    simulated_monthly_savings?: string
    end_balance_simulated?: string
    total_horizon_simulated_savings?: string
  }
  created_at: string
}

export interface ExplainableInsightItem {
  id: string
  insight_type: string
  severity: 'info' | 'warning' | 'critical' | 'positive'
  title: string
  summary: string
  evidence_json: Record<string, unknown>
  period_start: string | null
  period_end: string | null
  is_dismissed: boolean
  created_at: string
}
