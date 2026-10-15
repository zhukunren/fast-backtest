export interface Result {
  iteration: number
  valid: boolean
  qualified?: boolean
  validated?: boolean
  error?: string
  metrics?: Record<string, number>
  objective?: { unmet?: string[] }
  stage?: string
  valid_iteration?: number | null
  failure_code?: string
  retry_skipped?: boolean
  previous_failure_iteration?: number | null
  resource_usage?: { peak_rss_bytes?: number; limit_bytes?: number }
}
export interface Run {
  task_id: string
  status: string
  running: boolean
  iteration: number
  total: number
  current: string
  error?: string
  results: Result[]
  elapsed_sec: number
  installed_strategy?: string
  activities?: { id: number; iteration: number; kind: string; text: string; at: string }[]
  activity_updated_at?: string
  start_time?: number
  finished_at?: number | null
  execution_mode?: string
  thread_id?: string
  valid_iterations?: number
  repair_count?: number
  max_repairs?: number
  runtime?: { version?: string; model?: string; model_provider?: string; reasoning_effort?: string }
  request: {
    requirement: string
    start_date: string
    end_date: string
    portfolio_engine?: string | null
    run_mode?: string
    single_stock_code?: string
    model?: string
    iterations?: number
    portfolio_num_j?: number
    portfolio_num_i?: number
    target_exposure?: number
    max_positions?: number
    rebalance_frequency?: string
    target_weights?: Record<string, number>
    min_return?: number | null
    max_drawdown?: number | null
    min_win_rate?: number | null
  }
}
