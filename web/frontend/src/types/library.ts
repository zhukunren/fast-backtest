export interface FilterOption {
  label: string
  value: string
}

export interface CatalogOverview {
  total: number
  cached: number
  completed: number
  positive: number
}

export interface StrategyLibraryItem {
  name: string
  title?: string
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
  cache_status?: string | null
  cache_reason?: string | null
  cache_actual_start_time?: string | null
  cache_actual_end_time?: string | null
  cache_date_source?: string | null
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
  catalog_entry?: Record<string, unknown>
  result?: Record<string, unknown>
  extra?: Record<string, unknown>
}

export interface LibraryMetricsResponse extends Record<string, unknown> {
  ann_return?: number | null
  sharpe?: number | null
  calmar?: number | null
  max_dd_days?: number | null
}

export interface LibraryHealthItem {
  name: string
  status: string
  module?: string
  cache_status?: string
  cache_reason?: string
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

export interface LibraryAnalysisResponse {
  name: string
  score?: {
    value?: number | null
    grade?: string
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
}

export interface LibraryReportResponse {
  content: string
}

export interface NetValuePayload {
  dates?: string[]
  net_value?: number[]
  benchmark_net_value?: number[]
  excess_net_value?: number[]
  benchmark_label?: string
  benchmark_name?: string
  benchmark_code?: string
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
  total?: number
  completed?: number
  current?: string
  elapsed_sec?: number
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
