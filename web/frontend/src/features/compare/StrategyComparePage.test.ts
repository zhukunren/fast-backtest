import { flushPromises, shallowMount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import type { EnhancedCompareResponse, LibraryCatalogResponse, NetValuePayload } from '../../types/library'
import BacktestPeriodDialog from '../../components/BacktestPeriodDialog.vue'
import { workspaceTasks, trackBacktest } from '../../stores/workspaceTasks'
import StrategyComparePage from './StrategyComparePage.vue'

const libraryApi = vi.hoisted(() => ({
  fetchComparisonPage: vi.fn(),
  fetchEnhancedCompare: vi.fn(),
  fetchLibraryCatalog: vi.fn(),
  fetchLibraryNetValue: vi.fn(),
}))

vi.mock('../../api/strategies', () => libraryApi)
const backtestApi = vi.hoisted(() => ({
  startBacktestRun: vi.fn(),
  fetchBacktestStatus: vi.fn(),
  loadTrackedStrategyRunId: vi.fn(() => ''),
}))
vi.mock('../../api/backtest', () => backtestApi)

const catalog: LibraryCatalogResponse = {
  overview: { total: 2, cached: 2, completed: 2, positive: 2 },
  filters: { families: [], statuses: [] },
  items: [
    {
      name: 'alpha',
      title: 'Alpha 动量',
      cache_generation_id: 'run-alpha',
      cum_return: 0.2,
      max_drawdown: -0.08,
      win_rate: 0.61,
      trade_count: 22,
    },
    {
      name: 'beta',
      title: 'Beta 反转',
      cache_generation_id: 'run-beta',
      cum_return: 0.12,
      max_drawdown: -0.05,
      win_rate: 0.54,
      trade_count: 18,
    },
  ],
}

const netValues: Record<string, NetValuePayload> = {
  alpha: {
    dates: ['2025-01-02', '2025-01-03', '2025-01-06'],
    net_value: [1, 1.01, 1.03],
    excess_net_value: [1, 1.005, 1.015],
    benchmark_label: '创业板指',
  },
  beta: {
    dates: ['2025-01-02', '2025-01-03', '2025-01-06'],
    net_value: [1, 0.99, 1.02],
    excess_net_value: [1, 0.985, 1.005],
    benchmark_label: '创业板指',
  },
}

const enhanced: EnhancedCompareResponse = {
  names: ['alpha', 'beta'],
  strategies: [
    { name: 'alpha', title: 'Alpha 动量', score: 88.5, grade: 'A', cum_return: 0.2 },
    { name: 'beta', title: 'Beta 反转', score: 79.2, grade: 'B', cum_return: 0.12 },
  ],
}

function comparisonPage(curves: Record<string, NetValuePayload> = netValues) {
  return {
    curves,
    generations: Object.fromEntries(Object.keys(curves).map((name) => [name, `run-${name}`])),
    comparison: enhanced,
    score_error: null,
  }
}

const CompareChartsPanelStub = defineComponent({
  name: 'CompareChartsPanelStub',
  props: { curves: { type: Object, required: true } },
  template: '<div data-testid="compare-charts"></div>',
})

const CompareReturnHeatmapPanelStub = defineComponent({
  name: 'CompareReturnHeatmapPanelStub',
  props: { strategies: { type: Array, required: true } },
  template: '<div data-testid="compare-heatmap"></div>',
})

const CorrelationMatrixPanelStub = defineComponent({
  name: 'CorrelationMatrixPanelStub',
  props: {
    strategies: { type: Array, required: true },
    dates: { type: Array, required: true },
  },
  template: '<div data-testid="correlation-matrix"></div>',
})

function mountPage(names = ['alpha', 'beta']) {
  return shallowMount(StrategyComparePage, {
    props: { names, returnTo: '/?family=momentum' },
    global: {
      stubs: {
        CompareChartsPanel: CompareChartsPanelStub,
        CompareReturnHeatmapPanel: CompareReturnHeatmapPanelStub,
        CorrelationMatrixPanel: CorrelationMatrixPanelStub,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  workspaceTasks.value = []
  window.history.replaceState({}, '', '/strategies/compare?names=alpha,beta')
  window.sessionStorage.clear()
  libraryApi.fetchLibraryCatalog.mockResolvedValue(catalog)
  libraryApi.fetchComparisonPage.mockResolvedValue(comparisonPage())
  libraryApi.fetchEnhancedCompare.mockResolvedValue(enhanced)
})

describe('StrategyComparePage', () => {
  it('submits equal dates for all selected strategies and refreshes comparison after successful completion', async () => {
    backtestApi.startBacktestRun.mockResolvedValue({
      ok: true,
      status: 202,
      data: { progress: { task_id: 'unified', running: true, total: 2, completed: 0 } },
    })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '统一区间并回测')!
      .trigger('click')
    wrapper.findComponent(BacktestPeriodDialog).vm.$emit('submit', { start_time: '20240101', end_time: '20241231' })
    await flushPromises()
    expect(backtestApi.startBacktestRun).toHaveBeenCalledWith({
      names: ['alpha', 'beta'],
      date_overrides: {
        alpha: { start_time: '20240101', end_time: '20241231' },
        beta: { start_time: '20240101', end_time: '20241231' },
      },
    })
    const requests = libraryApi.fetchLibraryCatalog.mock.calls.length
    trackBacktest({
      task_id: 'unified',
      running: false,
      total: 2,
      completed: 2,
      results: [{ status: 'completed' }, { status: 'completed' }],
    })
    await flushPromises()
    expect(libraryApi.fetchLibraryCatalog.mock.calls.length).toBeGreaterThan(requests)
    expect(workspaceTasks.value[0]?.href).toContain('task=unified')
  })
  it('does not treat an unrelated busy task as an accepted comparison backtest', async () => {
    backtestApi.startBacktestRun.mockResolvedValue({
      ok: false,
      status: 409,
      data: { progress: { task_id: 'other', running: true } },
    })
    const wrapper = mountPage()
    await flushPromises()
    wrapper.findComponent(BacktestPeriodDialog).vm.$emit('submit', { start_time: '20240101', end_time: '20241231' })
    await flushPromises()
    expect(wrapper.findComponent(BacktestPeriodDialog).props('error')).toContain('已有回测任务')
    expect(workspaceTasks.value).toHaveLength(0)
  })

  it.each([
    [0.2, 'metric-up'],
    [-0.2, 'metric-down'],
    [0, ''],
  ])('uses return direction colors for %s and keeps ratios neutral', async (value, tone) => {
    libraryApi.fetchLibraryCatalog.mockResolvedValue({
      ...catalog,
      items: [
        { ...catalog.items[0], cum_return: value, calmar: 2 },
        { ...catalog.items[1], cum_return: Number(value) - 0.1, calmar: 1 },
      ],
    })
    const wrapper = mountPage()
    await flushPromises()
    const conclusionValues = wrapper.findAll('.compare-conclusion-grid dd > span')
    expect(conclusionValues[0].attributes('class') || '').toBe(tone)
    expect(conclusionValues[1].classes()).toContain('metric-down')
    expect(conclusionValues[2].classes()).not.toContain('metric-up')
    expect(conclusionValues[2].classes()).not.toContain('metric-down')
    const summaryValues = wrapper.find('.compare-summary-card').findAll('.compare-summary-value')
    expect(summaryValues[0].classes().filter((className) => className.startsWith('metric-'))).toEqual(
      tone ? [tone] : [],
    )
    expect(summaryValues[1].classes()).toContain('metric-down')
    wrapper.unmount()
  })

  it.each([2, 3, 4])('lays out %i strategies evenly and puts curves before repeated metrics', async (count) => {
    const names = ['alpha', 'beta', 'gamma', 'delta'].slice(0, count)
    libraryApi.fetchLibraryCatalog.mockResolvedValue({
      ...catalog,
      items: names.map((name, index) => ({ ...catalog.items[index % 2], name, title: `${name} 策略` })),
    })
    libraryApi.fetchComparisonPage.mockResolvedValue(
      comparisonPage(Object.fromEntries(names.map((name) => [name, netValues.alpha]))),
    )
    const wrapper = mountPage(names)
    await flushPromises()
    expect(wrapper.findAll('.compare-summary-card')).toHaveLength(count)
    expect(wrapper.get('.compare-summary-grid').attributes('style')).toContain(`--compare-strategy-count: ${count}`)
    expect(wrapper.findAll('button').filter((button) => /选择策略|调整对比策略/.test(button.text()))).toHaveLength(1)
    const html = wrapper.html()
    expect(html.indexOf('id="compare-curves"')).toBeLessThan(html.indexOf('id="compare-summary"'))
    expect(html.indexOf('id="compare-curves"')).toBeLessThan(html.indexOf('id="compare-score"'))
    await wrapper.get('.repository-pick-strategies').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.repository-picker-list input:checked')).toHaveLength(count)
    wrapper.unmount()
  })

  it('selects strategies from the live catalog when opened without names', async () => {
    const wrapper = mountPage([])
    await flushPromises()
    await wrapper.get('.repository-pick-strategies').trigger('click')
    await flushPromises()
    const choices = wrapper.findAll('.repository-picker-list input[type="checkbox"]')
    expect(choices).toHaveLength(2)
    await choices[0].setValue(true)
    expect(wrapper.get('.repository-compare-picker .primary-btn').attributes('disabled')).toBeDefined()
    await choices[1].setValue(true)
    await wrapper.get('.repository-compare-picker .primary-btn').trigger('click')
    expect(new URLSearchParams(window.location.search).get('names')).toBe('alpha,beta')
    expect(JSON.parse(window.sessionStorage.getItem('strategy-library:compare-selection') || '[]')).toEqual([
      'alpha',
      'beta',
    ])
    expect(wrapper.find('.repository-compare-picker').exists()).toBe(false)
    wrapper.unmount()
  })
  it('rejects invalid selection counts before issuing API requests', async () => {
    const wrapper = mountPage(['alpha'])
    await flushPromises()

    expect(wrapper.get('.error-state').text()).toBe('请至少选择 2 个策略后再进入对比页。')
    expect(libraryApi.fetchLibraryCatalog).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('loads two valid curves and exposes summary, chart, heatmap, and score inputs', async () => {
    const wrapper = mountPage([' alpha ', 'beta', 'alpha'])
    await flushPromises()

    expect(wrapper.find('.loading-state').exists()).toBe(false)
    expect(wrapper.get('h1').text()).toBe('净值与超额对比')
    expect(wrapper.get('.compare-conclusion').text()).toContain('先看结论')
    expect(wrapper.get('.compare-conclusion').text()).toContain('累计收益最高')
    expect(wrapper.get('.compare-conclusion').text()).toContain('Alpha 动量')
    expect(wrapper.findAll('.compare-summary-card')).toHaveLength(2)
    expect(wrapper.text()).toContain('Alpha 动量')
    expect(wrapper.text()).toContain('20.00%')
    const curves = wrapper.findComponent(CompareChartsPanelStub).props('curves') as { dates: string[] }
    expect(curves.dates).toEqual(['2025-01-02', '2025-01-03', '2025-01-06'])
    expect(wrapper.findComponent(CompareReturnHeatmapPanelStub).props('strategies')).toHaveLength(2)
    expect(wrapper.findComponent(CorrelationMatrixPanelStub).props('dates')).toEqual(['2025-01-03', '2025-01-06'])
    expect(libraryApi.fetchComparisonPage).toHaveBeenCalledTimes(1)
    expect(libraryApi.fetchComparisonPage.mock.calls[0][0]).toEqual(['alpha', 'beta'])
    expect(libraryApi.fetchComparisonPage.mock.calls[0][2]).toEqual(['run-alpha', 'run-beta'])
    expect(libraryApi.fetchLibraryNetValue).not.toHaveBeenCalled()
    expect(libraryApi.fetchEnhancedCompare).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('keeps base comparison usable when enhanced scoring fails and retries narrowly', async () => {
    libraryApi.fetchComparisonPage.mockResolvedValueOnce({
      ...comparisonPage(),
      comparison: null,
      score_error: '评分服务不可用',
    })
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.findAll('.compare-summary-card')).toHaveLength(2)
    expect(wrapper.get('[role="alert"]').text()).toBe('评分服务不可用')

    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('重试评分'))!
      .trigger('click')
    await flushPromises()

    expect(libraryApi.fetchComparisonPage).toHaveBeenCalledTimes(1)
    expect(libraryApi.fetchEnhancedCompare).toHaveBeenCalledOnce()
    expect(libraryApi.fetchEnhancedCompare.mock.calls[0][2]).toEqual(['run-alpha', 'run-beta'])
    expect(libraryApi.fetchLibraryNetValue).not.toHaveBeenCalled()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('reports unusable net-value responses without mounting chart panels', async () => {
    libraryApi.fetchComparisonPage.mockResolvedValue(
      comparisonPage({ alpha: netValues.alpha, beta: { dates: ['2025-01-02'], net_value: [1] } }),
    )
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('.error-state').text()).toContain('至少需要 2 条有效净值曲线才能对比')
    expect(wrapper.findComponent(CompareChartsPanelStub).exists()).toBe(false)
    expect(libraryApi.fetchEnhancedCompare).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('rejects non-positive net values before building comparison charts', async () => {
    const dates = ['2025-01-02', '2025-01-03']
    libraryApi.fetchComparisonPage.mockResolvedValue(
      comparisonPage({
        alpha: { dates, net_value: [1, 0] },
        beta: { dates, net_value: [1, -0.2] },
      }),
    )
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('.error-state').text()).toContain('至少需要 2 条有效净值曲线才能对比')
    expect(wrapper.findComponent(CompareChartsPanelStub).exists()).toBe(false)
    expect(libraryApi.fetchEnhancedCompare).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
