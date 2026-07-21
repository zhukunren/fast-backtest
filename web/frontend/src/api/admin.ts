import { deleteJson, getJson, postForm, postJson, type JsonResult } from './http'

export interface AdminStrategyPayload {
  name: string
  module: string
  source_file: string
  file_count: number
  size_bytes: number
  overwritten: boolean
}

export interface AdminStrategyUploadResponse {
  ok?: boolean
  strategy?: AdminStrategyPayload
  error?: string
  progress?: AdminMarketUpdateProgress
}

export interface AdminStrategyDeleteResponse {
  ok?: boolean
  name?: string
  deleted?: boolean
  error?: string
  progress?: AdminMarketUpdateProgress
}

export interface AdminMarketUpdateResult {
  task?: string
  label?: string
  status?: string
  return_code?: number | null
  duration_sec?: number | null
  stdout_tail?: string
  stderr_tail?: string
}

export interface AdminMarketUpdateProgress {
  running: boolean
  total?: number
  completed?: number
  current?: string
  elapsed_sec?: number
  task_age_sec?: number
  updated_at?: string | number
  finished_at?: string | number
  cancelled?: boolean
  error?: string
  results?: AdminMarketUpdateResult[]
}

export interface AdminMarketUpdatePayload {
  start_date: string
  end_date: string
  update_stock: boolean
  update_index: boolean
  update_etf: boolean
  rebuild_panel: boolean
  dry_run: boolean
  max_workers: number
  symbol_type: 'stock' | 'index' | 'etf'
  codes?: string
}

export interface AdminMarketUpdateStartResponse {
  status?: string
  error?: string
  progress?: AdminMarketUpdateProgress
}

export function uploadStrategy(form: FormData): Promise<JsonResult<AdminStrategyUploadResponse>> {
  return postForm<AdminStrategyUploadResponse>('/api/admin/strategies/upload', form)
}

export function deleteStrategy(name: string): Promise<JsonResult<AdminStrategyDeleteResponse>> {
  return deleteJson<AdminStrategyDeleteResponse>(`/api/admin/strategies/${encodeURIComponent(name)}`)
}

export function startMarketUpdate(payload: AdminMarketUpdatePayload): Promise<JsonResult<AdminMarketUpdateStartResponse>> {
  return postJson<AdminMarketUpdateStartResponse>('/api/admin/market_update/run', payload)
}

export function fetchMarketUpdateStatus(): Promise<AdminMarketUpdateProgress> {
  return getJson<AdminMarketUpdateProgress>('/api/admin/market_update/status')
}
