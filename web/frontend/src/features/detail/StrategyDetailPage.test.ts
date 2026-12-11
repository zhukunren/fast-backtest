import { flushPromises, shallowMount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type {
  DailyHoldingsPayload,
  DailyHoldingsSummaryPayload,
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  NetValuePayload,
  TradesPayload,
  TradeSummaryPayload,
} from '../../types/library'
import { HttpError } from '../../api/http'
import StrategyDetailPage from './StrategyDetailPage.vue'

const libraryApi = vi.hoisted(() => ({
  fetchLibraryAnalysis: vi.fn(),
  fetchLibraryDetail: vi.fn(),
  fetchLibraryHoldingsHistory: vi.fn(),
  fetchLibraryHoldingsSummary: vi.fn(),
  fetchLibraryMetrics: vi.fn(),
  fetchLibraryNetValue: vi.fn(),
  fetchLibraryReview: vi.fn(),
  fetchLibraryTradeSummary: vi.fn(),
  fetchLibraryTradeRecords: vi.fn(),
}))

const backtestApi = vi.hoisted(() => ({
  fetchBacktestStatus: vi.fn(),
  loadTrackedStrategyRunId: vi.fn(() => window.sessionStorage.getItem('jshs.strategyRunTaskId') || ''),
  startBacktestRun: vi.fn(),
  storeTrackedStrategyRunId: vi.fn((taskId: string) => {
    if (taskId) window.sessionStorage.setItem('jshs.strategyRunTaskId', taskId)
    else window.sessionStorage.removeItem('jshs.strategyRunTaskId')
  }),
}))

vi.mock('../../api/strategies', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../api/strategies')>()),
  ...libraryApi,
}))
vi.mock('../../api/backtest', () => backtestApi)
vi.mock('../../components/NetValueChartPanel.vue', () => ({
  default: {
    name: 'NetValueChartPanel',
    props: [
      'data',
      'dailyReturns',
      'holdings',
      'holdingsLoaded',
      'holdingsLoading',
      'holdingsError',
      'holdingsGeneration',
    ],
    emits: ['requestHoldings'],
    template: '<div data-test="net-value-chart-stub" />',
  },
}))
vi.mock('../../components/DrawdownChartPanel.vue', () => ({
  default: { template: '<div data-test="drawdown-chart-stub" />' },
}))
vi.mock('../../components/ReturnHeatmapPanel.vue', () => ({
  default: { template: '<div data-test="return-heatmap-stub" />' },
}))
vi.mock('../../components/TradeDistributionPanel.vue', () => ({
  default: { template: '<div data-test="trade-distribution-stub" />' },
}))

const detail: LibraryDetailResponse = {
  name: 'alpha',
  title: 'Alpha 动量',
  status: 'completed',
  status_label: '已完成',
  timestamp: '2025-07-01',
  cum_return: 0.2,
  max_drawdown: -0.08,
  win_rate: 0.61,
  trade_count: 22,
  final_net_value: 1.2,
  catalog_entry: {
    name: 'alpha',
    title: 'Alpha 动量',
    summary: '通过质量约束捕捉趋势延续。',
    buy_logic: '趋势确认后买入',
    sell_logic: '趋势破坏后卖出',
    portfolio_label: '双持仓',
    cache_status: 'valid',
    initial_capital: 1_000_000,
    description_status: 'verified',
    strategy_description: {
      schema_version: 2,
      authoring: { method: 'llm_source_review', language: 'zh-CN' },
      source: { file: 'strategy.py', sha256: 'a'.repeat(64) },
      profile: {
        title: 'Alpha 动量',
        summary: 'LLM 摘要',
        buy_logic: 'LLM 买入摘要',
        sell_logic: 'LLM 卖出摘要',
        position_text: '1*1',
        style_label: '动量型',
      },
      runtime: { top_n: 1, portfolio_num_j: 1, portfolio_num_i: 1 },
      buy: ['买入条件'],
      sell: ['卖出条件'],
      indicators: [
        {
          name: '测试动量指标',
          purpose: '识别价格动能',
          formula: 'R_N = 当前收盘价 ÷ N日前收盘价 - 1',
          parameters: ['N=5'],
          usage: ['用于确认趋势'],
        },
      ],
      investor_explanation: {
        buy: {
          summary: 'LLM 买入说明',
          groups: [{ title: '买入组', items: [{ title: '买入条件', description: '只在趋势确认后买入' }] }],
        },
        sell: {
          summary: 'LLM 卖出说明',
          groups: [{ title: '卖出组', items: [{ title: '卖出条件', description: '趋势破坏后卖出' }] }],
        },
      },
    },
  },
}

const netValue: NetValuePayload = {
  dates: ['2025-01-02', '2025-01-03', '2025-01-06'],
  net_value: [1, 1.05, 1.2],
  benchmark_net_value: [1, 1.01, 1.03],
  excess_net_value: [1, 1.04, 1.16],
  benchmark_label: '创业板指',
}

const metrics: LibraryMetricsResponse = {
  cum_return: 0.2,
  ann_return: 0.18,
  max_drawdown: -0.08,
  sharpe: 1.5,
  win_rate: 0.61,
  total_trades: 22,
}

const analysis: LibraryAnalysisResponse = {
  name: 'alpha',
  score: { value: 86, grade: 'A' },
  diagnostics: [],
}

