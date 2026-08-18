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
        CollapsiblePanel: false,
        DetailSectionHeader: false,
        DetailOverviewSection: false,
        DetailRulesSection: false,
        StrategyConditionTree: false,
        DetailPerformanceSection: false,
        DetailHoldingsSection: false,
        DetailReviewSection: false,
        DetailLedgerSection: false,
      },
    },
  })
}

async function expandStrategyRules(wrapper: ReturnType<typeof mountPage>) {
  const trigger = wrapper.get('#rules-conditions .collapsible-panel-trigger')
  if (trigger.attributes('aria-expanded') !== 'true') {
    await trigger.trigger('click')
    await flushPromises()
  }
  return wrapper.get('.strategy-rules-panel')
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

  it('keeps one current-state overview and defers repeated detail', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.findAll('#overview')).toHaveLength(1)
    expect(wrapper.find('.overview-current-panel').exists()).toBe(true)
    expect(wrapper.find('.overview-holdings-panel').exists()).toBe(false)
    expect(wrapper.find('.performance-interval-panel').exists()).toBe(false)
    expect(wrapper.get('#rules-conditions .collapsible-panel-trigger').attributes('aria-expanded')).toBe('false')
    expect(wrapper.findAll('.detail-view-mode-control')).toHaveLength(1)
    expect(wrapper.findAll('.rule-overview-card')).toHaveLength(2)

    const navigationGroups = wrapper.findAll('.research-nav-divider').map(item => item.text())
    expect(navigationGroups).toEqual(['核心判断', '执行核对', '研究验证'])
    expect(wrapper.findAll('.detail-section-index').map(item => item.text())).toEqual(['01', '02', '03', '04', '05', '06'])

    const navigationLabels = wrapper.findAll('.research-main-tab > span > strong').map(item => item.text())
    expect(navigationLabels).toEqual([
      '执行概览',
      '策略规则',
      '历史持仓',
      '成交账单',
      '交易复盘',
      '研究分析',
    ])

    await wrapper.get('.strategy-rule-jump').trigger('click')
    await flushPromises()
    expect(wrapper.get('#rules-conditions .collapsible-panel-trigger').attributes('aria-expanded')).toBe('true')

    await wrapper.get('select[aria-label="收益观察区间"]').setValue('3m')
    await flushPromises()
    expect(wrapper.find('.performance-interval-panel').exists()).toBe(true)
    wrapper.unmount()
  })

  it('replaces source-like header logic with a compact strategy summary', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      catalog_entry: {
        ...detail.catalog_entry,
        buy_logic: '源码条件：市场中位成交量比 > 1.4倍；收盘位置 ≥ 62%；成交量/均量在 0.35倍至 4.5倍之间',
        sell_logic: '源码条件：买入信号后第5个交易日到期',
        style_label: '波动反转型',
        portfolio_label: '3x2',
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const summary = wrapper.get('.strategy-identity-description').text()
    expect(summary).toContain('波动反转型策略')
    expect(summary).toContain('3x2 组合')
    expect(summary).not.toContain('源码条件')
    expect(summary).not.toMatch(/[≥≤<>]/)
    expect(summary.length).toBeLessThan(100)
    wrapper.unmount()
  })

  it('labels historical holding dates explicitly and compresses empty ledgers', async () => {
    libraryApi.fetchLibraryHoldings.mockResolvedValueOnce({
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

    expect(wrapper.get('.detail-focus-date').text()).toBe('最新持仓日 · 2025-01-03')
    await wrapper.get('select[aria-label="历史查看日期"]').setValue('2025-01-02')
    await flushPromises()
    expect(wrapper.get('.detail-focus-date').text()).toBe('历史快照 · 2025-01-02')
    expect(wrapper.get('.holdings-latest-button').text()).toContain('回到最新')

    expect(wrapper.find('.ledger-summary-panel').exists()).toBe(false)
    expect(wrapper.get('#details-summary').text()).toContain('没有可用的逐笔成交或订单记录')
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
    libraryApi.fetchLibraryNetValue.mockResolvedValueOnce({
      ...netValue,
      timing: {
        enabled: true,
        summary: { ok_days: 12, blocked_days: 3 },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = await expandStrategyRules(wrapper)
    const sections = panel.findAll('.investor-condition-section')
    expect(sections).toHaveLength(2)
    expect(sections.map(section => section.get('h3').text())).toEqual([
      '什么情况下买入',
      '什么情况下卖出',
    ])
    expect(panel.get('.investor-condition-section.is-buy').text()).toContain('市场前提')
    expect(panel.get('.investor-condition-section.is-buy').text()).toContain('只在市场择时允许开仓时考虑买入')
    expect(panel.get('.investor-condition-section.is-sell').text()).toContain('信号失效卖出')
    expect(panel.get('.investor-condition-section.is-sell').text()).toContain('组合净值降至 50.00% 或以下时清仓')
    expect(wrapper.get('#rules').text()).toContain('买入与卖出条件')
    expect(panel.text()).not.toContain('择时条件')
    expect(panel.text()).not.toContain('风控条件')
    expect(panel.text()).not.toContain('交易决策链')
    expect(panel.text()).not.toContain('允许开仓 12 天')
    wrapper.unmount()
  })

  it('translates source-level rules into natural investor language', async () => {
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

    const panel = await expandStrategyRules(wrapper)
    const buySection = panel.get('.investor-condition-section.is-buy')
    const sellSection = panel.get('.investor-condition-section.is-sell')
    expect(buySection.text()).toContain('RSI(4) 上穿 32')
    expect(buySection.text()).toContain('成交量高于近14日平均成交量的0.85倍')
    expect(buySection.text()).toContain('创业板指 7 日均线不低于52 日均线')
    expect(buySection.text()).toContain('仅关注股票代码以 30 开头的股票')
    expect(buySection.text()).toContain('不包括 ST 股票')
    expect(buySection.text()).toContain('每轮最多买入排名最高的 6 只股票')
    expect(sellSection.text()).toContain('持有满 7 个交易日')
    expect(sellSection.text()).toContain('RSI(4)高于62')
    expect(panel.text()).not.toContain('helpers.market_ok')
    expect(panel.text()).not.toContain('需要日线')
    expect(panel.text()).not.toContain('规则来源')
    expect(panel.text()).not.toContain('部分参数可由运行环境调整')
    expect(panel.text()).not.toContain('单日跌幅')
    expect(panel.text()).not.toMatch(/[≥≤<>]/)
    wrapper.unmount()
  })

  it('keeps common requirements and alternative buy paths explicit', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_rules: {
        source: 'manifest',
        manifest_file: 'execution_rules.json',
        source_file: 'strategy.py',
        source_status: 'verified',
        buy: [{ all: [
          '市场上涨比例 ≥ 42%',
          { any: [
            { all: ['高位旗形：收盘价 ≥ 10日均线 × 97%', '成交量/20日均量 ≤ 1.2倍'] },
            { all: ['突破确认：收盘价 > 前20日最高价 × 98.5%', '3日收益 ≥ 12%'] },
          ] },
          '同一标的最近 3 个交易日没有重复买入信号',
        ] }],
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

    const panel = await expandStrategyRules(wrapper)
    const buySection = panel.get('.investor-condition-section.is-buy')
    const groupTitles = buySection.findAll('.investor-condition-group h4').map(group => group.text())
    expect(groupTitles).toContain('市场环境')
    expect(groupTitles).toContain('买入情形一：爆发后整理')
    expect(groupTitles).toContain('买入情形二：放量突破')
    expect(groupTitles).toContain('信号间隔')
    expect(buySection.text()).toContain('市场中上涨股票的比例不低于42%')
    expect(buySection.text()).toContain('收盘价不低于10日均线的97%')
    expect(buySection.text()).toContain('成交量不高于近20日平均成交量的1.2倍')
    expect(buySection.text()).toContain('收盘价高于前20日最高价的98.5%')
    expect(buySection.text()).toContain('近3个交易日涨幅不低于12%')
    expect(buySection.text()).toContain('与其他买入情形任选其一；本组内需同时满足')
    expect(panel.find('.strategy-indicators').exists()).toBe(false)
    expect(panel.text()).not.toContain('规则来源')
    expect(panel.text()).not.toContain('R_N(t)')
    expect(panel.text()).not.toMatch(/[≥≤<>]/)
    wrapper.unmount()
  })

  it('uses authored investor explanations with calculations, units, and examples', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_rules: {
        investor_explanation: {
          buy: {
            summary: '先满足共同条件，再满足任意一种买入情形。',
            groups: [
              {
                title: '共同条件：收盘位置',
                logic: '两种买入情形都适用',
                items: [
                  {
                    title: '计算收盘在当天振幅中的位置',
                    description: '计算方法是“（收盘价 - 当日最低价）÷（当日最高价 - 当日最低价）× 100%”。',
                    example: '最高价10元、最低价9元、收盘价9.80元时，收盘位置为80%。',
                  },
                ],
              },
              {
                title: '买入情形：今天强势上涨',
                items: [
                  {
                    title: '短期均线基本走平或向上',
                    description: '5日均线可以略低于10日均线，但最多低0.5%；99.5%等于乘以0.995。',
                    example: '10日均线为10元时，5日均线至少9.95元；不是乘以0.95。',
                  },
                  {
                    title: '日常流动性足够',
                    description: '近20日平均成交额必须达到300万元。',
                    example: '策略中的3,000以千元为单位，换算为300万元。',
                  },
                ],
              },
            ],
          },
          sell: {
            summary: '下面任意一项成立就触发卖出。',
            groups: [
              {
                title: '短期上涨达到目标后卖出',
                items: [
                  {
                    title: '2日涨幅达到0.5%',
                    description: '当前收盘价相对2个交易日前收盘价上涨0.5%或以上；这不是从本次买入价计算的持仓收益。',
                  },
                ],
              },
            ],
          },
        },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = await expandStrategyRules(wrapper)
    expect(panel.text()).toContain('（收盘价 - 当日最低价）÷（当日最高价 - 当日最低价）× 100%')
    expect(panel.text()).toContain('99.5%等于乘以0.995')
    expect(panel.text()).toContain('3,000以千元为单位，换算为300万元')
    expect(panel.text()).toContain('不是从本次买入价计算的持仓收益')
    expect(panel.findAll('.investor-condition-item strong')).toHaveLength(4)
    expect(panel.findAll('.investor-condition-item small')).toHaveLength(3)
    for (const opaqueTerm of ['新鲜爆发修复', '爆发后整理质量', '有效区间', '按行情数据口径']) {
      expect(panel.text()).not.toContain(opaqueTerm)
    }
    wrapper.unmount()
  })

  it('keeps mixed and/or timing logic inside the buy prerequisites', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_rules: {
        buy: [{ all: ['趋势：收盘价 > 20日均线', '成交量/20日均量 ≥ 1.2倍'] }],
        sell: ['持仓到期：买入信号后第 5 个交易日退出'],
        timing: [{ any: [
          { all: ['指数收盘价 > 55日均线', '13日均线 > 55日均线 × 99.5%'] },
          { all: ['3日收益 > 3.5%', '8日收益 > 0%'] },
        ] }],
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = await expandStrategyRules(wrapper)
    const buySection = panel.get('.investor-condition-section.is-buy')
    const timingGroup = buySection.findAll('.investor-condition-group').find(group => group.text().startsWith('市场前提'))
    expect(timingGroup?.text()).toContain('按各条件中的“并且 / 或”关系判断')
    expect(timingGroup?.text()).toContain('指数收盘价高于55日均线')
    expect(timingGroup?.text()).toContain('13日均线高于55日均线的99.5%')
    expect(timingGroup?.text()).toContain('近3个交易日涨幅高于3.5%')
    expect(panel.findAll('.investor-condition-section')).toHaveLength(2)
    expect(panel.text()).not.toContain('择时条件')
    expect(panel.text()).not.toMatch(/[≥≤<>]/)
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

    const panel = await expandStrategyRules(wrapper)
    expect(panel.text()).toContain('RSI(4) 上穿 37')
    expect(panel.find('.strategy-indicators').exists()).toBe(false)
    expect(panel.text()).not.toContain('指标计算公式')
    expect(panel.text()).not.toContain('RSI：衡量近期涨跌强弱')
    wrapper.unmount()
  })

  it('groups sell triggers and omits transaction rules the investor already knows', async () => {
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
            '修复失败：收盘价 < 前一冲击日最低价 × 99.5% 且 3日收益 < -2%',
          ] }],
          timing: ["idx['ef'] > idx['es']", "idx['close'] > idx['es']"],
          universe: ['股票代码前缀：300、301、688'],
          ranking: ['候选按 score 降序排序', '每轮最多取排序前 4 名进入组合'],
        },
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = await expandStrategyRules(wrapper)
    const buySection = panel.get('.investor-condition-section.is-buy')
    const sellSection = panel.get('.investor-condition-section.is-sell')
    expect(buySection.text()).toContain('市场前提')
    expect(buySection.text()).toContain('指数短期均线高于指数长期均线')
    expect(buySection.text()).toContain('指数收盘价高于指数长期均线')
    expect(panel.text()).not.toContain("idx['ef']")
    expect(sellSection.findAll('.investor-condition-group h4').map(group => group.text())).toEqual([
      '到期卖出',
      '止盈卖出',
      '止损卖出',
      '信号失效卖出',
    ])
    expect(sellSection.text()).toContain('近2个交易日涨幅不低于3.4%')
    expect(sellSection.text()).toContain('近3个交易日涨幅不低于7.2%')
    expect(sellSection.text()).toContain('近2个交易日跌幅达到5.5%或以上')
    expect(sellSection.text()).toContain('收盘价低于10日均线的96%')
    expect(sellSection.text()).toContain('收盘价低于前一冲击日最低价的99.5%，并且近3个交易日跌幅超过2%')
    for (const hiddenText of [
      '收盘后计算信号',
      '买入时点',
      '卖出时点',
      'T+1',
      '涨跌停限制',
      '佣金',
      '印花税',
      '滑点',
      '现金预留',
      '成交数量',
      '执行口径',
      '指标计算公式',
      '规则来源',
    ]) {
      expect(panel.text()).not.toContain(hiddenText)
    }
    expect(panel.text()).not.toMatch(/[≥≤<>]/)
    wrapper.unmount()
  })

  it('separates labelled sell triggers from legacy nested text', async () => {
    libraryApi.fetchLibraryDetail.mockResolvedValueOnce({
      ...detail,
      execution_rules: {
        buy: ['趋势：收盘价 > 20日均线'],
        sell: '（（持仓到期：买入信号后 5 个交易日到期 或 止盈：（2日收益 ≥ 3.4% 或 3日收益 ≥ 7.2%）） 或 止损：（2日收益 ≤ -5.5% 或 收盘价 < 10日均线 × 96%））',
      },
    })

    const wrapper = mountPage()
    await flushPromises()

    const panel = await expandStrategyRules(wrapper)
    const sellSection = panel.get('.investor-condition-section.is-sell')
    expect(sellSection.findAll('.investor-condition-group h4').map(group => group.text())).toEqual([
      '到期卖出',
      '止盈卖出',
      '止损卖出',
    ])
    expect(sellSection.text()).toContain('买入信号后 5 个交易日到期')
    expect(sellSection.text()).toContain('近2个交易日涨幅不低于3.4%')
    expect(sellSection.text()).toContain('近2个交易日跌幅达到5.5%或以上')
    expect(sellSection.text()).not.toMatch(/[≥≤<>]/)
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
