import { describe, expect, it } from 'vitest'
import { buildDailyReturns, buildHoldingStocksByDate, formatDailyReturn, formatHoldingPnl } from './chartDayDetails'

describe('chart daily facts', () => {
  it('uses the preceding trading day and the initial NAV without resetting at a displayed interval', () => {
    const returns = buildDailyReturns(
      { dates: ['2025-01-02', '2025-01-03', '2025-01-06'], net_value: [0.99, 1.089, 0.9801] },
      1,
    )
    expect(returns.get('20250102')).toBeCloseTo(-0.01)
    expect(returns.get('20250103')).toBeCloseTo(0.1)
    expect(returns.get('20250106')).toBeCloseTo(-0.1)
    expect(formatDailyReturn(returns.get('20250103'))).toBe('+10.00%')
  })

  it('does not treat missing values or a missing initial baseline as zero returns', () => {
    const values = [1, null, 1.1, 0, 1.2] as unknown as number[]
    const result = buildDailyReturns({
      dates: ['20250101', '20250102', '20250103', '20250104', '20250105'],
      net_value: values,
    })
    expect([...result.values()]).toEqual([null, null, null, -1, null])
    expect(buildDailyReturns({ dates: ['20250101'], net_value: [] }).size).toBe(0)
    expect(formatDailyReturn(null)).toBe('—')
    expect(formatDailyReturn(0)).toBe('0.00%')
    expect(formatDailyReturn(-0.000001)).toBe('0.00%')
  })

  it('deduplicates stocks across slots and distinguishes known flat dates from absent data', () => {
    const stocks = buildHoldingStocksByDate({
      dates: ['2025-01-02', '2025-01-03'],
      summary_by_date: {},
      holdings_by_date: {
        '20250102': [
          { slot: '1', code: '000001.SZ', shares: 100 },
          { slot: '2', code: '000001.SZ', name: '平安银行', shares: 200 },
          { code: '000002.SZ', name: '已清仓股票', shares: 0 },
          { code: '600000.SH', name: '空头持仓', shares: -100 },
          { slot: '3', shares: 0 },
        ],
      },
    })
    expect(stocks.get('20250102')).toEqual([
      { code: '000001.SZ', name: '平安银行', unrealizedPnl: null, unrealizedPnlPct: null },
      { code: '600000.SH', name: '空头持仓', unrealizedPnl: null, unrealizedPnlPct: null },
    ])
    expect(stocks.get('20250103')).toEqual([])
    expect(stocks.get('20250106')).toBeUndefined()
  })

  it('adds position P&L and weights the return by total cost across duplicate stock slots', () => {
    const result = buildHoldingStocksByDate({
      dates: ['20250102'],
      summary_by_date: {},
      holdings_by_date: {
        '20250102': [
          { code: 'A', shares: 100, cost_value: 1000, unrealized_pnl: 100, unrealized_pnl_pct: 0.1 },
          { code: 'A', shares: 300, cost_value: 3000, unrealized_pnl: -60, unrealized_pnl_pct: -0.02 },
          { code: 'B', shares: 100, cost_value: 1000, unrealized_pnl: 0, unrealized_pnl_pct: 0 },
          { code: 'C', shares: 100, unrealized_pnl: -12.5, unrealized_pnl_pct: -0.025 },
        ],
      },
    })
    expect(result.get('20250102')).toEqual([
      { code: 'A', name: '', unrealizedPnl: 40, unrealizedPnlPct: 0.01 },
      { code: 'B', name: '', unrealizedPnl: 0, unrealizedPnlPct: 0 },
      { code: 'C', name: '', unrealizedPnl: -12.5, unrealizedPnlPct: -0.025 },
    ])
    expect(formatHoldingPnl(1234.5)).toBe('+1,234.50')
    expect(formatHoldingPnl(-12.5)).toBe('-12.50')
    expect(formatHoldingPnl(0)).toBe('0.00')
    expect(formatHoldingPnl(null)).toBe('—')
  })

  it('does not turn partially missing P&L or costs into a complete stock result', () => {
    const result = buildHoldingStocksByDate({
      dates: ['20250102'],
      summary_by_date: {},
      holdings_by_date: {
        '20250102': [
          { code: 'A', shares: 100, cost_value: 1000, unrealized_pnl: 100 },
          { code: 'A', shares: 200, cost_value: 2000, unrealized_pnl: null },
          { code: 'B', shares: 100, cost_value: 1000, unrealized_pnl: -100 },
          { code: 'B', shares: 100, cost_value: null, unrealized_pnl: 50 },
        ],
      },
    })
    expect(result.get('20250102')).toEqual([
      { code: 'A', name: '', unrealizedPnl: null, unrealizedPnlPct: null },
      { code: 'B', name: '', unrealizedPnl: -50, unrealizedPnlPct: null },
    ])
  })
})
