import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const factorApi = vi.hoisted(() => ({
  fetchFactorDetail: vi.fn(),
  fetchFactorDailyIc: vi.fn(),
  fetchFactorLayers: vi.fn(),
  fetchFactorExposures: vi.fn(),
}))
vi.mock('../../api/factors', () => factorApi)

import FactorDetailPage from './FactorDetailPage.vue'

const item = {
  name: 'factor_a', title: '质量因子', family: 'quality', hypothesis: '盈利质量改善', source_version: 'v1',
  generation: 'g1', status: 'ready', classification: 'Passed', evidence_tier: 'static_universe',
  static_universe_limitation: '固定静态股票池，不具备 PIT 证据。', objective_horizon: 5, mean_ic: 0.1,
  mean_rank_ic: 0.12, ic_ir: 0.8, rank_ic_ir: 1.1, mean_long_short: 0.03, valid_dates: 120,
  coverage: 0.9, neutralization_state: 'not_requested', evaluation_window: { start_date: '2024-01-01', end_date: '2024-12-31' },
  last_run_time: '2026-08-25', comparability_digest: 'a', diagnostics: [],
} as const

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/factors/factor_a?returnTo=%2Ffactors')
  factorApi.fetchFactorDetail.mockResolvedValue({
    schema_version: 'factor-detail-v1', item,
    run_contract: { factor_direction: 1, preprocessing: {}, dataset_id: 'dataset-a' },
    factor_metrics: { schema_version: 'factor-metrics-v1', metrics: [] },
    horizon_decay: { schema_version: 'factor-horizon-decay-v1', metrics: [{ horizon: 5, mean_ic: 0.1, mean_rank_ic: 0.12, ic_ir: 0.8, rank_ic_ir: 1.1, mean_long_short: 0.03, valid_dates: 120, coverage: 0.9 }] },
    causality: { status: 'passed' }, generations: ['g1'], latest_attempt: null,
  })
  factorApi.fetchFactorDailyIc.mockResolvedValue({ schema_version: 'factor-daily-ic-v1', records: [{ trade_date: '2024-01-02', horizon: 5, count: 100, ic: 0.1, rank_ic: 0.12 }] })
  factorApi.fetchFactorLayers.mockResolvedValue({ schema_version: 'factor-layer-returns-v1', records: [{ trade_date: '2024-01-02', horizon: 5, layer: 1, count: 20, equal_weight_return: 0.02 }] })
  factorApi.fetchFactorExposures.mockResolvedValue({ schema_version: 'factor-exposure-report-v1', status: 'not_requested', daily: [] })
})

describe('FactorDetailPage', () => {
  it('keeps heavy resources lazy until their tabs are selected', async () => {
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' }, attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('质量因子')
    expect(wrapper.text()).toContain('固定静态股票池')
    expect(factorApi.fetchFactorDailyIc).not.toHaveBeenCalled()
    await wrapper.findAll('.factor-tabs button').find(button => button.text() === 'IC')!.trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorDailyIc).toHaveBeenCalledWith('factor_a')
    expect(wrapper.find('.factor-series-chart').exists()).toBe(true)
    expect(wrapper.text()).toContain('2024-01-02')
  })

  it('loads layers and exposures independently and uses a safe return target', async () => {
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    expect(wrapper.get('a[aria-label="返回因子库"]').attributes('href')).toBe('/factors')
    await wrapper.findAll('.factor-tabs button').find(button => button.text() === '分层')!.trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorLayers).toHaveBeenCalledTimes(1)
    await wrapper.findAll('.factor-tabs button').find(button => button.text() === '暴露')!.trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorExposures).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('not_requested')
  })

  it('renders a bounded error state', async () => {
    factorApi.fetchFactorDetail.mockRejectedValueOnce(new Error('detail unavailable'))
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('detail unavailable')
  })
})
