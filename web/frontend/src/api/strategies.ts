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

function strategyResultUrl(name: string, resource: string, generation?: string, format?: 'json'): string {
  const query = new URLSearchParams()
  if (generation) query.set('generation', generation)
  if (format) query.set('format', format)
  const base = `/api/strategies/${encodeURIComponent(name)}/${resource}`
  return query.size ? `${base}?${query}` : base
}

export function fetchLibraryCatalog(signal?: AbortSignal): Promise<LibraryCatalogResponse> {
  return getJson<LibraryCatalogResponse>('/api/strategies', signal)
}

export function fetchLibraryHealth(): Promise<LibraryHealthResponse> {
  return getJson<LibraryHealthResponse>('/api/strategies/health')
}

export function fetchLibraryDetail(name: string): Promise<LibraryDetailResponse> {
  return getJson<LibraryDetailResponse>(`/api/strategies/${encodeURIComponent(name)}/detail`)
}

export function fetchLibraryNetValue(
  name: string,
  signal?: AbortSignal,
  generation?: string,
): Promise<NetValuePayload> {
  return getJson<NetValuePayload>(strategyResultUrl(name, 'net_value', generation), signal)
}

export function fetchLibraryTradeRecords(name: string, generation?: string): Promise<TradesPayload> {
  return getJson<TradesPayload>(strategyResultUrl(name, 'trades/records', generation))
}

export function fetchLibraryTradeSummary(
  name: string,
  signal?: AbortSignal,
  generation?: string,
): Promise<TradeSummaryPayload> {
  return getJson<TradeSummaryPayload>(strategyResultUrl(name, 'trades/summary', generation), signal)
}

export function fetchLibraryHoldingsHistory(
  name: string,
  signal?: AbortSignal,
  generation?: string,
): Promise<DailyHoldingsPayload> {
  return getJson<DailyHoldingsPayload>(strategyResultUrl(name, 'holdings/history', generation), signal)
}

export function fetchLibraryHoldingsSummary(
  name: string,
  signal?: AbortSignal,
  generation?: string,
): Promise<DailyHoldingsSummaryPayload> {
  return getJson<DailyHoldingsSummaryPayload>(strategyResultUrl(name, 'holdings/summary', generation), signal)
}

export function fetchLibraryMetrics(
  name: string,
  signal?: AbortSignal,
  generation?: string,
): Promise<LibraryMetricsResponse> {
  return getJson<LibraryMetricsResponse>(strategyResultUrl(name, 'metrics', generation), signal)
}

export function fetchLibraryAnalysis(name: string, generation?: string): Promise<LibraryAnalysisResponse> {
  return getJson<LibraryAnalysisResponse>(strategyResultUrl(name, 'analysis', generation))
}

export function fetchLibraryMarketStates(name: string, generation?: string): Promise<LibraryMarketStateResponse> {
  return getJson<LibraryMarketStateResponse>(strategyResultUrl(name, 'market_states', generation))
}

export function fetchLibraryReview(name: string, generation?: string): Promise<LibraryReviewResponse> {
  return getJson<LibraryReviewResponse>(strategyResultUrl(name, 'review', generation))
}

export function fetchEnhancedCompare(names: string[], signal?: AbortSignal): Promise<EnhancedCompareResponse> {
  return getJson<EnhancedCompareResponse>(
    `/api/strategies/compare/enhanced?names=${encodeURIComponent(names.join(','))}`,
    signal,
  )
}

export function fetchLibraryReport(name: string, generation?: string): Promise<LibraryReportResponse> {
  return getJson<LibraryReportResponse>(strategyResultUrl(name, 'report', generation, 'json'))
}

export function libraryExportUrl(format: 'csv' | 'json'): string {
  return `/api/strategies/export?format=${encodeURIComponent(format)}`
}

export function libraryReportUrl(name: string, generation?: string): string {
  return strategyResultUrl(name, 'report', generation)
}
