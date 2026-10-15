import { describe, expect, it } from 'vitest'
import { factorDiagnosticSummary, factorMetric, factorStatusLabel, neutralizationLabel } from './factorPresentation'

describe('factorPresentation', () => {
  it('distinguishes missing metrics from real zero and preserves signed values', () => {
    expect(factorMetric(null)).toBe('未生成')
    expect(factorMetric(undefined, true)).toBe('未生成')
    expect(factorMetric(Number.NaN)).toBe('未生成')
    expect(factorMetric(0)).toBe('0.000')
    expect(factorMetric(0, true)).toBe('0.00%')
    expect(factorMetric(-0.0123, true)).toBe('-1.23%')
  })
  it('prioritizes availability and translates known diagnostics without exposing internal hashes', () => {
    expect(factorStatusLabel('Passed', 'stale')).toBe('结果已过期')
    expect(factorStatusLabel('Invalid', 'unpublished')).toBe('尚未生成结果')
    expect(factorDiagnosticSummary(['stale factor_sha256', 'stale description_sha256', 'stale factor_sha256'])).toBe(
      '因子源码已变化、因子说明已变化',
    )
    expect(neutralizationLabel('not_requested')).toBe('未启用中性化')
  })
})
