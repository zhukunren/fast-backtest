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

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: Error) => void
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise
    reject = rejectPromise
  })
  return { promise, resolve, reject }
}

const item = {
  name: 'factor_a',
  title: '质量因子',
  family: 'quality',
  hypothesis: '盈利质量改善',
  source_version: 'v1',
  generation: 'g1',
  status: 'ready',
  classification: 'Passed',
  evidence_tier: 'static_universe',
  static_universe_limitation: '固定静态股票池，不具备 PIT 证据。',
  objective_horizon: 5,
  mean_ic: 0.1,
  mean_rank_ic: 0.12,
  ic_ir: 0.8,
  rank_ic_ir: 1.1,
  mean_long_short: 0.03,
  valid_dates: 120,
  coverage: 0.9,
  neutralization_state: 'not_requested',
  evaluation_window: { start_date: '2024-01-01', end_date: '2024-12-31' },
  last_run_time: '2026-08-25',
  comparability_digest: 'a',
  diagnostics: [],
} as const

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/factors/factor_a?returnTo=%2Ffactors')
  factorApi.fetchFactorDetail.mockResolvedValue({
    schema_version: 'factor-detail-v1',
    item,
    run_contract: { factor_direction: 1, preprocessing: {}, dataset_id: 'dataset-a' },
    factor_metrics: { schema_version: 'factor-metrics-v1', metrics: [] },
    horizon_decay: {
      schema_version: 'factor-horizon-decay-v1',
      metrics: [
        {
          horizon: 5,
          mean_ic: 0.1,
          mean_rank_ic: 0.12,
          ic_ir: 0.8,
          rank_ic_ir: 1.1,
          mean_long_short: 0.03,
          valid_dates: 120,
          coverage: 0.9,
        },
      ],
    },
    causality: { status: 'passed' },
    generations: ['g1'],
    latest_attempt: null,
  })
  factorApi.fetchFactorDailyIc.mockResolvedValue({
    schema_version: 'factor-daily-ic-v1',
    records: [{ trade_date: '2024-01-02', horizon: 5, count: 100, ic: 0.1, rank_ic: 0.12 }],
  })
  factorApi.fetchFactorLayers.mockResolvedValue({
    schema_version: 'factor-layer-returns-v1',
    records: [{ trade_date: '2024-01-02', horizon: 5, layer: 1, count: 20, equal_weight_return: 0.02 }],
  })
  factorApi.fetchFactorExposures.mockResolvedValue({
    schema_version: 'factor-exposure-report-v1',
    status: 'not_requested',
    daily: [],
  })
})

