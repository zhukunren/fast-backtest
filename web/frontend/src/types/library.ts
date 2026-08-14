export interface FilterOption {
  label: string
  value: string
  count?: number
}

export interface CatalogOverview {
  total: number
  cached: number
  completed: number
  waiting?: number
  positive: number
  high_risk?: number
  completion_rate?: number
  avg_return?: number | null
  latest_timestamp?: string | null
  best?: {
    name?: string
    title?: string
    cum_return?: number | null
    max_drawdown?: number | null
    timestamp?: string | null
  } | null
}

export interface StrategyLibraryItem {
  name: string
  title?: string
  summary?: string | null
  buy_logic?: string | null
  sell_logic?: string | null
  style_label?: string | null
  portfolio_label?: string | null
  family?: string | null
  family_label?: string | null
  strategy_semantics?: Record<string, unknown> | null
  strategy_description?: Record<string, unknown> | null
  strategy_limits?: Record<string, unknown> | null
  execution_rules?: StrategyExecutionRules | null
  risk_control?: Record<string, unknown> | null
  strategy_type?: string | null
  holding_period?: string | null
  market?: string | null
  timeframe?: string | null
  entry?: string | null
  exit?: string | null
  ranking?: string | null
  use_index_timing?: boolean | null
  use_board_timing?: boolean | null
  require_board_member?: boolean | null
  rank?: number | null
  status?: string
  status_label?: string
  start_time?: string | null
  end_time?: string | null
  timestamp?: string | null
  cum_return?: number | null
  max_drawdown?: number | null
  win_rate?: number | null
  trade_count?: number | null
  sparkline?: Array<number | null> | null
  error?: string | null
  strategy_version?: string | null
  version_status?: string | null
  version_status_label?: string | null
  version_hash?: string | null
  source_sha256?: string | null
  source_hash?: string | null
  source_size?: number | null
  config_hash?: string | null
  full_config_hash?: string | null
  run_source_hash?: string | null
  run_config_hash?: string | null
  run_id?: string | null
  git_commit?: string | null
  git_describe?: string | null
  git_dirty?: boolean | null
  cache_status?: string | null
  cache_reason?: string | null
  cache_generation_id?: string | null
  cache_artifact_count?: number | null
  cache_size_bytes?: number | null
  cache_actual_start_time?: string | null
  cache_actual_end_time?: string | null
  cache_date_source?: string | null
}

export type StrategyExecutionRule = string | {
  text?: string
  all?: StrategyExecutionRule[]
  any?: StrategyExecutionRule[]
  none?: StrategyExecutionRule[]
}

export interface StrategyConditionNode {
  operator?: 'and' | 'or' | 'not' | string
  label?: string
  text?: string
  children?: StrategyConditionNode[]
}

export interface StrategyExecutionRules {
  source?: string | null
  source_file?: string | null
  source_sha256?: string | null
  manifest_file?: string | null
  source_status?: string | null
  buy?: StrategyExecutionRule[]
  sell?: StrategyExecutionRule[]
  timing?: StrategyExecutionRule[]
  risk?: StrategyExecutionRule[]
  ranking?: StrategyExecutionRule[]
  universe?: StrategyExecutionRule[]
  data?: StrategyExecutionRule[]
  dependencies?: StrategyExecutionRule[]
  diagnostics?: StrategyExecutionRule[]
  indicators?: StrategyIndicatorDefinition[]
  investor_explanation?: StrategyInvestorExplanation | null
  condition_tree?: Record<string, StrategyConditionNode | null>
  source_lines?: Record<string, number[]>
}

export interface StrategyInvestorExplanationItem {
  title?: string
  description: string
  example?: string
}

export interface StrategyInvestorExplanationGroup {
  title: string
  logic?: string
  items: StrategyInvestorExplanationItem[]
}

export interface StrategyInvestorExplanationSection {
  summary?: string
  groups: StrategyInvestorExplanationGroup[]
}

export interface StrategyInvestorExplanation {
  buy?: StrategyInvestorExplanationSection
  sell?: StrategyInvestorExplanationSection
}

export interface StrategyIndicatorDefinition {
  name: string
  purpose?: string
  formula: string | string[]
  variables?: string[]
  parameters?: string[]
  usage?: string[]
  notes?: string[]
}

export interface LibraryCatalogResponse {
  overview: CatalogOverview
  filters: {
    families: FilterOption[]
    statuses: FilterOption[]
  }
  items: StrategyLibraryItem[]
}

export interface LibraryDetailResponse extends Record<string, unknown> {
  name?: string
  title?: string
  status?: string
  status_label?: string
  timestamp?: string | null
  cum_return?: number | null
  max_drawdown?: number | null
  win_rate?: number | null
  trade_count?: number | null
  final_net_value?: number | null
  execution_rules?: StrategyExecutionRules | null
  execution_policy?: StrategyExecutionPolicy | null
  catalog_entry?: Record<string, unknown>
  result?: Record<string, unknown>
  extra?: Record<string, unknown>
}

