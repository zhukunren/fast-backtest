import { describe, expect, it } from 'vitest'
import { buildNavSelectionStats } from './navSelection'

const dates = ['2025-01-02', '2025-01-03', '2025-01-06', '2025-01-07', '2025-01-08']
const values = [1, 1.2, 0.9, 1.1, 1.1]

describe('NAV selection statistics', () => {
  it('measures the selected path, extrema and daily moves including a flat day', () => {
    const result = buildNavSelectionStats(dates, values, { startIndex: 0, endIndex: 4 })!
    expect(result.returnRate).toBeCloseTo(0.1)
    expect(result.maxDrawdown).toBeCloseTo(-0.25)
    expect(result.amplitude).toBeCloseTo(1 / 3)
    expect(result).toMatchObject({ high: 1.2, low: 0.9, tradingDays: 5, upDays: 2, downDays: 1, flatDays: 1 })
  })
  it('normalizes reversed endpoints without including values outside the selected interval', () => {
    const result = buildNavSelectionStats(dates, values, { startIndex: 3, endIndex: 2 })!
    expect(result.startDate).toBe(dates[2])
    expect(result.endDate).toBe(dates[3])
    expect(result.returnRate).toBeCloseTo(1.1 / 0.9 - 1)
    expect(result.maxDrawdown).toBe(0)
    expect(result.high).toBe(1.1)
  })
  it('does not fabricate statistics for malformed or insufficient data', () => {
    expect(buildNavSelectionStats(dates, values, { startIndex: 1, endIndex: 1 })).toBeNull()
    expect(buildNavSelectionStats(dates, values, { startIndex: -1, endIndex: 3 })).toBeNull()
    expect(buildNavSelectionStats(dates, values, { startIndex: 1, endIndex: 9 })).toBeNull()
    expect(buildNavSelectionStats(dates, [1, 2], { startIndex: 0, endIndex: 1 })).toBeNull()
    expect(buildNavSelectionStats(dates, [1, NaN, 0.9, 1.1, 1.1], { startIndex: 0, endIndex: 2 })).toBeNull()
  })
})