describe('FactorDetailPage', () => {
  it('keeps heavy resources lazy until their tabs are selected', async () => {
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' }, attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('质量因子')
    expect(wrapper.text()).toContain('静态股票池限制')
    expect(factorApi.fetchFactorDailyIc).not.toHaveBeenCalled()
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === 'IC')!
      .trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorDailyIc).toHaveBeenCalledWith('factor_a', 'g1')
    expect(wrapper.find('.factor-series-chart').exists()).toBe(true)
    expect(wrapper.text()).toContain('2024-01-02')
  })

  it('loads layers and exposures independently and uses a safe return target', async () => {
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    expect(wrapper.get('a[aria-label="返回因子库"]').attributes('href')).toBe('/factors')
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '分层')!
      .trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorLayers).toHaveBeenCalledTimes(1)
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '暴露')!
      .trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorExposures).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('未启用中性化')
  })

  it('renders layer, exposure, and decay analysis when the enhanced artifacts are present', async () => {
    factorApi.fetchFactorDetail.mockResolvedValueOnce({
      schema_version: 'factor-detail-v1',
      item,
      run_contract: { factor_direction: 1, preprocessing: {}, dataset_id: 'dataset-a' },
      factor_metrics: { schema_version: 'factor-metrics-v1', metrics: [] },
      horizon_decay: {
        schema_version: 'factor-horizon-decay-v1',
        metrics: [],
        horizons: [
          {
            horizon: 5,
            mean_ic: 0.1,
            mean_rank_ic: 0.12,
            ic_ir: 0.8,
            rank_ic_ir: 1.1,
            mean_long_short: 0.03,
            valid_dates: 120,
            coverage: 0.9,
            rank_ic_retention: 0.8,
            rank_ic_delta_from_reference: -0.03,
            mean_high_to_low_spearman: 0.7,
          },
        ],
        summary: {
          reference_horizon: 1,
          peak_mean_rank_ic_horizon: 1,
          rank_ic_trend: 'decaying',
          estimated_half_retention_horizon: 9.5,
          label: 'label diagnostic',
        },
      },
      causality: { status: 'passed' },
      generations: ['g1'],
      latest_attempt: null,
    })
    factorApi.fetchFactorLayers.mockResolvedValueOnce({
      schema_version: 'factor-layer-returns-v1',
      records: [{ trade_date: '2024-01-02', horizon: 5, layer: 1, count: 20, equal_weight_return: 0.02 }],
      analysis: {
        schema_version: 'factor-layer-analysis-v1',
        horizons: [
          {
            horizon: 5,
            overlapping_forward_labels: true,
            total_dates: 10,
            complete_quantile_dates: 8,
            partial_quantile_dates: 2,
            quantiles: [1, 2],
            layers: [
              {
                layer: 1,
                observations: 10,
                mean_forward_return: 0.02,
                return_std: 0.01,
                return_ir: 2,
                positive_return_ratio: 0.8,
                compounded_forward_label_return: 0.2,
                mean_member_count: 20,
                membership_turnover_observations: 9,
                mean_membership_turnover: 0.3,
              },
              {
                layer: 2,
                observations: 10,
                mean_forward_return: -0.01,
                return_std: 0.02,
                return_ir: -0.5,
                positive_return_ratio: 0.4,
                compounded_forward_label_return: -0.1,
                mean_member_count: 20,
                membership_turnover_observations: 9,
                mean_membership_turnover: 0.2,
              },
            ],
            long_short: { observations: 8, mean_forward_return: 0.03, return_ir: 1.2, positive_return_ratio: 0.8 },
            monotonicity: { valid_dates: 8, mean_high_to_low_spearman: 0.7, positive_ratio: 0.75 },
          },
        ],
      },
    })
    factorApi.fetchFactorExposures.mockResolvedValueOnce({
      schema_version: 'factor-exposure-report-v1',
      status: 'applied',
      summary: {
        total_dates: 10,
        fitted_dates: 9,
        fully_fitted_dates: 8,
        partial_dates: 1,
        mean_r_squared: 0.5,
        mean_explained_variance: 0.5,
        mean_residual_std: 0.1,
        mean_intercept: 0,
      },
      exposures: [
        {
          name: 'size',
          correlation_dates: 9,
          mean_pre_correlation: 0.6,
          mean_post_correlation: 0.01,
          mean_abs_pre_correlation: 0.6,
          mean_abs_post_correlation: 0.01,
          mean_abs_correlation_reduction: 0.59,
          coefficient_dates: 9,
          mean_coefficient: 0.2,
        },
      ],
      daily: [
        {
          trade_date: '2024-01-02',
          status: 'ok',
          candidate_samples: 100,
          fitted_samples: 100,
          r_squared: 0.5,
          residual_std: 0.1,
        },
      ],
    })
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '衰减')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('半保留周期')
    expect(wrapper.text()).toContain('随周期衰减')
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '分层')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('完整分位日')
    expect(wrapper.text()).toContain('Q1-QN')
    expect(wrapper.text()).toContain('累计标签收益')
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '暴露')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('中性化前相关')
    expect(wrapper.text()).toContain('size')
    expect(wrapper.text()).toContain('拟合日期')
  })

  it('falls back to legacy metrics when an enhanced decay payload has no rows', async () => {
    factorApi.fetchFactorDetail.mockResolvedValueOnce({
      schema_version: 'factor-detail-v1',
      item,
      run_contract: { factor_direction: 1, preprocessing: {}, dataset_id: 'dataset-a' },
      factor_metrics: { schema_version: 'factor-metrics-v1', metrics: [] },
      horizon_decay: {
        schema_version: 'factor-horizon-decay-v1',
        horizons: [],
        metrics: [
          {
            horizon: 5,
            mean_ic: 0.1,
            mean_rank_ic: 0.12,
            ic_ir: 0.8,
            rank_ic_ir: 1.1,
            mean_long_short: 0.03,
            valid_dates: 120,
            coverage: 0.9,
          },
        ],
      },
      causality: { status: 'passed' },
      generations: ['g1'],
      latest_attempt: null,
    })
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '衰减')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('0.120')
  })

  it('puts stale result reasons before metrics and retains real zero values', async () => {
    factorApi.fetchFactorDetail.mockResolvedValueOnce({
      item: {
        ...item,
        status: 'stale',
        classification: 'Invalid',
        mean_rank_ic: null,
        mean_long_short: 0,
        coverage: null,
        diagnostics: ['stale factor_sha256', 'stale description_sha256'],
      },
    })
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    expect(wrapper.get('.factor-availability').text()).toContain('因子源码已变化、因子说明已变化')
    expect(wrapper.get('.factor-availability').text()).toContain('重新评价')
    expect(wrapper.get('.factor-metric-strip').text()).toContain('未生成')
    expect(wrapper.get('.factor-metric-strip').text()).toContain('0.00%')
    expect(wrapper.get('.factor-evidence-banner').find('svg.lucide-check-circle-2').exists()).toBe(false)
    expect(wrapper.emitted('page-title')).toEqual([[{ name: 'factor_a', title: '质量因子' }]])
  })

  it('restores research record deep links and writes the same tab IDs', async () => {
    window.history.replaceState({}, '', '/factors/factor_a?tab=contract&returnTo=%2Ffactors')
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' }, attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('#factor-research-record-tabs').isVisible()).toBe(true)
    expect(wrapper.get('.factor-detail-section h2').text()).toBe('研究合同')
    await wrapper
      .findAll('#factor-research-record-tabs button')
      .find((button) => button.text() === '结果版本')!
      .trigger('click')
    expect(window.location.search).toContain('tab=generations')
    expect(window.location.search).toContain('returnTo=%2Ffactors')
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '概览')!
      .trigger('click')
    expect(window.location.search).not.toContain('tab=')
    expect(factorApi.fetchFactorDailyIc).not.toHaveBeenCalled()
  })

  it('does not rewrite another page query when browser history leaves the factor detail', async () => {
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    window.history.replaceState({}, '', '/strategies/a?tab=positions')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(window.location.search).toBe('?tab=positions')
    wrapper.unmount()
  })

  it('renders a bounded error state', async () => {
    factorApi.fetchFactorDetail.mockRejectedValueOnce(new Error('detail unavailable'))
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('detail unavailable')
  })

  it('defaults to the objective horizon and sorts each selected horizon by date', async () => {
    factorApi.fetchFactorDailyIc.mockResolvedValue({
      schema_version: 'factor-daily-ic-v1',
      records: [
        { trade_date: '2024-01-03', horizon: 5, rank_ic: 0.3 },
        { trade_date: '2024-01-02', horizon: 1, rank_ic: 0.2 },
        { trade_date: '2024-01-01', horizon: 5, rank_ic: 0.1 },
      ],
    })
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === 'IC')!
      .trigger('click')
    await flushPromises()
    expect((wrapper.get('select[aria-label="IC 周期"]').element as HTMLSelectElement).value).toBe('5')
    expect(
      wrapper.findAll('tbody tr').map((row) =>
        row
          .findAll('td')
          .slice(0, 2)
          .map((cell) => cell.text()),
      ),
    ).toEqual([
      ['2024-01-01', '5'],
      ['2024-01-03', '5'],
    ])
    await wrapper.get('select[aria-label="IC 周期"]').setValue('1')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.get('tbody tr').text()).toContain('2024-01-02')
  })

  it('refreshes the active resource and invalidates all other cached resources', async () => {
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    for (const tab of ['分层', '暴露', 'IC']) {
      await wrapper
        .findAll('.factor-tabs button')
        .find((button) => button.text() === tab)!
        .trigger('click')
      await flushPromises()
    }
    factorApi.fetchFactorDetail.mockResolvedValueOnce({ item: { ...item, generation: 'g2' } })
    factorApi.fetchFactorDailyIc.mockResolvedValueOnce({
      schema_version: 'factor-daily-ic-v1',
      records: [{ trade_date: '2024-02-01', horizon: 5, rank_ic: 0.4 }],
    })
    await wrapper.get('button[aria-label="刷新详情"]').trigger('click')
    await flushPromises()
    expect(factorApi.fetchFactorDailyIc).toHaveBeenCalledTimes(2)
    expect(wrapper.get('tbody').text()).toContain('2024-02-01')
    expect(wrapper.get('tbody').text()).not.toContain('2024-01-02')
    for (const tab of ['分层', '暴露']) {
      await wrapper
        .findAll('.factor-tabs button')
        .find((button) => button.text() === tab)!
        .trigger('click')
      await flushPromises()
    }
    expect(factorApi.fetchFactorLayers).toHaveBeenCalledTimes(2)
    expect(factorApi.fetchFactorExposures).toHaveBeenCalledTimes(2)
  })

  it('ignores a stale resource response after refreshing to a new generation', async () => {
    const stale = deferred<unknown>()
    factorApi.fetchFactorDailyIc.mockReturnValueOnce(stale.promise)
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === 'IC')!
      .trigger('click')
    await wrapper.get('button[aria-label="刷新详情"]').trigger('click')
    await flushPromises()
    stale.resolve({
      schema_version: 'factor-daily-ic-v1',
      records: [{ trade_date: '1999-01-01', horizon: 5, rank_ic: -0.9 }],
    })
    await flushPromises()
    expect(wrapper.get('tbody').text()).toContain('2024-01-02')
    expect(wrapper.text()).not.toContain('1999-01-01')
  })

  it('ignores an old detail response when the route changes before loading finishes', async () => {
    const stale = deferred<unknown>()
    factorApi.fetchFactorDetail.mockReturnValueOnce(stale.promise)
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    factorApi.fetchFactorDetail.mockResolvedValueOnce({ item: { ...item, name: 'factor_b', title: 'Factor B' } })
    await wrapper.setProps({ name: 'factor_b' })
    await flushPromises()
    stale.resolve({ item })
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('Factor B')
    expect(factorApi.fetchFactorDetail).toHaveBeenCalledWith('factor_b')
  })

  it('does not let a hidden tab request change the active tab loading or error state', async () => {
    const stale = deferred<unknown>()
    const current = deferred<unknown>()
    factorApi.fetchFactorDailyIc.mockReturnValueOnce(stale.promise)
    factorApi.fetchFactorLayers.mockReturnValueOnce(current.promise)
    const wrapper = mount(FactorDetailPage, { props: { name: 'factor_a' } })
    await flushPromises()
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === 'IC')!
      .trigger('click')
    await wrapper
      .findAll('.factor-tabs button')
      .find((button) => button.text() === '分层')!
      .trigger('click')
    stale.reject(new Error('obsolete IC error'))
    await flushPromises()
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    current.resolve({ schema_version: 'factor-layer-returns-v1', records: [] })
    await flushPromises()
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(false)
  })
})
