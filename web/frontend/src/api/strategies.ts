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

export function fetchLibraryDetail(name: string): Promise<LibraryDetailResponse> {
  return getJson<LibraryDetailResponse>(`/api/strategies/${encodeURIComponent(name)}/detail`)
}

export function fetchLibraryNetValue(name: string, signal?: AbortSignal): Promise<NetValuePayload> {
  return getJson<NetValuePayload>(`/api/strategies/${encodeURIComponent(name)}/net_value`, signal)
}

export function fetchLibraryTradeRecords(name: string): Promise<TradesPayload> {
  return getJson<TradesPayload>(`/api/strategies/${encodeURIComponent(name)}/trades/records`)
}

export function fetchLibraryTradeSummary(name: string, signal?: AbortSignal): Promise<TradeSummaryPayload> {
  return getJson<TradeSummaryPayload>(`/api/strategies/${encodeURIComponent(name)}/trades/summary`, signal)
}

export function fetchLibraryHoldingsHistory(name: string, signal?: AbortSignal): Promise<DailyHoldingsPayload> {
  return getJson<DailyHoldingsPayload>(`/api/strategies/${encodeURIComponent(name)}/holdings/history`, signal)
}

export function fetchLibraryHoldingsSummary(name: string, signal?: AbortSignal): Promise<DailyHoldingsSummaryPayload> {
  return getJson<DailyHoldingsSummaryPayload>(`/api/strategies/${encodeURIComponent(name)}/holdings/summary`, signal)
}

export function fetchLibraryMetrics(name: string, signal?: AbortSignal): Promise<LibraryMetricsResponse> {
  return getJson<LibraryMetricsResponse>(`/api/strategies/${encodeURIComponent(name)}/metrics`, signal)
}

export function fetchLibraryAnalysis(name: string): Promise<LibraryAnalysisResponse> {
  return getJson<LibraryAnalysisResponse>(`/api/strategies/${encodeURIComponent(name)}/analysis`)
}

export function fetchLibraryMarketStates(name: string): Promise<LibraryMarketStateResponse> {
  return getJson<LibraryMarketStateResponse>(`/api/strategies/${encodeURIComponent(name)}/market_states`)
}

export function fetchLibraryReview(name: string): Promise<LibraryReviewResponse> {
  return getJson<LibraryReviewResponse>(`/api/strategies/${encodeURIComponent(name)}/review`)
}

export function fetchEnhancedCompare(names: string[], signal?: AbortSignal): Promise<EnhancedCompareResponse> {
  return getJson<EnhancedCompareResponse>(
    `/api/strategies/compare/enhanced?names=${encodeURIComponent(names.join(','))}`,
    signal,
  )
}

export function fetchLibraryReport(name: string): Promise<LibraryReportResponse> {
  return getJson<LibraryReportResponse>(`/api/strategies/${encodeURIComponent(name)}/report?format=json`)
}

export function libraryExportUrl(format: 'csv' | 'json'): string {
  return `/api/strategies/export?format=${encodeURIComponent(format)}`
}

export function libraryReportUrl(name: string): string {
  return `/api/strategies/${encodeURIComponent(name)}/report`
}