export interface StrategyExecutionPolicy {
  signal_available_at?: string | null
  buy_timing?: string | null
  sell_timing?: string | null
  exec_buy_timing?: string | null
  exec_sell_timing?: string | null
  shift_t1_sell?: boolean | null
  allow_intraday?: boolean | null
}

export interface LibraryMetricsResponse extends Record<string, unknown> {
  cum_return?: number | null
  max_drawdown?: number | null
  ann_return?: number | null
  sharpe?: number | null
  calmar?: number | null
  max_dd_days?: number | null
  max_dd_recovery_days?: number | null
  max_drawdown_start_date?: string | null
  max_drawdown_end_date?: string | null
  max_dd_recovery_date?: string | null
  win_rate?: number | null
  total_trades?: number | null
  avg_holding_days?: number | null
  median_holding_days?: number | null
  profit_loss_ratio?: number | null
  profit_factor?: number | null
  avg_trade_return?: number | null
  monthly_trend?: Array<{
    period?: string
    return?: number | null
  }>
}

export interface LibraryHealthItem {
  name: string
  status: string
  module?: string
  strategy_version?: string
  version_status?: string
  version_status_label?: string
  source_hash?: string
  config_hash?: string
  run_source_hash?: string
  run_config_hash?: string
  run_id?: string
  cache_status?: string
  cache_reason?: string
  cache_generation_id?: string
  cache_artifact_count?: number
  cache_size_bytes?: number
  issues?: string[]
  cache_actual_start_time?: string
  cache_actual_end_time?: string
  cache_date_source?: string
}

export interface LibraryHealthResponse {
  overview: {
    total: number
    ok: number
    warning: number
    error: number
    valid_cache: number
    invalid_cache: number
    failed_cache: number
    missing_cache: number
  }
  items: LibraryHealthItem[]
}

export interface LibraryAnalysisDiagnostic {
  code: string
  label: string
  severity?: string
  detail?: string
}

export interface LibraryAnalysisWarning {
  code: string
  label: string
}

export interface LibraryPeriodStat {
  period: string
  start_date?: string
  end_date?: string
  day_count?: number
  return?: number | null
  max_drawdown?: number | null
  positive_days?: number
  negative_days?: number
}

export interface ApiEnvelope<T> {
  ok: boolean
  data: T | null
  error?: {
    code: string
    message: string
    detail?: unknown
  } | null
  meta?: Record<string, unknown>
}

export interface LibraryMarketStateStat {
  state: string
  label: string
  day_count?: number
  return?: number | null
  benchmark_return?: number | null
  excess_return?: number | null
  ann_return?: number | null
  max_drawdown?: number | null
  positive_day_ratio?: number | null
  avg_daily_return?: number | null
  volatility?: number | null
}

export interface LibraryMarketStateResponse {
  name: string
  benchmark_label?: string
  source?: string
  method?: Record<string, unknown>
  states?: {
    trend?: LibraryMarketStateStat[]
    volatility?: LibraryMarketStateStat[]
  }
  observations?: Array<Record<string, unknown>>
}

export interface LibraryScoreComponentMap {
  return_quality?: number
  risk_control?: number
  stability?: number
  trade_quality?: number
  sample_quality?: number
  regime_robustness?: number
}

export interface LibraryAnalysisResponse {
  name: string
  score?: {
    value?: number | null
    grade?: string
    components?: LibraryScoreComponentMap
    weights?: LibraryScoreComponentMap
  }
  sample_quality?: {
    start_date?: string
    end_date?: string
    date_count?: number
    daily_return_count?: number
    trade_count?: number
    trade_pnl_sample_count?: number
    holding_date_count?: number
    holding_coverage?: number | null
    warnings?: LibraryAnalysisWarning[]
  }
  return_profile?: {
    cum_return?: number | null
    ann_return?: number | null
    max_drawdown?: number | null
    sharpe?: number | null
    calmar?: number | null
    positive_day_ratio?: number | null
    positive_month_ratio?: number | null
  }
  trade_profile?: Record<string, number | null | undefined>
  period_stats?: {
    yearly?: LibraryPeriodStat[]
    quarterly?: LibraryPeriodStat[]
    monthly?: LibraryPeriodStat[]
  }
  diagnostics?: LibraryAnalysisDiagnostic[]
  market_state?: LibraryMarketStateResponse | null
}

export interface LibraryReviewStockRow extends Record<string, unknown> {
  code?: string
  name?: string
  holding_days?: number | null
  first_date?: string
  last_date?: string
  max_holding_value?: number | null
  latest_holding_value?: number | null
  latest_unrealized_pnl?: number | null
  realized_pnl?: number | null
  realized_return_sum?: number | null
  total_pnl?: number | null
  trade_count?: number | null
  avg_position_ratio?: number | null
}

export interface LibraryReviewResponse {
  name: string
  overview?: Record<string, number | null | undefined>
  stocks?: LibraryReviewStockRow[]
  top_trades?: TableRow[]
  daily_trades?: TableRow[]
  position_changes?: TableRow[]
}

export interface EnhancedCompareStrategy extends Record<string, unknown> {
  name: string
  title?: string
  score?: number | null
  grade?: string
  cum_return?: number | null
  ann_return?: number | null
  max_drawdown?: number | null
  sharpe?: number | null
  calmar?: number | null
  positive_month_ratio?: number | null
  win_rate?: number | null
  trade_count?: number | null
}

