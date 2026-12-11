import { getJson } from './http'
import type {
  DailyHoldingsPayload,
  DailyHoldingsSummaryPayload,
  EnhancedCompareResponse,
  LibraryAnalysisResponse,
  LibraryCatalogResponse,
  LibraryDetailResponse,
  LibraryHealthResponse,
  LibraryMarketStateResponse,
  LibraryMetricsResponse,
  LibraryReportResponse,
  LibraryReviewResponse,
  NetValuePayload,
  TradesPayload,
  TradeSummaryPayload,
} from '../types/library'

export function fetchLibraryCatalog(signal?: AbortSignal): Promise<LibraryCatalogResponse> {
  return getJson<LibraryCatalogResponse>('/api/strategies', signal)
}

export function fetchLibraryHealth(): Promise<LibraryHealthResponse> {
  return getJson<LibraryHealthResponse>('/api/strategies/health')
}

function resultUrl(name: string, resource: string, generation?: string, format?: 'json'): string {
  const query = new URLSearchParams()
  if (format) query.set('format', format)
  if (generation) query.set('generation', generation)
  const path = `/api/strategies/${encodeURIComponent(name)}/${resource}`
  return query.size ? `${path}?${query}` : path
}

export function fetchLibraryDetail(name: string, generation?: string): Promise<LibraryDetailResponse> {
  return getJson<LibraryDetailResponse>(resultUrl(name, 'detail', generation))
}

export type StrategyResultReader<T> = (name: string, signal?: AbortSignal, generation?: string) => Promise<T>

function resultReader<T>(resource: string, format?: 'json'): StrategyResultReader<T> {
  return (name, signal, generation) => getJson<T>(resultUrl(name, resource, generation, format), signal)
}

export const fetchLibraryNetValue = resultReader<NetValuePayload>('net_value')
export const fetchLibraryTradeRecords = resultReader<TradesPayload>('trades/records')
export const fetchLibraryTradeSummary = resultReader<TradeSummaryPayload>('trades/summary')
export const fetchLibraryHoldingsHistory = resultReader<DailyHoldingsPayload>('holdings/history')
export const fetchLibraryHoldingsSummary = resultReader<DailyHoldingsSummaryPayload>('holdings/summary')
export const fetchLibraryMetrics = resultReader<LibraryMetricsResponse>('metrics')
export const fetchLibraryAnalysis = resultReader<LibraryAnalysisResponse>('analysis')
export const fetchLibraryMarketStates = resultReader<LibraryMarketStateResponse>('market_states')
export const fetchLibraryReview = resultReader<LibraryReviewResponse>('review')
export const fetchLibraryReport = resultReader<LibraryReportResponse>('report', 'json')

export function fetchEnhancedCompare(names: string[], signal?: AbortSignal): Promise<EnhancedCompareResponse> {
  return getJson<EnhancedCompareResponse>(
    `/api/strategies/compare/enhanced?names=${encodeURIComponent(names.join(','))}`,
    signal,
  )
}

export function libraryExportUrl(format: 'csv' | 'json'): string {
  return `/api/strategies/export?format=${encodeURIComponent(format)}`
}

export function libraryReportUrl(name: string, generation?: string): string {
  return resultUrl(name, 'report', generation)
}
