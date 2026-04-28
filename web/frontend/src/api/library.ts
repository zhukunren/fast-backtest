import { getJson } from './http'
import type {
  ApiEnvelope,
  DailyHoldingsPayload,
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
} from '../types/library'

async function getApiData<T>(url: string): Promise<T> {
  const payload = await getJson<ApiEnvelope<T>>(url)
  if (!payload.ok || payload.data == null) {
    throw new Error(payload.error?.code || 'request_failed')
  }
  return payload.data
}

export function fetchLibraryCatalog(): Promise<LibraryCatalogResponse> {
  return getJson<LibraryCatalogResponse>('/api/library')
}

export function fetchLibraryHealth(): Promise<LibraryHealthResponse> {
  return getJson<LibraryHealthResponse>('/api/library/health')
}

export function fetchLibraryDetail(name: string): Promise<LibraryDetailResponse> {
  return getJson<LibraryDetailResponse>(`/api/library/${encodeURIComponent(name)}/detail`)
}

export function fetchLibraryNetValue(name: string): Promise<NetValuePayload> {
  return getJson<NetValuePayload>(`/api/library/${encodeURIComponent(name)}/net_value`)
}

export function fetchLibraryTrades(name: string): Promise<TradesPayload> {
  return getJson<TradesPayload>(`/api/library/${encodeURIComponent(name)}/trades`)
}

export function fetchLibraryHoldings(name: string): Promise<DailyHoldingsPayload> {
  return getJson<DailyHoldingsPayload>(`/api/library/${encodeURIComponent(name)}/holdings`)
}

export function fetchLibraryMetrics(name: string): Promise<LibraryMetricsResponse> {
  return getJson<LibraryMetricsResponse>(`/api/library/${encodeURIComponent(name)}/metrics`)
}

export function fetchLibraryAnalysis(name: string): Promise<LibraryAnalysisResponse> {
  return getJson<LibraryAnalysisResponse>(`/api/library/${encodeURIComponent(name)}/analysis`)
}

export function fetchLibraryMarketStates(name: string): Promise<LibraryMarketStateResponse> {
  return getApiData<LibraryMarketStateResponse>(`/api/v2/library/${encodeURIComponent(name)}/market_states`)
}

export function fetchLibraryReview(name: string): Promise<LibraryReviewResponse> {
  return getApiData<LibraryReviewResponse>(`/api/v2/library/${encodeURIComponent(name)}/review`)
}

export function fetchEnhancedCompare(names: string[]): Promise<EnhancedCompareResponse> {
  return getApiData<EnhancedCompareResponse>(`/api/v2/compare?names=${encodeURIComponent(names.join(','))}`)
}

export function fetchLibraryReport(name: string): Promise<LibraryReportResponse> {
  return getJson<LibraryReportResponse>(`/api/library/${encodeURIComponent(name)}/report?format=json`)
}

export function libraryExportUrl(format: 'csv' | 'json'): string {
  return `/api/library/export?format=${encodeURIComponent(format)}`
}

export function libraryReportUrl(name: string): string {
  return `/api/library/${encodeURIComponent(name)}/report`
}
