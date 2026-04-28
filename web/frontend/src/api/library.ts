import { getJson } from './http'
import type {
  DailyHoldingsPayload,
  LibraryAnalysisResponse,
  LibraryCatalogResponse,
  LibraryDetailResponse,
  LibraryHealthResponse,
  LibraryMetricsResponse,
  LibraryReportResponse,
  NetValuePayload,
  TradesPayload,
} from '../types/library'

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

export function fetchLibraryReport(name: string): Promise<LibraryReportResponse> {
  return getJson<LibraryReportResponse>(`/api/library/${encodeURIComponent(name)}/report?format=json`)
}

export function libraryExportUrl(format: 'csv' | 'json'): string {
  return `/api/library/export?format=${encodeURIComponent(format)}`
}

export function libraryReportUrl(name: string): string {
  return `/api/library/${encodeURIComponent(name)}/report`
}
