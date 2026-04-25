import { getJson } from './http'
import type {
  DailyHoldingsPayload,
  LibraryCatalogResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  NetValuePayload,
  TradesPayload,
} from '../types/library'

export function fetchLibraryCatalog(): Promise<LibraryCatalogResponse> {
  return getJson<LibraryCatalogResponse>('/api/library')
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
