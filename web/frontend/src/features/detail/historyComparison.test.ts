import { describe, expect, it } from 'vitest'
import type { GenerationDetail } from '../../api/research'
import { compareHistory } from './historyComparison'
const generation = (values: number[], dates = ['2024-01-02', '2024-01-03', '2024-01-04']): GenerationDetail => ({
  generation_id: 'a',
  timestamp: '',
  run_id: '',
  status: 'available',
  start: dates[0]!,
  end: dates.at(-1)!,
  source_hash: 'source',
  data_hash: '',
  engine: 'slot',
  parameters: {},
  curve: { dates, net_value: values },
})
describe('history comparison', () => {
  it('recalculates normalized interval return and drawdown, and does not invent data identity', () => {
    const a = generation([2, 2.4, 2.16]),
      b = generation([1, 1.1, 1.21])
    b.parameters = { 'portfolio.max_positions': 5 }
    const result = compareHistory(a, b)!
    expect(result.left.returnRate).toBeCloseTo(0.08)
    expect(result.left.maxDrawdown).toBeCloseTo(-0.1)
    expect(result.right.returnRate).toBeCloseTo(0.21)
    expect(result.differences).toHaveLength(1)
    expect(result.warnings.join('')).toContain('无法确认')
  })
  it('does not fill missing sessions with zeros or report daily Sharpe across gaps', () => {
    const result = compareHistory(generation([1, 1.1, 1.2]), generation([1, 1.3], ['2024-01-02', '2024-01-04']))!
    expect(result.dates).toEqual(['2024-01-02', '2024-01-04'])
    expect(result.left.sharpe).toBeNull()
    expect(compareHistory(generation([1, 2]), generation([1, 2], ['2020-01-02', '2020-01-03']))).toBeNull()
  })
})
