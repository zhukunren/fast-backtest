import type { InjectionKey } from 'vue'
import type { TableRow } from '../../types/library'
export type StockSource = 'trades' | 'holdings'
export interface StockSelection {
  symbol: string
  date: string
  generation: string
}
export const STOCK_DRILLDOWN: InjectionKey<(symbol: string, row: TableRow, source: StockSource) => void> =
  Symbol('stock-drilldown')
export function stockSymbol(column: { key: string; label: string }, value: unknown): string {
  if (!/股票|证券|代码|stock|symbol|code/i.test(`${column.key} ${column.label}`)) return ''
  return (
    String(value ?? '')
      .toUpperCase()
      .match(/\b\d{6}\.(?:SZ|SH|BJ)\b/)?.[0] || ''
  )
}
