import { getJson } from './http'
import type { NetValuePayload } from '../types/library'

export interface GenerationSummary {
  generation_id: string
  timestamp: string
  run_id: string
  status: 'available' | 'unavailable'
  start: string
  end: string
  source_hash: string
  data_hash: string
  engine: string
  parameters: Record<string, unknown>
}
export interface GenerationDetail extends GenerationSummary {
  curve: NetValuePayload | null
}
export interface GenerationHistory {
  current: string
  items: GenerationSummary[]
  invalid_count: number
}
export interface StockExecution {
  date: string
  side: 'buy' | 'sell'
  price: number
  shares: number | null
  source: string
}
export interface StockHistory {
  generation_id: string
  symbol: string
  price_adjustment: string
  data_as_of: string
  data_hash: string
  bars: Array<{ date: string; ohlc: [number, number, number, number]; volume: number }>
  executions: StockExecution[]
}
const base = (name: string) => `/api/strategies/${encodeURIComponent(name)}/generations`
export const fetchGenerationHistory = (name: string, signal?: AbortSignal) =>
  getJson<GenerationHistory>(base(name), signal)
export const fetchGeneration = (name: string, id: string, signal?: AbortSignal) =>
  getJson<GenerationDetail>(`${base(name)}/${encodeURIComponent(id)}`, signal)
export const fetchStockHistory = (
  name: string,
  id: string,
  symbol: string,
  start: string,
  end: string,
  signal?: AbortSignal,
) =>
  getJson<StockHistory>(
    `${base(name)}/${encodeURIComponent(id)}/stocks/${encodeURIComponent(symbol)}?${new URLSearchParams({ start, end })}`,
    signal,
  )
