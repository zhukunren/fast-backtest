import type { DailyHoldingRow, DailyHoldingsPayload, NetValuePayload } from '../types/library'

export interface ChartHoldingStock {
  code: string
  name: string
  unrealizedPnl: number | null
  unrealizedPnlPct: number | null
}

export function chartDateKey(value: string): string {
  return String(value || '').replaceAll('-', '')
}

export function buildDailyReturns(data: NetValuePayload | null, baseline: number | null = null) {
  const result = new Map<string, number | null>()
  const dates = data?.dates || []
  const values = data?.net_value || []
  if (dates.length !== values.length) return result
  for (let index = 0; index < dates.length; index += 1) {
    const current = values[index]
    const previous = index ? values[index - 1] : baseline
    const rate =
      typeof current === 'number' &&
      Number.isFinite(current) &&
      current >= 0 &&
      typeof previous === 'number' &&
      Number.isFinite(previous) &&
      previous > 0
        ? current / previous - 1
        : null
    result.set(chartDateKey(dates[index]!), rate !== null && Number.isFinite(rate) ? rate : null)
  }
  return result
}

export function formatDailyReturn(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const percent = Number((value * 100).toFixed(2))
  return `${percent > 0 ? '+' : ''}${percent.toFixed(2)}%`
}

export function formatHoldingPnl(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—'
  const rounded = Number(value.toFixed(2))
  return `${rounded > 0 ? '+' : ''}${rounded.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function stockIdentity(row: DailyHoldingRow): Pick<ChartHoldingStock, 'code' | 'name'> | null {
  const code = typeof row.code === 'string' ? row.code.trim() : ''
  const name = typeof row.name === 'string' ? row.name.trim() : ''
  if (!code && !name) return null
  // Empty slots are not positions; negative quantities can represent shorts.
  const quantity = row.shares ?? row.holding_value
  if (typeof quantity === 'number' && (!Number.isFinite(quantity) || quantity === 0)) return null
  return { code, name }
}

export function buildHoldingStocksByDate(payload: DailyHoldingsPayload | null | undefined) {
  const result = new Map<string, ChartHoldingStock[]>()
  if (!payload) return result
  // The history's dates include flat days even when no position rows were exported.
  for (const date of payload.dates) result.set(chartDateKey(date), [])
  for (const [date, rows] of Object.entries(payload.holdings_by_date)) {
    const stocks = new Map<
      string,
      {
        stock: Pick<ChartHoldingStock, 'code' | 'name'>
        count: number
        pnl: number
        pnlComplete: boolean
        cost: number
        costComplete: boolean
        singleRate: number | null
      }
    >()
    for (const row of rows) {
      const stock = stockIdentity(row)
      if (!stock) continue
      const key = stock.code || stock.name
      const group = stocks.get(key) || {
        stock,
        count: 0,
        pnl: 0,
        pnlComplete: true,
        cost: 0,
        costComplete: true,
        singleRate: null,
      }
      if (!group.stock.name && stock.name) group.stock = stock
      group.count += 1
      const pnl = finiteNumber(row.unrealized_pnl)
      const cost = finiteNumber(row.cost_value)
      if (pnl === null) group.pnlComplete = false
      else group.pnl += pnl
      if (cost === null || cost <= 0) group.costComplete = false
      else group.cost += cost
      group.singleRate = finiteNumber(row.unrealized_pnl_pct)
      stocks.set(key, group)
    }
    result.set(
      chartDateKey(date),
      [...stocks.values()].map((group) => ({
        ...group.stock,
        unrealizedPnl: group.pnlComplete ? finiteNumber(group.pnl) : null,
        // Rates are weighted by acquisition cost, never added or averaged across slots.
        unrealizedPnlPct:
          group.pnlComplete && group.costComplete && group.cost > 0
            ? finiteNumber(group.pnl / group.cost)
            : group.count === 1
              ? group.singleRate
              : null,
      })),
    )
  }
  return result
}
