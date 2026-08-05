import { flushPromises, shallowMount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type {
  DailyHoldingsPayload,
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  NetValuePayload,
  TradesPayload,
} from '../../types/library'
import StrategyDetailPage from './StrategyDetailPage.vue'

const libraryApi = vi.hoisted(() => ({
  fetchLibraryAnalysis: vi.fn(),
  fetchLibraryDetail: vi.fn(),
  fetchLibraryHoldings: vi.fn(),
  fetchLibraryMetrics: vi.fn(),
  fetchLibraryNetValue: vi.fn(),
  fetchLibraryReview: vi.fn(),
  fetchLibraryTrades: vi.fn(),
  libraryReportUrl: vi.fn((name: string) => `/api/library/${name}/report`),
}))

const backtestApi = vi.hoisted(() => ({
  fetchBacktestStatus: vi.fn(),
  startBacktestRun: vi.fn(),
}))

vi.mock('../../api/library', () => libraryApi)
vi.mock('../../api/backtest', () => backtestApi)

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
    timeframe: '日线',
    cache_status: 'valid',
    initial_capital: 1_000_000,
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
const holdings: DailyHoldingsPayload = {
  dates: [],
  holdings_by_date: {},
  summary_by_date: {},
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
        NetValueChartPanel: true,
        DrawdownChartPanel: true,
        ReturnHeatmapPanel: true,
        HoldingsHeatmapPanel: true,
        TradeDistributionPanel: true,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/strategy/alpha')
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
  libraryApi.fetchLibraryTrades.mockResolvedValue(trades)
  libraryApi.fetchLibraryHoldings.mockResolvedValue(holdings)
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
  it('renders core detail data and loads supporting data independently', async () => {
    const wrapper = mountPage()
    expect(wrapper.text()).toContain('正在载入回测结果')

    await flushPromises()

    expect(wrapper.find('.strategy-detail-error').exists()).toBe(false)
    expect(wrapper.get('#strategy-detail-title').text()).toBe('Alpha 动量')
    expect(wrapper.get('.status-pill').text()).toContain('已完成')
    expect(wrapper.get('.rerun-command').attributes('disabled')).toBeUndefined()
    expect(libraryApi.fetchLibraryDetail).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryTrades).toHaveBeenCalledWith('alpha')
    expect(libraryApi.fetchLibraryHoldings).toHaveBeenCalledWith('alpha')
    expect(document.title).toBe('Alpha 动量 - 策略详情')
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

    const summaryText = wrapper.get('.showcase-metric-grid').text()
    expect(summaryText).toContain('-2.00%')
    expect(summaryText).toContain('-2.97%')
    expect(wrapper.find('net-value-chart-panel-stub').attributes('baseline-value')).toBe('1')
    expect(wrapper.find('drawdown-chart-panel-stub').attributes('baseline-value')).toBe('1')
    wrapper.unmount()
  })

  it('shows a stable not-found state and recovers through reload', async () => {
    libraryApi.fetchLibraryDetail.mockRejectedValueOnce(new Error('detail unavailable'))
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('未找到该策略的缓存详情')
    expect(libraryApi.fetchLibraryTrades).not.toHaveBeenCalled()

    await wrapper.findAll('button').find(button => button.text().includes('重新加载'))!.trigger('click')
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
        data: { progress: { running: true, total: 1, completed: 0, current: 'alpha' } },
      })
    backtestApi.fetchBacktestStatus.mockResolvedValueOnce({
      running: false,
      total: 1,
      completed: 1,
      results: [{ name: 'alpha', status: 'completed' }],
    })
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('.rerun-command').trigger('click')
    await flushPromises()
    expect(wrapper.get('.backtest-action-note').text()).toBe('启动失败：策略配置无效')
    expect(wrapper.get('.rerun-command').attributes('disabled')).toBeUndefined()

    await wrapper.get('.rerun-command').trigger('click')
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
