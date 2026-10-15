import { getJson, postJson } from './http'
import type { BacktestProgress, BacktestRunResponse } from '../types/library'

export const STRATEGY_RUN_TASK_STORAGE_KEY = 'jshs.strategyRunTaskId'

export interface BacktestRunPayload {
  names: string[]
  date_overrides?: Record<string, { start_time?: string; end_time?: string }>
}

export function fetchBacktestStatus(taskId: string, signal?: AbortSignal): Promise<BacktestProgress> {
  return getJson<BacktestProgress>(`/api/strategy-runs/${encodeURIComponent(taskId)}`, signal, true)
}

export function startBacktestRun(payload: BacktestRunPayload) {
  return postJson<BacktestRunResponse>('/api/strategy-runs', payload, true)
}

export function loadTrackedStrategyRunId(): string {
  try {
    return String(window.sessionStorage.getItem(STRATEGY_RUN_TASK_STORAGE_KEY) || '').trim()
  } catch {
    return ''
  }
}

export function storeTrackedStrategyRunId(taskId: string): void {
  try {
    const normalized = String(taskId || '').trim()
    if (normalized) window.sessionStorage.setItem(STRATEGY_RUN_TASK_STORAGE_KEY, normalized)
    else window.sessionStorage.removeItem(STRATEGY_RUN_TASK_STORAGE_KEY)
  } catch {
    // Polling remains usable in the current view when session storage is unavailable.
  }
}
