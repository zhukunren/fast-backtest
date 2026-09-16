export type FactorClassification = 'Invalid' | 'Unmet' | 'Passed' | 'Diagnostic'
export type FactorStatus = 'ready' | 'stale' | 'unpublished' | 'invalid'

export interface FactorMetric {
  horizon: number
  mean_ic: number | null
  mean_rank_ic: number | null
  ic_ir: number | null
  rank_ic_ir: number | null
  mean_long_short: number | null
  valid_dates: number
  total_dates?: number
  coverage: number | null
  positive_ic_ratio?: number | null
}

export interface FactorLayerSummary {
  layer: number
  observations: number
  mean_forward_return: number | null
  return_std: number | null
  return_ir: number | null
  positive_return_ratio: number | null
  compounded_forward_label_return: number | null
  mean_member_count: number | null
  membership_turnover_observations: number
  mean_membership_turnover: number | null
}

export interface FactorLayerHorizonAnalysis {
  horizon: number
  overlapping_forward_labels: boolean
  total_dates: number
  complete_quantile_dates: number
  partial_quantile_dates: number
  quantiles: number[]
  layers: FactorLayerSummary[]
  long_short: {
    observations: number
    mean_forward_return: number | null
    return_ir: number | null
    positive_return_ratio: number | null
    label?: string
  }
  monotonicity: {
    valid_dates: number
    mean_high_to_low_spearman: number | null
    positive_ratio: number | null
    label?: string
  }
}

export interface FactorLayerAnalysis {
  schema_version: 'factor-layer-analysis-v1'
  horizons: FactorLayerHorizonAnalysis[]
}

export interface FactorDecayMetric extends FactorMetric {
  overlapping_forward_labels?: boolean
  rank_ic_delta_from_reference?: number | null
  rank_ic_retention?: number | null
  mean_ic_delta_from_reference?: number | null
  mean_ic_retention?: number | null
  mean_high_to_low_spearman?: number | null
}

export interface FactorHorizonDecayPayload {
  schema_version: string
  metrics: FactorMetric[]
  horizons?: FactorDecayMetric[]
  summary?: {
    reference_horizon?: number | null
    reference_mean_rank_ic?: number | null
    peak_mean_rank_ic_horizon?: number | null
    peak_mean_rank_ic?: number | null
    rank_ic_slope_per_log_horizon?: number | null
    rank_ic_trend?: string
    estimated_half_retention_horizon?: number | null
    label?: string
  }
}

export interface FactorCatalogItem {
  name: string
  title: string
  family: string
  hypothesis: string
  universe_scope?: string
  source_version: string
  generation: string
  status: FactorStatus
  classification: FactorClassification
  evidence_tier: 'static_universe'
  static_universe_limitation: string
  objective_horizon: number | null
  mean_ic: number | null
  mean_rank_ic: number | null
  ic_ir: number | null
  rank_ic_ir: number | null
  mean_long_short: number | null
  valid_dates: number
  coverage: number | null
  neutralization_state: string
  evaluation_window: { start_date?: string; end_date?: string }
  last_run_time: string
  comparability_digest: string
  diagnostics: string[]
  run_contract_hash?: string
  config_canonical_hash?: string
}

export interface FactorCatalogResponse {
  schema_version: 'factor-catalog-v1'
  count: number
  items: FactorCatalogItem[]
  capabilities?: {
    evaluation: boolean
  }
}

export interface FactorDescription {
  name: string
  title: string
  family: string
  hypothesis: string
  source_version: string
  source_sha256: string
}

export interface FactorDetailResponse {
  schema_version: 'factor-detail-v1'
  item: FactorCatalogItem
  description?: FactorDescription
  config?: Record<string, unknown>
  config_canonical_hash?: string
  run_contract_hash?: string
  contract_identity?: Record<string, unknown>
  meta?: Record<string, unknown>
  run_contract?: Record<string, unknown>
  factor_metrics?: FactorMetricsPayload
  horizon_decay?: FactorHorizonDecayPayload
  causality?: Record<string, unknown>
  generations?: string[]
  latest_attempt?: Record<string, unknown> | null
  error?: string
}

export interface FactorMetricsPayload {
  schema_version: string
  metrics: FactorMetric[]
}

export interface FactorDailyRecord {
  trade_date: string
  horizon: number
  count?: number
  ic?: number | null
  rank_ic?: number | null
  long_short?: number | null
  missing_reason?: string | null
}

export interface FactorDailyIcPayload {
  schema_version: 'factor-daily-ic-v1'
  records: FactorDailyRecord[]
}

export interface FactorLayerRecord {
  trade_date: string
  horizon: number
  layer: number
  count?: number
  equal_weight_return: number | null
  previous_trade_date?: string | null
  previous_count?: number | null
  retained_count?: number | null
  membership_turnover?: number | null
}

export interface FactorLayersPayload {
  schema_version: 'factor-layer-returns-v1'
  records: FactorLayerRecord[]
  analysis?: FactorLayerAnalysis
}

export interface FactorExposurePayload {
  schema_version: 'factor-exposure-report-v1'
  status: string
  method?: string
  exposures?: Array<{
    name: string
    correlation_dates: number
    mean_pre_correlation: number | null
    mean_post_correlation: number | null
    mean_abs_pre_correlation: number | null
    mean_abs_post_correlation: number | null
    mean_abs_correlation_reduction: number | null
    coefficient_dates: number
    mean_coefficient: number | null
  }>
  summary?: {
    total_dates: number
    fitted_dates: number
    fully_fitted_dates: number
    partial_dates: number
    mean_r_squared: number | null
    mean_explained_variance: number | null
    mean_residual_std: number | null
    mean_intercept: number | null
    status_counts?: Record<string, number>
  }
  daily?: Array<Record<string, unknown>>
}

export interface FactorCompareResponse {
  schema_version: 'factor-compare-v1'
  names: string[]
  comparable: boolean
  diagnostics: Array<{ code: string; fields?: string[] }>
  items: FactorCatalogItem[]
  horizon_decay: Record<string, FactorHorizonDecayPayload>
  daily_ic?: Record<string, FactorDailyIcPayload>
}

export type ResearchTaskStatus = 'pending' | 'running' | 'completed' | 'failed' | 'cancelled' | 'timed_out'

export interface ResearchTask {
  task_id: string
  kind: 'strategy_backtest' | 'factor_evaluation'
  target_names: string[]
  run_contract_hash: string
  resource: string
  status: ResearchTaskStatus
  stage: string
  progress: number
  error: string
  submitted_at: number
  started_at: number | null
  finished_at: number | null
  cancellation_requested: boolean
}