const trades: TradesPayload = { columns: [], records: [] }
const tradeSummary: TradeSummaryPayload = {
  view: 'summary',
  columns: [],
  records_preview: [],
  execution_columns: [],
  execution_records_preview: [],
  order_columns: [],
  order_records_preview: [],
  latest_signals: {
    missing_code: false,
    buy: { date: '', items: [] },
    sell: { date: '', items: [] },
  },
  summary: {
    record_count: 0,
    execution_record_count: 0,
    order_record_count: 0,
  },
}
const holdings: DailyHoldingsPayload = {
  dates: [],
  holdings_by_date: {},
  summary_by_date: {},
}
const holdingsSummary: DailyHoldingsSummaryPayload = {
  view: 'summary',
  dates: [],
  summary_by_date: {},
  latest_date: '',
  latest_holdings_preview: [],
  summary: {
    date_count: 0,
    populated_date_count: 0,
    holding_row_count: 0,
    latest_holding_count: 0,
  },
}

class TestResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

let originalMatchMediaDescriptor: PropertyDescriptor | undefined

function mountPage() {
  return shallowMount(StrategyDetailPage, {
    attachTo: document.body,
    props: { name: 'alpha' },
    global: {
      stubs: {
        StrategyAssistantPanel: {
          name: 'StrategyAssistantPanel',
          props: ['name', 'title', 'generation'],
          template: '<aside />',
        },
        BacktestPeriodDialog: false,
        UserFacingMessage: false,
        teleport: true,
        NetValueChartPanel: {
          name: 'NetValueChartPanel',
          props: [
            'data',
            'dailyReturns',
            'holdings',
            'holdingsLoaded',
            'holdingsLoading',
            'holdingsError',
            'holdingsGeneration',
          ],
          emits: ['requestHoldings'],
          template: '<div data-test="net-value-chart-stub" />',
        },
        DrawdownChartPanel: true,
        ReturnHeatmapPanel: true,
        HoldingsHeatmapPanel: true,
        TradeDistributionPanel: true,
        CollapsiblePanel: false,
        DetailSectionHeader: false,
        DetailOverviewSection: false,
        DetailMetricsDashboard: false,
        DetailRulesSection: false,
        DetailPerformanceSection: false,
        DetailHoldingsSection: false,
        DetailReviewSection: false,
        DetailLedgerSection: false,
      },
    },
  })
}

async function expandStrategyRules(wrapper: ReturnType<typeof mountPage>) {
  await wrapper.get('.research-main-tab[href="#overview"]').trigger('click')
  await flushPromises()
  return wrapper.get('.strategy-rules-panel')
}

beforeEach(() => {
  vi.clearAllMocks()
  window.sessionStorage.clear()
  window.history.replaceState({}, '', '/strategies/alpha')
  window.localStorage.clear()
  document.body.innerHTML = ''
  originalMatchMediaDescriptor = Object.getOwnPropertyDescriptor(window, 'matchMedia')
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn(() => ({ matches: false })),
  })
  vi.stubGlobal('ResizeObserver', TestResizeObserver)
  vi.spyOn(window, 'requestAnimationFrame').mockImplementation(() => 1)
  libraryApi.fetchLibraryDetail.mockResolvedValue(detail)
  libraryApi.fetchLibraryNetValue.mockResolvedValue(netValue)
  libraryApi.fetchLibraryMetrics.mockResolvedValue(metrics)
  libraryApi.fetchLibraryAnalysis.mockResolvedValue(analysis)
  libraryApi.fetchLibraryTradeRecords.mockResolvedValue(trades)
  libraryApi.fetchLibraryHoldingsHistory.mockResolvedValue(holdings)
  libraryApi.fetchLibraryTradeSummary.mockResolvedValue(tradeSummary)
  libraryApi.fetchLibraryHoldingsSummary.mockResolvedValue(holdingsSummary)
  libraryApi.fetchLibraryReview.mockResolvedValue({ name: 'alpha' })
  backtestApi.fetchBacktestStatus.mockResolvedValue({ running: false })
  backtestApi.startBacktestRun.mockResolvedValue({ ok: true, status: 202, data: null })
})