export interface EnhancedCompareResponse {
  names: string[]
  strategies: EnhancedCompareStrategy[]
  rankings?: EnhancedCompareStrategy[]
  correlation_matrix?: {
    names: string[]
    values: Array<Array<number | null>>
  }
  equal_weight?: {
    dates: string[]
    net_value: number[]
  }
  best?: Record<string, EnhancedCompareStrategy | null>
}

export interface LibraryReportResponse {
  content: string
}

export interface TimingState {
  date: string
  time_ok: boolean
}

export interface TimingRegion {
  start: string
  end: string
  time_ok: boolean
  label?: string
}

export interface TimingSummary {
  ok_days?: number
  blocked_days?: number
  total_days?: number
}

export interface TimingPayload {
  enabled?: boolean
  label?: string
  ok_label?: string
  blocked_label?: string
  states?: TimingState[]
  regions?: TimingRegion[]
  summary?: TimingSummary
}

export interface NetValuePayload {
  dates?: string[]
  net_value?: number[]
  benchmark_net_value?: number[]
  excess_net_value?: number[]
  benchmark_label?: string
  benchmark_name?: string
  benchmark_code?: string
  timing?: TimingPayload
}

export type TableValue = string | number | boolean | null | undefined
export type TableRow = Record<string, TableValue>

export interface TradesPayload {
  columns?: string[]
  records?: TableRow[]
  execution_columns?: string[]
  execution_records?: TableRow[]
  execution_meta?: Record<string, number>
  order_columns?: string[]
  order_records?: TableRow[]
  order_meta?: Record<string, number>
}

export interface DailyHoldingRow extends Record<string, unknown> {
  slot?: string
  code?: string
  name?: string
  dir?: string
  close?: number | null
  shares?: number | null
  original_shares?: number | null
  shares_scaled?: boolean
  holding_value?: number | null
  cost_price?: number | null
  cost_value?: number | null
  unrealized_pnl?: number | null
  unrealized_pnl_pct?: number | null
  nv?: number | null
  utilization_rate?: number | null
  effective_position_ratio?: number | null
}

export type HoldingsDisplayMode = 'simple' | 'pro'
export type HoldingsCurrentView = 'detail' | 'stock' | 'slot'

export interface StockAggregatedHoldingRow extends Record<string, unknown> {
  code?: string
  name?: string
  slots_text?: string
  slot_count?: number | null
  close?: number | null
  cost_price?: number | null
  shares?: number | null
  original_shares?: number | null
  shares_scaled?: boolean
  cost_value?: number | null
  holding_value?: number | null
  unrealized_pnl?: number | null
  unrealized_pnl_pct?: number | null
  position_ratio?: number | null
}

export interface SlotStockItem extends Record<string, unknown> {
  code?: string
  name?: string
  unrealized_pnl?: number | null
}

export interface SlotAggregatedHoldingRow extends Record<string, unknown> {
  slot?: string
  stock_count?: number | null
  stocks_text?: string
  stock_items?: SlotStockItem[]
  shares?: number | null
  original_shares?: number | null
  shares_scaled?: boolean
  cost_value?: number | null
  holding_value?: number | null
  unrealized_pnl?: number | null
  unrealized_pnl_pct?: number | null
  nv?: number | null
  position_ratio?: number | null
}

export interface DailyHoldingHistoryRow extends DailyHoldingRow {
  trade_date?: string
}

export interface DailyHoldingsSummary extends Record<string, unknown> {
  net_value?: number | null
  asset?: number | null
  cash?: number | null
  position_value?: number | null
  cum_pnl?: number | null
  daily_pnl?: number | null
  realized_pnl?: number | null
  unrealized_pnl?: number | null
  daily_return?: number | null
  holding_count?: number | null
}

export interface DailyHoldingsPayload {
  dates: string[]
  holdings_by_date: Record<string, DailyHoldingRow[]>
  summary_by_date: Record<string, DailyHoldingsSummary>
}

export interface BacktestWindow {
  start_time: string
  end_time: string
}

export interface BacktestProgress {
  running: boolean
  task_id?: string
  total?: number
  completed?: number
  current?: string
  elapsed_sec?: number
  task_age_sec?: number
  updated_at?: string
  finished_at?: string
  cancelled?: boolean
  results?: BacktestRunResult[]
}

export interface BacktestRunResponse {
  status?: string
  error?: string
  progress?: BacktestProgress
}

export interface BacktestRunResult {
  name?: string
  module?: string
  status?: string
  duration_sec?: number | null
  error?: string | null
}

export interface WebLogFile {
  name: string
  size: number
  modified_time?: string
}

export interface WebLogEntry extends Record<string, unknown> {
  timestamp?: string
  level?: string
  tag?: string
  message?: string
}

export interface WebLogListResponse {
  log_dir?: string
  files: WebLogFile[]
  latest?: string
}

export interface WebLogTailResponse {
  file?: string
  lines?: number
  entries: WebLogEntry[]
}
