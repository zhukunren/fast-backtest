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
        DetailOverviewSection: false,
        StrategyConditionTree: false,
        DetailPerformanceSection: false,
        DetailHoldingsSection: false,
        DetailReviewSection: false,
        DetailLedgerSection: false,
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

  it('shows buy, sell, timing, and risk conditions in the overview rules panel', async () => {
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
    libraryApi.fetchLibraryNetValue.mockResolvedValueOnce({
      ...netValue,
      timing: {
        enabled: true,
        summary: { ok_days: 12, blocked_days: 3 },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = wrapper.get('.strategy-rules-panel')
    expect(panel.text()).toContain('买入条件')
    expect(panel.text()).toContain('卖出条件')
    expect(panel.text()).toContain('择时条件')
    expect(panel.text()).toContain('风控条件')
    expect(panel.text()).toContain('净值≤90.00%预警')
    expect(panel.text()).toContain('回撤≤-5.00%预警')
    expect(panel.text()).toContain('允许开仓 12 天')
    expect(panel.findAll('.trade-workflow-steps > li')).toHaveLength(5)
    expect(panel.text()).toContain('一笔交易如何发生')
    expect(panel.text()).toContain('买入：未提供（核对订单流水）')
    wrapper.unmount()
  })

  it('prefers source-level execution rules and exposes their provenance and diagnostics', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      catalog_entry: {
        ...detail.catalog_entry,
        buy_logic: '按策略评分排序后买入符合条件的候选股',
        sell_logic: '出现策略卖出信号后调仓离场',
        execution_rules: {
          source: 'static_ast',
          buy: ['RSI(4) 上穿 32', '成交量/14日均量 > 0.85倍'],
          sell: ['持有满 7 个交易日', 'RSI(4) > 62'],
          timing: ['创业板指 7 日均线 ≥ 52 日均线'],
          risk: ['单日跌幅 ≤ -5%'],
          ranking: ['候选按 5日收益 降序排序', '每轮最多取排序前 6 名进入组合'],
          universe: ['股票代码前缀：30', '排除 ST 标的'],
          data: ['需要日线 OHLCV 数据'],
          dependencies: ['已静态展开共享函数：helpers.market_ok'],
          diagnostics: ['部分 PARAMS 使用环境变量覆盖；当前展示按源码默认值解析，实际运行环境变量优先。'],
          source_lines: { buy: [118], sell: [144], timing: [77] },
        },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = wrapper.get('.strategy-rules-panel')
    expect(panel.findAll('.strategy-logic-item-buy .strategy-rule-list li').map(item => item.text())).toEqual([
      'RSI(4) 上穿 32',
      '成交量/14日均量 > 0.85倍',
    ])
    expect(panel.findAll('.strategy-logic-item-sell .strategy-rule-list li').map(item => item.text())).toEqual([
      '持有满 7 个交易日',
      'RSI(4) > 62',
    ])
    expect(panel.text()).toContain('创业板指 7 日均线 ≥ 52 日均线')
    expect(panel.text()).toContain('股票池股票代码前缀：30排除 ST 标的')
    expect(panel.text()).toContain('候选排序候选按 5日收益 降序排序每轮最多取排序前 6 名进入组合')
    expect(panel.text()).toContain('规则可信度：规则版本尚未自动核对 · 来源 根据当前策略自动整理')
    expect(panel.text()).toContain('计算说明策略调用的共享计算条件已纳入上述规则')
    expect(panel.text()).not.toContain('helpers.market_ok')
    expect(panel.text()).toContain('需注意部分参数可由运行环境调整')
    expect(panel.text()).toContain('风控条件单日跌幅 ≤ -5%')
    wrapper.unmount()
  })

  it('accepts top-level execution rules when the detail endpoint promotes the manifest', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_rules: {
        source: 'manifest',
        manifest_file: 'execution_rules.json',
        source_file: 'strategy.py',
        source_status: 'verified',
        buy: [{ any: [{ all: ['市场上涨比例 ≥ 42%', '收盘价 ≥ 10日均线 × 97%'] }] }],
        sell: ['持仓到期：买入信号后第 4 个交易日退出'],
        timing: ['未启用指数择时'],
        risk: ['组合净值风控未启用（enable_nv=False）'],
        universe: ['股票代码前缀：300、301、688'],
        ranking: ['候选按 score 降序排序'],
        indicators: [{
          name: 'N日收盘收益率',
          purpose: '衡量个股多周期涨跌。',
          formula: ['R_N(t) = C_t ÷ C_(t-N) - 1'],
          variables: ['C_t：当日收盘价'],
          parameters: ['使用 N=1、5、20'],
          usage: ['5日收益用于买入，1日收益用于止损'],
          notes: ['这是行情滚动收益，不是持仓收益'],
        }],
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = wrapper.get('.strategy-rules-panel')
    expect(panel.text()).toContain('市场上涨比例 ≥ 42%')
    expect(panel.text()).toContain('收盘价 ≥ 10日均线 × 97%')
    expect(panel.text()).toContain('任一满足')
    expect(panel.text()).toContain('同时满足')
    expect(panel.text()).toContain('规则可信度：规则与当前策略版本一致 · 来源 策略随附的完整规则清单')
    expect(panel.text()).toContain('股票代码前缀：300、301、688')
    const indicators = panel.get('.strategy-indicators')
    expect(indicators.text()).toContain('指标计算公式')
    expect(indicators.text()).toContain('N日收盘收益率')
    expect(indicators.text()).toContain('R_N(t) = C_t ÷ C_(t-N) - 1')
    expect(indicators.text()).toContain('C_t：当日收盘价')
    expect(indicators.text()).toContain('使用 N=1、5、20')
    expect(indicators.text()).toContain('5日收益用于买入，1日收益用于止损')
    expect(indicators.text()).toContain('这是行情滚动收益，不是持仓收益')
    wrapper.unmount()
  })

  it('does not infer indicator formulas when the manifest provides none', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_rules: {
        source: 'manifest',
        source_status: 'verified',
        buy: ['RSI(4) 上穿 37', '成交量/19日均量 > 0.85倍'],
        sell: ['RSI(4) > 59'],
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = wrapper.get('.strategy-rules-panel')
    expect(panel.text()).toContain('RSI(4) 上穿 37')
    expect(panel.find('.strategy-indicators').exists()).toBe(false)
    expect(panel.text()).not.toContain('指标计算公式')
    expect(panel.text()).not.toContain('RSI：衡量近期涨跌强弱')
    wrapper.unmount()
  })

  it('explains the trading workflow, execution timing, and exit rules in trading language', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_policy: {
        signal_available_at: 'after_close',
        buy_timing: 'next_open',
        sell_timing: 'signal_close',
        shift_t1_sell: true,
      },
      config: {
        run: { signal_available_at: 'after_close' },
        portfolio: {
          max_single_position_pct: 0.25,
          cash_buffer_pct: 0.05,
          lot_size: 100,
        },
        transaction_cost: {
          enable: true,
          commission_rate: 0.0003,
          min_commission: 5,
          stamp_duty_rate: 0.0005,
          slippage_bps: 5,
        },
        trade_constraints: {
          enable_limit: true,
          limit_up_pct: 0.098,
          limit_down_pct: 0.098,
        },
      },
      catalog_entry: {
        ...detail.catalog_entry,
        position_text: '2*2',
        execution_rules: {
          source: 'manifest',
          source_status: 'verified',
          buy: [{ all: ['RSI(4) 上穿 37', '成交量/19日均量 > 0.85倍'] }],
          sell: [{ any: [
            '持仓到期：买入信号后第 4 个交易日退出',
            '止盈：2日收益 ≥ 3.4% 或 3日收益 ≥ 7.2%',
            '止损：2日收益 ≤ -5.5% 或收盘价 < 10日均线 × 96%',
          ] }],
          timing: ["idx['ef'] > idx['es']", "idx['close'] > idx['es']"],
          universe: ['股票代码前缀：300、301、688'],
          ranking: ['候选按 score 降序排序', '每轮最多取排序前 4 名进入组合'],
        },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = wrapper.get('.strategy-rules-panel')
    expect(panel.text()).toContain('收盘后计算信号')
    expect(panel.text()).toContain('指数短期均线 > 指数长期均线')
    expect(panel.text()).not.toContain("idx['ef']")
    expect(panel.text()).toContain('组合仓位：2 × 2，共 4 个持仓槽位')
    expect(panel.text()).toContain('买入：下一交易日开盘')
    expect(panel.text()).toContain('卖出：信号日收盘')
    expect(panel.text()).toContain('卖出遵守 T+1')
    expect(panel.text()).toContain('考虑涨跌停不可成交')
    expect(panel.text()).toContain('交易成本：佣金 0.03%')
    expect(panel.text()).toContain('卖出印花税 0.05%')
    expect(panel.text()).toContain('滑点 5.0 个基点')
    expect(panel.text()).toContain('单只股票上限 25.00%')
    expect(panel.text()).toContain('现金预留 5.00%')
    expect(panel.text()).toContain('按 100 股整数手成交')
    expect(panel.get('.exit-rule-group.is-positive').text()).toContain('2日收益 ≥ 3.4% 或 3日收益 ≥ 7.2%')
    expect(panel.get('.exit-rule-group.is-danger').text()).toContain('2日收益 ≤ -5.5% 或收盘价 < 10日均线 × 96%')
    expect(panel.get('.exit-rule-group.is-warning').text()).toContain('买入信号后第 4 个交易日退出')
    expect(panel.text()).toContain('任一满足即退出')
    expect(panel.find('.strategy-indicators').exists()).toBe(false)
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