afterEach(() => {
  document.body.innerHTML = ''
  if (originalMatchMediaDescriptor) {
    Object.defineProperty(window, 'matchMedia', originalMatchMediaDescriptor)
  } else {
    Reflect.deleteProperty(window, 'matchMedia')
  }
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('StrategyDetailPage', () => {
  it('keeps the opened generation for charts, lazy resources and reports until refresh', async () => {
    let current = 'run-a'
    libraryApi.fetchLibraryDetail.mockImplementation(async () => {
      const opened = current
      current = 'run-b'
      return { ...detail, cache_generation_id: opened }
    })
    libraryApi.fetchLibraryNetValue.mockImplementation(async (_name, _signal, generation) => ({
      ...netValue,
      net_value: (generation || current) === 'run-a' ? [1, 1.1, 1.2] : [1, 0.9, 0.8],
    }))
    const wrapper = mountPage()
    await flushPromises()
    const chart = wrapper.getComponent({ name: 'NetValueChartPanel' })
    expect(chart.props('data').net_value).toEqual([1, 1.1, 1.2])
    expect(wrapper.get('.command-download').attributes('href')).toBe('/api/strategies/alpha/report?generation=run-a')
    await wrapper.get('.research-main-tab[href="#holdings"]').trigger('click')
    await flushPromises()
    for (const read of [
      libraryApi.fetchLibraryMetrics,
      libraryApi.fetchLibraryAnalysis,
      libraryApi.fetchLibraryTradeSummary,
      libraryApi.fetchLibraryHoldingsSummary,
      libraryApi.fetchLibraryTradeRecords,
      libraryApi.fetchLibraryHoldingsHistory,
      libraryApi.fetchLibraryReview,
    ]) {
      expect(read).toHaveBeenCalledWith('alpha', undefined, 'run-a')
    }
    await wrapper.get('.command-refresh').trigger('click')
    await flushPromises()
    await wrapper.get('.research-main-tab[href="#overview"]').trigger('click')
    await flushPromises()
    expect(wrapper.getComponent({ name: 'NetValueChartPanel' }).props('data').net_value).toEqual([1, 0.9, 0.8])
    expect(wrapper.get('.command-download').attributes('href')).toBe('/api/strategies/alpha/report?generation=run-b')
    wrapper.unmount()
  })

  it('offers a refresh when the opened generation expires during a lazy read', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({ ...detail, cache_generation_id: 'pruned' })
    libraryApi.fetchLibraryHoldingsHistory.mockRejectedValueOnce(
      new HttpError(409, '此回测版本不可用，请刷新策略详情。'),
    )
    const wrapper = mountPage()
    await flushPromises()
    wrapper.getComponent({ name: 'NetValueChartPanel' }).vm.$emit('requestHoldings', false)
    await flushPromises()
    expect(wrapper.get('.strategy-detail-state').text()).toContain('此回测版本不可用，请刷新策略详情')
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(1)
    await wrapper.get('.strategy-detail-state .primary-btn').trigger('click')
    await flushPromises()
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('ignores a late expiry from a previous generation after refreshing the same strategy', async () => {
    libraryApi.fetchLibraryDetail
      .mockResolvedValueOnce({ ...detail, cache_generation_id: 'older' })
      .mockResolvedValueOnce({ ...detail, cache_generation_id: 'latest' })
    let expire!: (reason: HttpError) => void
    libraryApi.fetchLibraryNetValue.mockReturnValueOnce(
      new Promise((_resolve, reject) => {
        expire = reject
      }),
    )
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('.command-refresh').trigger('click')
    await flushPromises()
    expire(new HttpError(409, '此回测版本不可用，请刷新策略详情。'))
    await flushPromises()
    expect(wrapper.find('.strategy-detail-error').exists()).toBe(false)
    expect(wrapper.get('.command-download').attributes('href')).toBe('/api/strategies/alpha/report?generation=latest')
    expect(wrapper.getComponent({ name: 'NetValueChartPanel' }).props('data')).toEqual(netValue)
    wrapper.unmount()
  })

  it('loads chart holdings once on inspection and retains them if a slower summary arrives later', async () => {
    let resolveSummary!: (value: DailyHoldingsSummaryPayload) => void
    let resolveHistory!: (value: DailyHoldingsPayload) => void
    libraryApi.fetchLibraryHoldingsSummary.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveSummary = resolve
      }),
    )
    libraryApi.fetchLibraryHoldingsHistory.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveHistory = resolve
      }),
    )
    const wrapper = mountPage()
    await flushPromises()
    const chart = wrapper.getComponent({ name: 'NetValueChartPanel' })
    expect(libraryApi.fetchLibraryHoldingsHistory).not.toHaveBeenCalled()
    chart.vm.$emit('requestHoldings', false)
    chart.vm.$emit('requestHoldings', false)
    await flushPromises()
    expect(libraryApi.fetchLibraryHoldingsHistory).toHaveBeenCalledTimes(1)
    expect(libraryApi.fetchLibraryTradeRecords).not.toHaveBeenCalled()
    expect(chart.props('holdingsLoading')).toBe(true)
    const full = {
      dates: ['2025-01-02'],
      summary_by_date: {},
      holdings_by_date: { '2025-01-02': [{ code: '000001.SZ', name: '平安银行', shares: 100 }] },
    }
    resolveHistory(full)
    await flushPromises()
    expect(chart.props('holdings')).toEqual(full)
    expect(chart.props('holdingsLoaded')).toBe(true)
    resolveSummary(holdingsSummary)
    await flushPromises()
    expect(chart.props('holdings')).toEqual(full)
    chart.vm.$emit('requestHoldings', false)
    expect(libraryApi.fetchLibraryHoldingsHistory).toHaveBeenCalledTimes(1)
    expect(chart.props('dailyReturns').get('20250106')).toBeCloseTo(1.2 / 1.05 - 1)
    wrapper.unmount()
  })

  it('keeps failed holdings loads quiet until the user retries', async () => {
    libraryApi.fetchLibraryHoldingsHistory.mockRejectedValueOnce(new Error('offline'))
    const wrapper = mountPage()
    await flushPromises()
    const chart = wrapper.getComponent({ name: 'NetValueChartPanel' })
    chart.vm.$emit('requestHoldings', false)
    await flushPromises()
    expect(chart.props('holdingsError')).toContain('加载失败')
    chart.vm.$emit('requestHoldings', false)
    await flushPromises()
    expect(libraryApi.fetchLibraryHoldingsHistory).toHaveBeenCalledTimes(1)
    chart.vm.$emit('requestHoldings', true)
    await flushPromises()
    expect(libraryApi.fetchLibraryHoldingsHistory).toHaveBeenCalledTimes(2)
    expect(chart.props('holdingsError')).toBe('')
    expect(chart.props('holdingsLoaded')).toBe(true)
    wrapper.unmount()
  })
  it('opens the assistant with the displayed strategy and pinned generation', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({ ...detail, cache_generation_id: 'pinned-run' })
    const wrapper = mountPage()
    await flushPromises()
    const button = wrapper.get('.strategy-ai-launcher')
    expect(button.text()).toBe('AI 助手')
    expect(button.attributes('aria-haspopup')).toBe('dialog')
    expect(button.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.research-topbar-actions .strategy-ai-launcher').exists()).toBe(false)
    await button.trigger('click')
    await flushPromises()
    const assistant = wrapper.findComponent({ name: 'StrategyAssistantPanel' })
    expect(assistant.exists()).toBe(true)
    expect(assistant.props()).toMatchObject({ name: 'alpha', title: 'Alpha 动量', generation: 'pinned-run' })
    expect(wrapper.get('.strategy-ai-launcher').attributes('aria-expanded')).toBe('true')
    assistant.vm.$emit('close')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'StrategyAssistantPanel' }).exists()).toBe(false)
    expect(wrapper.get('.strategy-ai-launcher').attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })
  it('prioritizes rerunning and returns keyboard focus when closing more actions', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('.rerun-command').classes()).toContain('primary-btn')
    expect(wrapper.get('.command-download').classes()).toContain('secondary-btn')
    expect(wrapper.find('.repository-more-actions .repository-result-information').exists()).toBe(true)
    const disclosure = wrapper.get('.repository-more-actions')
    ;(disclosure.element as HTMLDetailsElement).open = true
    await disclosure.get('.command-refresh').trigger('keydown', { key: 'Escape' })
    expect((disclosure.element as HTMLDetailsElement).open).toBe(false)
    expect(document.activeElement).toBe(disclosure.get(':scope > summary').element)
    wrapper.unmount()
  })

  it('publishes only a loaded title that belongs to the current strategy', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.emitted('page-title')).toEqual([[{ name: 'alpha', title: 'Alpha 动量' }]])
    let resolveDetail!: (value: LibraryDetailResponse) => void
    libraryApi.fetchLibraryDetail.mockImplementationOnce(
      () => new Promise<LibraryDetailResponse>((resolve) => (resolveDetail = resolve)),
    )
    await wrapper.setProps({ name: 'beta' })
    await flushPromises()
    expect(wrapper.emitted('page-title')).toHaveLength(1)
    resolveDetail({ ...detail, name: 'beta', title: 'Beta 反转', catalog_entry: { name: 'beta', title: 'Beta 反转' } })
    await flushPromises()
    expect(wrapper.emitted('page-title')?.at(-1)).toEqual([{ name: 'beta', title: 'Beta 反转' }])
    wrapper.unmount()
  })

  it('validates a chosen run window and submits only supported date overrides', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      catalog_entry: { ...detail.catalog_entry, start_time: '20240101', end_time: '20241231' },
    })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('.rerun-command').trigger('click')
    await flushPromises()
    const inputs = wrapper.findAll('.backtest-dialog input[type="date"]')
    expect((inputs[0].element as HTMLInputElement).value).toBe('2024-01-01')
    await inputs[0].setValue('2025-01-01')
    await wrapper.get('.backtest-dialog').trigger('submit')
    expect(backtestApi.startBacktestRun).not.toHaveBeenCalled()
    expect(wrapper.get('.backtest-dialog-error').text()).toContain('起始日期不能晚于截止日期')
    await inputs[0].setValue('2024-03-01')
    await inputs[1].setValue('2024-06-30')
    await wrapper.get('.backtest-dialog').trigger('submit')
    await flushPromises()
    expect(backtestApi.startBacktestRun).toHaveBeenCalledWith({
      names: ['alpha'],
      date_overrides: { alpha: { start_time: '20240301', end_time: '20240630' } },
    })
    expect(wrapper.get('.backtest-dialog-error').text()).toContain('未返回可跟踪的任务标识')
    wrapper.unmount()
  })
  it('opens live rules directly on default tab for a definition-only strategy without requesting missing result artifacts', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      view: 'definition',
      status: 'idle',
      status_label: '待回测',
      catalog_entry: { ...detail.catalog_entry, cache_status: 'missing', cum_return: null, trade_count: null },
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('#repository-tab-overview').isVisible()).toBe(true)
    expect(wrapper.get('#rules').text()).toContain('LLM 买入说明')
    expect(libraryApi.fetchLibraryNetValue).not.toHaveBeenCalled()
    expect(libraryApi.fetchLibraryTradeSummary).not.toHaveBeenCalled()
    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await wrapper.get('.research-main-tab[href="#holdings"]').trigger('click')
    await flushPromises()
    expect(libraryApi.fetchLibraryTradeRecords).not.toHaveBeenCalled()
    expect(libraryApi.fetchLibraryReview).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('shows strategy identity before slower research requests finish', async () => {
    let resolveNetValue!: (value: NetValuePayload) => void
    let resolveMetrics!: (value: LibraryMetricsResponse) => void
    let resolveAnalysis!: (value: LibraryAnalysisResponse) => void
    libraryApi.fetchLibraryNetValue.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveNetValue = resolve
      }),
    )
    libraryApi.fetchLibraryMetrics.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveMetrics = resolve
      }),
    )
    libraryApi.fetchLibraryAnalysis.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveAnalysis = resolve
      }),
    )

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.strategy-detail-state').exists()).toBe(false)
    expect(wrapper.get('#strategy-detail-title').text()).toBe('Alpha 动量')
    expect(libraryApi.fetchLibraryNetValue).toHaveBeenCalledWith('alpha')
    expect(wrapper.find('[data-test="net-value-chart-stub"]').exists()).toBe(false)

    resolveNetValue(netValue)
    resolveMetrics(metrics)
    resolveAnalysis(analysis)
    await flushPromises()
    expect(wrapper.find('[data-test="net-value-chart-stub"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('loads bounded supporting summaries before deferring full records', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('#strategy-detail-title').text()).toBe('Alpha 动量')
    expect(libraryApi.fetchLibraryTradeSummary).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryHoldingsSummary).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryTradeRecords).not.toHaveBeenCalled()
    expect(libraryApi.fetchLibraryHoldingsHistory).not.toHaveBeenCalled()

    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await flushPromises()

    expect(libraryApi.fetchLibraryTradeRecords).toHaveBeenCalledWith('alpha')
    wrapper.unmount()
  })

  it('keeps the current full-record request when a stale strategy request settles', async () => {
    let resolveAlpha!: (value: TradesPayload) => void
    let resolveBeta!: (value: TradesPayload) => void
    libraryApi.fetchLibraryTradeRecords.mockImplementation(
      (name: string) =>
        new Promise((resolve) => {
          if (name === 'alpha') resolveAlpha = resolve
          else resolveBeta = resolve
        }),
    )

    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await flushPromises()
    expect(libraryApi.fetchLibraryTradeRecords).toHaveBeenCalledTimes(1)
    expect(libraryApi.fetchLibraryTradeRecords).toHaveBeenLastCalledWith('alpha')

    await wrapper.setProps({ name: 'beta' })
    await flushPromises()
    expect(libraryApi.fetchLibraryTradeRecords).toHaveBeenCalledTimes(2)
    expect(libraryApi.fetchLibraryTradeRecords).toHaveBeenLastCalledWith('beta')

    resolveAlpha({ columns: [], records: [{ stock_code: 'STALE' }] })
    await flushPromises()
    await wrapper.get('.research-main-tab[href="#overview"]').trigger('click')
    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await flushPromises()

    expect(libraryApi.fetchLibraryTradeRecords).toHaveBeenCalledTimes(2)

    resolveBeta({ columns: [], records: [{ stock_code: 'CURRENT' }] })
    await flushPromises()
    wrapper.unmount()
  })

  it('returns to filtered catalogs and comparisons while rejecting external return links', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.setProps({ returnTo: '/strategies?q=Alpha&sort=return_desc' })
    expect(wrapper.get('.workbench-library-link').attributes('href')).toBe('/strategies?q=Alpha&sort=return_desc')
    await wrapper.setProps({ returnTo: '/strategies/compare?names=alpha,beta' })
    expect(wrapper.get('.workbench-library-link').text()).toBe('返回策略对比')
    await wrapper.setProps({ returnTo: 'https://example.com/strategies' })
    expect(wrapper.get('.workbench-library-link').attributes('href')).toBe('/strategies')
    wrapper.unmount()
  })

  it('renders core detail data and loads supporting data independently', async () => {
    const wrapper = mountPage()
    expect(wrapper.text()).toContain('正在载入回测结果')

    await flushPromises()

    expect(wrapper.find('.strategy-detail-error').exists()).toBe(false)
    expect(wrapper.get('#strategy-detail-title').text()).toBe('Alpha 动量')
    expect(wrapper.get('.status-pill').text()).toContain('已完成')
    expect(wrapper.get('.rerun-command').attributes('disabled')).toBeUndefined()
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryTradeSummary).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryHoldingsSummary).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryTradeRecords).not.toHaveBeenCalled()
    expect(libraryApi.fetchLibraryHoldingsHistory).not.toHaveBeenCalled()
    expect(document.title).toBe('Alpha 动量 - 策略详情')
    wrapper.unmount()
  })

  it('renders an explicit error detail as a failed backtest', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      status: 'error',
      status_label: '回测失败',
      error: 'trade_cal 为空: exchange= start_date=20260822 end_date=20260822',
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('.status-pill').classes()).toContain('status-failed')
    expect(wrapper.get('.status-pill').text()).toContain('回测失败')
    expect(wrapper.get('.strategy-failure-alert').text()).toContain('trade_cal 为空')
    wrapper.unmount()
  })

  it('clears a persisted task after observing its settled result', async () => {
    window.sessionStorage.setItem('jshs.strategyRunTaskId', 'task-finished')
    backtestApi.fetchBacktestStatus.mockResolvedValueOnce({
      running: false,
      task_id: 'task-finished',
      total: 1,
      completed: 1,
      results: [{ name: 'alpha', status: 'completed' }],
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(backtestApi.fetchBacktestStatus).toHaveBeenCalledWith('task-finished')
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(2)
    expect(window.sessionStorage.getItem('jshs.strategyRunTaskId')).toBeNull()
    wrapper.unmount()
  })

  it('surfaces rules and latest account status in three consolidated tabs without compare clutter', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.detail-compare-button').exists()).toBe(false)
    expect(wrapper.findAll('#overview')).toHaveLength(1)
    expect(wrapper.find('.overview-current-panel').exists()).toBe(true)
    expect(wrapper.find('.overview-holdings-panel').exists()).toBe(false)
    expect(wrapper.find('.performance-interval-panel').exists()).toBe(false)
    expect(wrapper.get('.strategy-rules-panel').isVisible()).toBe(true)
    expect(wrapper.findAll('.investor-condition-section')).toHaveLength(2)
    expect(wrapper.findAll('.detail-view-mode-control')).toHaveLength(0)
    expect(wrapper.findAll('.rule-overview-card')).toHaveLength(0)
    expect(wrapper.find('.workbench-sidebar').exists()).toBe(false)
    const navigationLabels = wrapper.findAll('.repository-detail-tabs .research-main-tab').map((item) => item.text())
    expect(navigationLabels).toEqual(['绩效与规则', '持仓与复盘', '交易与诊断'])

    const accountToggle = wrapper
      .findAll('.collapsible-panel-trigger')
      .find((button) => button.text().includes('最新账户与仓位'))!
    await accountToggle.trigger('click')
    await flushPromises()
    expect(accountToggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.get('#overview').isVisible()).toBe(false)

    expect(wrapper.get('#strategy-detail-title').text()).toBe('Alpha 动量')
    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await wrapper.get('select[aria-label="收益观察区间"]').setValue('3m')
    await flushPromises()
    expect(wrapper.find('.performance-interval-panel').exists()).toBe(true)

    await wrapper.setProps({ workbenchMode: true })
    expect(wrapper.find('.repository-back-link').exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps the detail heading free of strategy descriptions and source text', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      catalog_entry: {
        ...detail.catalog_entry,
        buy_logic: '源码条件：不应被前端解析',
        sell_logic: '源码条件：不应被前端解析',
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.strategy-identity-description').exists()).toBe(false)
    expect(wrapper.get('.strategy-identity-band').text()).not.toContain('LLM 摘要')
    expect(wrapper.get('.strategy-identity-band').text()).not.toContain('源码条件')
    wrapper.unmount()
  })

  it('labels historical holding dates explicitly and compresses empty ledgers', async () => {
    libraryApi.fetchLibraryHoldingsSummary.mockResolvedValueOnce({
      view: 'summary',
      dates: ['2025-01-02', '2025-01-03'],
      summary_by_date: {
        '2025-01-02': { asset: 1_010_000, cash: 1_010_000, position_value: 0, holding_count: 0 },
        '2025-01-03': { asset: 1_020_000, cash: 1_020_000, position_value: 0, holding_count: 0 },
      },
      latest_date: '2025-01-03',
      latest_holdings_preview: [],
      summary: {
        date_count: 2,
        populated_date_count: 0,
        holding_row_count: 0,
        latest_holding_count: 0,
      },
    })
    libraryApi.fetchLibraryHoldingsHistory.mockResolvedValueOnce({
      dates: ['2025-01-02', '2025-01-03'],
      holdings_by_date: {
        '2025-01-02': [],
        '2025-01-03': [],
      },
      summary_by_date: {
        '2025-01-02': { asset: 1_010_000, cash: 1_010_000, position_value: 0, holding_count: 0 },
        '2025-01-03': { asset: 1_020_000, cash: 1_020_000, position_value: 0, holding_count: 0 },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('.research-main-tab[href="#holdings"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('.detail-focus-date').text()).toBe('最新持仓日 · 2025-01-03')
    await wrapper.get('select[aria-label="历史查看日期"]').setValue('2025-01-02')
    await flushPromises()
    expect(wrapper.get('.detail-focus-date').text()).toBe('历史快照 · 2025-01-02')
    expect(wrapper.get('.holdings-latest-button').text()).toContain('回到最新')

    expect(wrapper.find('.ledger-summary-panel').exists()).toBe(false)
    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('#details-summary').text()).toContain('没有可用的逐笔成交或订单记录')
    wrapper.unmount()
  })

  it('shows dynamic targets separately from actual holdings without slot controls', async () => {
    libraryApi.fetchLibraryHoldingsSummary.mockResolvedValueOnce({
      view: 'summary',
      dates: ['2025-01-06'],
      summary_by_date: {
        '2025-01-06': { asset: 10_000, cash: 7_100, position_value: 2_900, holding_count: 1 },
      },
      latest_date: '2025-01-06',
      latest_holdings_preview: [{ slot: '组合', code: '000001.SZ', shares: 290, holding_value: 2_900 }],
      summary: {
        date_count: 1,
        populated_date_count: 1,
        holding_row_count: 1,
        latest_holding_count: 1,
      },
    })
    libraryApi.fetchLibraryHoldingsHistory.mockResolvedValueOnce({
      portfolio_mode: 'target_weight',
      dates: ['2025-01-06'],
      holdings_by_date: {
        '2025-01-06': [{ slot: '组合', code: '000001.SZ', shares: 290, holding_value: 2_900 }],
      },
      summary_by_date: {
        '2025-01-06': { asset: 10_000, cash: 7_100, position_value: 2_900, holding_count: 1 },
      },
      dynamic_portfolio: {
        schema_version: 1,
        snapshots_by_date: {
          '2025-01-06': {
            target_id: 'target_1',
            decision_date: '2025-01-03',
            execution_date: '2025-01-06',
            rows: [
              {
                stock_code: '000001.SZ',
                target_weight: 0.3,
                actual_weight: 0.29,
                weight_deviation: -0.01,
                actual_qty: 290,
                actual_value: 2_900,
                close: 10,
              },
            ],
            cash: {
              target_weight: 0.7,
              actual_weight: 0.71,
              weight_deviation: 0.01,
              actual_value: 7_100,
            },
            deviation: {
              absolute_weight: 0.02,
              reasons: [
                {
                  stock_code: '000001.SZ',
                  side: 'buy',
                  status: 'skipped',
                  reason: 'cash_buffer',
                  remaining_qty: 100,
                },
              ],
            },
          },
        },
      },
    })

    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('.research-main-tab[href="#holdings"]').trigger('click')
    await flushPromises()

    const panel = wrapper.get('.dynamic-target-portfolio')
    expect(panel.text()).toContain('目标与实际仓位')
    expect(panel.text()).toContain('目标 target_1')
    expect(panel.text()).toContain('000001.SZ · buy · skipped · cash_buffer · 剩余 100 股')
    expect(wrapper.text()).not.toContain('按槽位汇总')
    expect(wrapper.find('[aria-label="筛选持仓槽位"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows only investor-facing buy and sell conditions', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      catalog_entry: {
        ...detail.catalog_entry,
        use_index_timing: true,
        risk_control: {
          enable_nv: true,
          enable_dd: true,
          nv_warn: 0.9,
          nv_danger: 0.8,
          nv_clear: 0.5,
          warn_dd: -0.05,
          danger_dd: -0.08,
          lock_dd: -0.12,
        },
      },
    })
    const wrapper = mountPage()
    await flushPromises()

    const panel = await expandStrategyRules(wrapper)
    const sections = panel.findAll('.investor-condition-section')
    expect(sections).toHaveLength(2)
    expect(sections.map((section) => section.get('h3').text())).toEqual(['什么情况下买入', '什么情况下卖出'])
    expect(panel.get('.investor-condition-section.is-buy').text()).toContain('只在趋势确认后买入')
    expect(panel.get('.investor-condition-section.is-sell').text()).toContain('趋势破坏后卖出')
    expect(panel.get('.strategy-indicator-section').text()).toContain('测试动量指标')
    expect(panel.get('.strategy-indicator-section').text()).toContain('R_N = 当前收盘价')
    expect(panel.get('.strategy-indicator-count').text()).toContain('1 项')
    expect(wrapper.get('#rules').text()).toContain('策略逻辑')
    expect(panel.text()).not.toContain('组合净值降至')
    wrapper.unmount()
  })

  it('exports buy and sell conditions as separate UTF-8 CSV files', async () => {
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:rules')
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const downloadedNames: string[] = []
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      downloadedNames.push(this.download)
    })
    const wrapper = mountPage()
    await flushPromises()

    await expandStrategyRules(wrapper)
    await wrapper.get('[aria-label="导出买入条件"]').trigger('click')
    await wrapper.get('[aria-label="导出卖出条件"]').trigger('click')

    expect(createObjectURL).toHaveBeenCalledTimes(2)
    expect(anchorClick).toHaveBeenCalledTimes(2)
    const firstBlob = createObjectURL.mock.calls[0]?.[0]
    const secondBlob = createObjectURL.mock.calls[1]?.[0]
    expect(firstBlob).toBeInstanceOf(Blob)
    expect(secondBlob).toBeInstanceOf(Blob)
    expect(await (firstBlob as Blob).text()).toContain('买入组')
    expect(await (firstBlob as Blob).text()).toContain('只在趋势确认后买入')
    expect(await (secondBlob as Blob).text()).toContain('卖出组')
    expect(await (secondBlob as Blob).text()).toContain('趋势破坏后卖出')
    expect(downloadedNames).toEqual(['alpha_buy_conditions.csv', 'alpha_sell_conditions.csv'])
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:rules')
    wrapper.unmount()
  })

  it('uses initial capital as the full-period baseline for return and drawdown cards', async () => {
    libraryApi.fetchLibraryNetValue.mockResolvedValueOnce({
      dates: ['2025-01-02', '2025-01-03', '2025-01-06'],
      net_value: [0.99, 1.01, 0.98],
    })
    libraryApi.fetchLibraryMetrics.mockResolvedValueOnce({})

    const wrapper = mountPage()
    await flushPromises()

    const summaryText = wrapper.get('.metrics-dashboard').text()
    expect(summaryText).toContain('-2.00%')
    expect(summaryText).toContain('-2.97%')
    expect(wrapper.find('[data-test="net-value-chart-stub"]').attributes('baseline-value')).toBe('1')
    expect(wrapper.find('drawdown-chart-panel-stub').exists()).toBe(false)

    await wrapper.get('.research-main-tab[href="#details"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('drawdown-chart-panel-stub').exists()).toBe(false)
    await wrapper.get('#performance-distribution .collapsible-panel-trigger').trigger('click')
    await flushPromises()
    expect(wrapper.find('drawdown-chart-panel-stub').attributes('baseline-value')).toBe('1')
    wrapper.unmount()
  })

  it('restores a legacy deep link to its folded panel and provides a keyboard return point', async () => {
    window.history.replaceState({}, '', '/strategies/alpha#performance/distribution')
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('#repository-tab-control-details').text()).toBe('交易与诊断')
    expect(wrapper.get('#performance-distribution .collapsible-panel-trigger').attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('#repository-tab-control-details').attributes('tabindex')).toBe('0')
    expect(wrapper.findAll('.repository-tab-panel').filter((panel) => panel.isVisible())).toHaveLength(1)
    await wrapper.get('#repository-tab-control-details').trigger('keydown', { key: 'Home' })
    await flushPromises()
    expect(wrapper.get('#repository-tab-control-overview').attributes('aria-selected')).toBe('true')
    expect(document.activeElement?.id).toBe('repository-tab-control-overview')
    await wrapper.get('.detail-return-top').trigger('click')
    expect(document.activeElement?.id).toBe('repository-tab-control-overview')
    wrapper.unmount()
  })

  it('shows a useful failure message while keeping raw integrity errors behind a disclosure', async () => {
    const message = 'manifest sha256 mismatch: v1-schema-v2/artifact_generations/'
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({ ...detail, status: 'failed', error: message })
    const wrapper = mountPage()
    await flushPromises()
    const alert = wrapper.get('.strategy-failure-alert')
    expect(alert.text()).toContain('这次回测未生成可用结果')
    expect(alert.text()).not.toContain('manifest')
    await alert.get('button').trigger('click')
    expect(alert.text()).toContain(message)
    wrapper.unmount()
  })

  it('shows a stable not-found state and recovers through reload', async () => {
    libraryApi.fetchLibraryDetail.mockRejectedValueOnce(new Error('detail unavailable'))
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('暂时无法读取策略详情')
    expect(libraryApi.fetchLibraryTradeRecords).not.toHaveBeenCalled()

    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('重新加载'))!
      .trigger('click')
    await flushPromises()

    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('#strategy-detail-title').text()).toBe('Alpha 动量')
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('restores the rerun command after failure and refreshes after a successful retry', async () => {
    backtestApi.startBacktestRun
      .mockResolvedValueOnce({ ok: false, status: 422, data: { error: '策略配置无效' } })
      .mockResolvedValueOnce({
        ok: true,
        status: 202,
        data: { progress: { running: true, task_id: 'task-alpha', total: 1, completed: 0, current: 'alpha' } },
      })
    backtestApi.fetchBacktestStatus.mockResolvedValueOnce({
      running: false,
      task_id: 'task-alpha',
      total: 1,
      completed: 1,
      results: [{ name: 'alpha', status: 'completed' }],
    })
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('.rerun-command').trigger('click')
    await flushPromises()
    await wrapper.get('.backtest-dialog').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.backtest-action-note').text()).toBe('启动失败：策略配置无效')
    expect(wrapper.get('.rerun-command').attributes('disabled')).toBeUndefined()

    await wrapper.get('.rerun-command').trigger('click')
    await flushPromises()
    await wrapper.get('.backtest-dialog').trigger('submit')
    await flushPromises()

    expect(backtestApi.startBacktestRun).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.backtest-action-note').text()).toBe('已加载最新回测结果。')
    expect(wrapper.get('.rerun-command').attributes('disabled')).toBeUndefined()
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('refreshes the current detail as soon as its result arrives in a running batch', async () => {
    vi.useFakeTimers()
    backtestApi.startBacktestRun.mockResolvedValueOnce({
      ok: true,
      status: 202,
      data: {
        progress: { running: true, task_id: 'task-1', total: 2, completed: 0, current: 'alpha' },
      },
    })
    backtestApi.fetchBacktestStatus
      .mockResolvedValueOnce({
        running: true,
        task_id: 'task-1',
        total: 2,
        completed: 1,
        current: 'beta',
        results: [{ name: 'alpha', status: 'completed' }],
      })
      .mockResolvedValueOnce({
        running: false,
        task_id: 'task-1',
        total: 2,
        completed: 2,
        results: [
          { name: 'alpha', status: 'completed' },
          { name: 'beta', status: 'completed' },
        ],
      })

    const wrapper = mountPage()
    await flushPromises()
    const initialDetailCalls = libraryApi.fetchLibraryDetail.mock.calls.length

    await wrapper.get('.rerun-command').trigger('click')
    await flushPromises()
    await wrapper.get('.backtest-dialog').trigger('submit')
    await flushPromises()
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(initialDetailCalls + 1)
    expect(wrapper.get('.rerun-command').attributes('disabled')).toBeDefined()

    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledTimes(initialDetailCalls + 1)
    expect(wrapper.get('.backtest-action-note').text()).toBe('已加载最新回测结果。')
    wrapper.unmount()
    vi.useRealTimers()
  })
})
