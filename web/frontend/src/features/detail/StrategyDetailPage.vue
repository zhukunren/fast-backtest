<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, provide, reactive, ref, watch, watchEffect } from 'vue'
import {
  Activity,
  ArrowLeft,
  BadgeCheck,
  Bookmark,
  CalendarDays,
  ChartNoAxesCombined,
  ChevronRight,
  CircleCheck,
  CircleDollarSign,
  Info,
  Layers,
  ListChecks,
  Play,
  RefreshCw,
  ReceiptText,
  TableProperties,
  TriangleAlert,
  WalletCards,
  Zap,
} from '@lucide/vue'
import {
  fetchLibraryAnalysis,
  fetchLibraryDetail,
  fetchLibraryHoldings,
  fetchLibraryMetrics,
  fetchLibraryNetValue,
  fetchLibraryReview,
  fetchLibraryTrades,
  libraryReportUrl,
} from '../../api/library'
import DetailHoldingsSection from './components/DetailHoldingsSection.vue'
import DetailLedgerSection from './components/DetailLedgerSection.vue'
import DetailOverviewSection from './components/DetailOverviewSection.vue'
import DetailPerformanceSection from './components/DetailPerformanceSection.vue'
import DetailReviewSection from './components/DetailReviewSection.vue'
import {
  buildEffectiveDailyHoldings,
  buildHoldingsRowsBySlot,
  buildHoldingsRowsByStock,
  flattenDailyHoldings,
  getDailyHoldingsRowsForDate,
  getEffectiveHoldingsCurrentView,
  historyRowMatchesFilters,
  holdingDirectionLabel,
  holdingSharesScaled,
  normalizeHoldingsCurrentView,
  normalizeHoldingsDirectionFilterValue,
  normalizeHoldingsDisplayMode,
  normalizeHoldingsSlotFilterValue,
  resolveHoldingsSlotOptions,
} from './holdingsAggregation'
import {
  buildDrawdownTone,
  buildHoldingStockText,
  buildReturnTone,
  buildSampleTone,
  buildSharpeTone,
  buildSlotStockListText,
  buildWinRateTone,
  extractTimingConditions,
  formatCurrencyUnit,
  formatDateForInput,
  formatDateText,
  formatDrawdown,
  formatExecutionTiming,
  formatHoldingRatio,
  formatHoldingShares,
  formatInteger,
  formatMoney,
  formatPercent,
  formatPlainNumber,
  formatSignedMoney,
  inferHoldingDays,
  isRecord,
  metricQualityClass,
  metricTrendClass,
  normalizeDateKey,
  normalizeDrawdownValue,
  parseLooseDate,
  readBoolean,
  readNumber,
  readRateValue,
  readString,
  scaleMetricProgress,
} from './detailFormatters'
import {
  computeCurveMetrics,
  sliceNetValuePayload,
  trimNetValuePayloadEnd,
  type CurveMetricSnapshot,
} from './detailMetrics'
import { useDetailBacktestPolling } from './useDetailBacktestPolling'
import {
  DETAIL_PAGE_CONTEXT_KEY,
  type DetailPageContext,
  type StrategyTradeWorkflow,
  type StrategyWorkflowStep,
} from './detailPageContext'
import type {
  DailyHoldingRow,
  DailyHoldingHistoryRow,
  DailyHoldingsPayload,
  DailyHoldingsSummary,
  HoldingsCurrentView,
  HoldingsDisplayMode,
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  LibraryReviewResponse,
  NetValuePayload,
  SlotAggregatedHoldingRow,
  StockAggregatedHoldingRow,
  StrategyConditionNode,
  StrategyIndicatorDefinition,
  TableRow,
  TradesPayload,
} from '../../types/library'

const NetValueChartPanel = defineAsyncComponent(() => import('../../components/NetValueChartPanel.vue'))

interface TableColumn {
  key: string
  label: string
  align?: 'left' | 'center' | 'right'
}

interface LatestSignalItem {
  code: string
  name: string
}

interface LatestSignalSummary {
  date: string
  items: LatestSignalItem[]
}

interface ResolvedTradeColumns {
  code: string | null
  name: string | null
  buyDate: string | null
  sellDate: string | null
}

interface DetailEntryView {
  name: string
  title: string
  status: string
  status_label: string
  timestamp: string | null
  cum_return: number | null
  max_drawdown: number | null
  win_rate: number | null
  trade_count: number | null
  final_net_value: number | null
}

interface DetailSectionNavItem {
  id: DetailSectionId
  label: string
  note: string
}

interface DetailSubsectionNavItem {
  id: DetailSubsectionId
  sectionId: DetailSectionId
  label: string
  anchorId: string
  expandPanels?: readonly DetailPanelId[]
}

interface DashboardMetricCard {
  key: string
  label: string
  value: string
  valueClass?: string
  note: string
  accent: 'return' | 'risk' | 'quality' | 'trade'
  tone: string
  progress: number
}

interface DetailRangeOption {
  value: DetailRangeId
  label: string
  days: number | null
}

interface PerformanceMetricCell {
  label: string
  value: string
  note: string
  valueClass?: string
}

interface MetricSnapshot {
  cum_return: number | null
  max_drawdown: number | null
  ann_return: number | null
  sharpe: number | null
  win_rate: number | null
  total_trades: number | null
  avg_holding_days: number | null
}

interface StrategyLogicItem {
  key: 'buy' | 'sell' | 'timing' | 'risk'
  label: string
  rules: StrategyConditionNode[]
  value: string
  note: string
}

interface StrategyRuleGroup {
  key: string
  label: string
  items: string[]
}

interface StrategyRuleProvenance {
  label: string
  status: string
  statusLabel: string
  sourceFile: string
  sourceSha256: string
}

type StrategyExitKey = 'profit' | 'stop' | 'expiry' | 'signal' | 'other'
type StrategyExitTone = 'positive' | 'danger' | 'neutral' | 'warning'

const HUMAN_RULE_REPLACEMENTS: Array<[RegExp, string]> = [
  [/Prioritizes the strongest moderate leader return on each thrust day\.?/gi, '优先选择市场加速日中涨幅适中且领涨强度最高的股票'],
  [/Prioritizes stronger intraday repair, deeper rejected gaps, and high closes\.?/gi, '优先选择日内修复更强、跳空下探后收回幅度更大且收盘位置更高的股票'],
  [/Ranks breakout bars by same-day expansion strength\.?/gi, '按突破当日的价格扩张强度排序'],
  [/Prioritizes same-day leadership after the dual-horizon restart filters\.?/gi, '通过长短周期重启条件后，优先选择当日领涨强度更高的股票'],
  [/Ranks eligible stocks by same-day moderate leadership strength\.?/gi, '在合格股票中优先选择当日涨幅适中且领涨强度更高的股票'],
  [/Ranks valid reclaims by same-day recovery strength\.?/gi, '按当日收复强度对合格股票排序'],
  [/Uses OHLCV and amount only; market breadth and ranks are computed from the daily panel\.?/gi, '仅使用日线开盘价、最高价、最低价、收盘价、成交量和成交额；市场广度与排名按每日横截面计算'],
  [/Daily cross-sectional acceptance score emphasizing five-day return acceleration, close quality, turnover, breadth, and rank\.?/gi, '按日横向评分，重点比较5日涨幅加速、收盘质量、成交活跃度、市场广度和相对排名'],
  [/Daily cross-sectional repair score emphasizing intraday recovery, five-day context, breadth, and rank\.?/gi, '按日横向评分，重点比较日内修复、5日走势、市场广度和相对排名'],
  [/Prioritizes stronger intraday repair, deeper rejected gaps, high close location, and constructive medium-horizon context\.?/gi, '优先选择日内修复更强、跳空下探后收回幅度更大、收盘位置更高且中期走势更健康的股票'],
  [/idx\[['"]close['"]\]/gi, '指数收盘价'],
  [/idx\[['"]hp['"]\]/gi, '指数前期高点'],
  [/idx\[['"]ef['"]\]/gi, '指数短期均线'],
  [/idx\[['"]es['"]\]/gi, '指数长期均线'],
  [/STRATEGY_META\.use_index_timing\s*=\s*False/gi, '未启用指数择时'],
  [/STRATEGY_META\.use_index_timing\s*=\s*True/gi, '已启用指数择时'],
  [/use_index_timing\s*=\s*False/gi, '未启用指数择时'],
  [/use_board_timing\s*=\s*False/gi, '未启用板块择时'],
  [/use_board_timing\s*=\s*True/gi, '已启用板块择时'],
  [/time_ok\s*=\s*True/gi, '择时通过'],
  [/time_ok\s*==\s*True/gi, '择时通过'],
  [/time_ok\s*!=\s*True/gi, '择时未通过'],
  [/enable_nv\s*=\s*False/gi, '组合净值风控未启用'],
  [/enable_dd\s*=\s*False/gi, '组合回撤风控未启用'],
  [/enable_dd\s*=\s*True/gi, '组合回撤风控已启用'],
  [/candidate_priority/gi, '候选优先级评分'],
  [/mf_acceptance_score/gi, '市场环境与个股承接评分'],
  [/score\s*=\s*/gi, '候选评分 = '],
  [/\bscore\b/gi, '候选评分'],
  [/\bpbqr_rank\b/gi, '回撤修复排名'],
  [/\bburst_rank\b/gi, '爆发强度排名'],
  [/\bpbqr_score\b/gi, '回撤修复评分'],
  [/\bburst_score\b/gi, '爆发强度评分'],
  [/\baccept_rank\b/gi, '承接质量排名'],
  [/\bburst_seed\b/gi, '前期爆发信号'],
  [/\bseed_lookback\b/gi, '前期爆发回看窗口'],
  [/STRATEGY_META\.portfolio_num_j\s*\/\s*portfolio_num_i/gi, '策略设定的组合槽位数'],
  [/\btrade_date\b/gi, '交易日'],
  [/apply_guardrails/gi, '成交与风险约束'],
  [/\btime_ok\b/gi, '择时许可'],
  [/\bOHLCV\b/gi, '开盘价、最高价、最低价、收盘价和成交量'],
  [/\bamount\b/gi, '成交额'],
]

function humanizeRuleText(value: string): string {
  return HUMAN_RULE_REPLACEMENTS.reduce((text, [pattern, replacement]) => text.replace(pattern, replacement), value)
    .replace(/源码说明\s*[:：]\s*/gi, '排序含义：')
    .replace(/源码单位/gi, '策略数据单位')
    .replace(/已静态展开共享函数\s*[:：]\s*[\w.]+/gi, '策略调用的共享计算条件已纳入上述规则')
    .replace(/指数数据\s*[:：]\s*399006\.SZ/gi, '市场择时使用创业板指')
    .replace(/源码只生成/gi, '策略仅设置')
    .replace(/源码明确排除/gi, '策略明确排除')
    .replace(/部分 PARAMS 使用环境变量覆盖；当前展示按源码默认值解析，实际运行环境变量优先。/gi, '部分参数可由运行环境调整；当前显示的是策略默认参数，实际回测以当次运行记录为准。')
    .replace(/\s+/g, ' ')
    .replace(/（\s*/g, '（')
    .replace(/\s*）/g, '）')
    .trim()
}

function humanizeConditionTree(node: StrategyConditionNode): StrategyConditionNode {
  return {
    ...node,
    label: node.label ? humanizeRuleText(node.label) : node.label,
    text: node.text ? humanizeRuleText(node.text) : node.text,
    children: node.children?.map(humanizeConditionTree),
  }
}

function splitExitRule(rule: string): string[] {
  const normalized = humanizeRuleText(rule)
    .replace(/^[（(\s]+/, '')
    .replace(/[）)\s]+$/, '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!normalized) return []
  if (/(?:没有|未设置|无).*(?:止盈|止损)/.test(normalized)) return [normalized]
  const markerPattern = /(持仓到期|止盈|止损|修复失败)\s*：?/g
  const markers = Array.from(normalized.matchAll(markerPattern))
  let pieces: string[]
  if (markers.length > 1) {
    pieces = markers.map((marker, index) => normalized
      .slice(marker.index || 0, markers[index + 1]?.index ?? normalized.length)
      .replace(/[）)]*\s*或\s*$/, '')
      .trim())
  } else {
    pieces = normalized.split(/[）)]?\s*(?:或|；|;|\|\|)\s*[（(]?/g)
  }
  pieces = pieces.map(item => item.trim().replace(/^任一满足：?/, '').trim()).filter(Boolean)
  return Array.from(new Set(pieces))
}

function classifyExitRule(rule: string): StrategyExitKey {
  if (/(?:没有|未设置|无).*(?:止盈|止损)/i.test(rule)) return 'other'
  if (/到期|持有满|第\s*\d+\s*个交易日|持仓期限/i.test(rule)) return 'expiry'
  if (/止盈|收益\s*[≥>]|涨幅|利润兑现|RSI\s*\(\s*\d+\s*\)\s*[≥>]|RSI.*升至/i.test(rule)) return 'profit'
  if (/止损|收益\s*[≤<]\s*-|跌幅|跌破|破坏|失败|低于前一冲击日最低价|收盘价?\s*[<≤].*(?:EMA|均线)/i.test(rule)) return 'stop'
  if (/卖出|退出|信号|均线/i.test(rule)) return 'signal'
  return 'other'
}

function ruleGroupLabel(key: StrategyExitKey): string {
  return ({
    profit: '止盈 / 获利了结',
    stop: '止损 / 趋势破坏',
    expiry: '到期退出',
    signal: '信号失效退出',
    other: '其他退出条件',
  })[key]
}

function ruleGroupTone(key: StrategyExitKey): StrategyExitTone {
  const tones: Record<StrategyExitKey, StrategyExitTone> = {
    profit: 'positive',
    stop: 'danger',
    expiry: 'warning',
    signal: 'neutral',
    other: 'neutral',
  }
  return tones[key]
}

function translateTimingRule(text: string): string {
  return humanizeRuleText(text)
    .replace(/未启用指数择时\s*\([^)]*\)/gi, '未启用指数择时')
    .replace(/未启用独立板块择时\s*\([^)]*\)/gi, '未启用板块择时')
}

function conditionNodeTexts(node: StrategyConditionNode): string[] {
  const ownText = node.text ? [humanizeRuleText(node.text)] : []
  const childText = node.children?.flatMap(conditionNodeTexts) || []
  return [...ownText, ...childText].filter(Boolean)
}

function resolveExecutionPolicy(payload: LibraryDetailResponse | null): Record<string, unknown> {
  const data = payload && typeof payload === 'object' ? payload : {}
  const extra = isRecord(data.extra) ? data.extra : {}
  const candidates = [
    data.execution_policy,
    extra.execution_policy,
    data.cache_config && isRecord(data.cache_config) ? data.cache_config.execution_policy : null,
  ]
  return candidates.find(candidate => isRecord(candidate)) as Record<string, unknown> || {}
}

function uniqueNonEmpty(values: string[]): string[] {
  return Array.from(new Set(values.map(value => value.trim()).filter(Boolean)))
}

function indicatorTextList(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value.trim()] : []
  if (!Array.isArray(value)) return []
  return value
    .filter((item): item is string => typeof item === 'string')
    .map(item => item.trim())
    .filter(Boolean)
}

function readStrategyIndicators(value: unknown): StrategyIndicatorDefinition[] {
  if (!Array.isArray(value)) return []
  return value.flatMap(item => {
    if (!isRecord(item)) return []
    const name = readString(item.name)
    const formula = indicatorTextList(item.formula)
    if (!name || !formula.length) return []
    return [{
      name,
      purpose: readString(item.purpose) || undefined,
      formula,
      variables: indicatorTextList(item.variables),
      parameters: indicatorTextList(item.parameters),
      usage: indicatorTextList(item.usage),
      notes: indicatorTextList(item.notes),
    }]
  })
}

function describePositionText(value: string): string {
  const normalized = value.trim()
  const match = normalized.match(/^(\d+)\s*[*x×]\s*(\d+)$/i)
  if (!match) return normalized
  const first = Number(match[1])
  const second = Number(match[2])
  return `${first} × ${second}，共 ${first * second} 个持仓槽位`
}

const readStringList = (value: unknown): string[] => (
  Array.isArray(value)
    ? value.flatMap(item => readStringList(item)).filter(Boolean)
    : typeof value === 'string'
      ? [value.replace(/\s+/g, ' ').trim()].filter(Boolean)
      : isRecord(value)
        ? typeof value.text === 'string'
          ? readStringList(value.text)
          : [
              Object.prototype.hasOwnProperty.call(value, 'all')
                ? `同时满足：${readStringList(value.all).join('；')}`
                : '',
              Object.prototype.hasOwnProperty.call(value, 'any')
                ? `任一满足：${readStringList(value.any).join('；')}`
                : '',
              Object.prototype.hasOwnProperty.call(value, 'none')
                ? `均不满足：${readStringList(value.none).join('；')}`
                : '',
            ].filter(Boolean)
        : []
)

const conditionOperator = (value: unknown): 'and' | 'or' | 'not' | '' => {
  const normalized = readString(value).toLowerCase()
  if (normalized === 'all' || normalized === 'and') return 'and'
  if (normalized === 'any' || normalized === 'or') return 'or'
  if (normalized === 'none' || normalized === 'not') return 'not'
  return ''
}

function readConditionNodes(value: unknown): StrategyConditionNode[] {
  if (typeof value === 'string') {
    const text = value.replace(/\s+/g, ' ').trim()
    return text ? [{ text }] : []
  }
  if (Array.isArray(value)) return value.flatMap(item => readConditionNodes(item))
  if (!isRecord(value)) return []

  const text = readString(value.text)
  const children = Array.isArray(value.children)
    ? readConditionNodes(value.children)
    : []
  const explicitOperator = conditionOperator(value.operator)
  if (explicitOperator && children.length) {
    return [{
      operator: explicitOperator,
      label: readString(value.label) || undefined,
      text: text || undefined,
      children,
    }]
  }

  for (const [key, operator] of [['all', 'and'], ['any', 'or'], ['none', 'not']] as const) {
    if (Object.prototype.hasOwnProperty.call(value, key)) {
      const nested = readConditionNodes(value[key])
      if (nested.length) return [{ operator, children: nested }]
    }
  }

  return text ? [{ text }] : []
}

function conditionLeaves(items: string[]): StrategyConditionNode[] {
  return items.map(text => ({ text }))
}

function collapseConditionNode(node: StrategyConditionNode): StrategyConditionNode {
  const children = (node.children || []).map(collapseConditionNode)
  if (node.operator === 'and' || node.operator === 'or') {
    const flattened = children.flatMap(child => (
      child.operator === node.operator
        && !child.text
        && (!child.label || child.label === node.label)
        ? child.children || []
        : [child]
    ))
    return { ...node, children: flattened }
  }
  return { ...node, children }
}

function resolveExecutionRules(payload: LibraryDetailResponse | null): Record<string, unknown> {
  const data = payload && typeof payload === 'object' ? payload : {}
  const catalogEntry = isRecord(data.catalog_entry) ? data.catalog_entry : {}
  const extra = isRecord(data.extra) ? data.extra : {}
  const candidates = [data.execution_rules, catalogEntry.execution_rules, extra.execution_rules]
  return candidates.find(candidate => isRecord(candidate)) as Record<string, unknown> || {}
}

interface SectionNavigationIntent {
  sectionId: DetailSectionId
  subsectionId?: DetailSubsectionId
  source: 'explicit' | 'history' | 'restore'
}

interface DetailNavigationTarget {
  sectionId: DetailSectionId
  subsectionId?: DetailSubsectionId
}

interface ScrollToSectionOptions {
  updateHash?: boolean
  focus?: boolean
  intent?: SectionNavigationIntent['source'] | false
}

type DetailSectionId = 'overview' | 'performance' | 'holdings' | 'review' | 'details'
type DetailSubsectionId =
  | 'overview/rules'
  | 'performance/distribution'
  | 'performance/risk'
  | 'performance/cycles'
  | 'holdings/current'
  | 'holdings/history'
  | 'holdings/heatmap'
  | 'review/signals'
  | 'review/holdings'
  | 'review/stocks'
  | 'details/summary'
  | 'details/executions'
  | 'details/orders'
type DetailPanelId =
  | 'advancedMetrics'
  | 'scoreDetails'
  | 'returnHeatmap'
  | 'marketState'
  | 'yearlyPerformance'
  | 'holdingsHeatmap'
  | 'reviewStocks'
  | 'holdingHistory'
  | 'executionRecords'
  | 'orderRecords'
type DetailViewMode = 'simple' | 'advanced'
type DetailRangeId = '3m' | '6m' | '1y' | 'all'

const DETAIL_SECTIONS: ReadonlyArray<DetailSectionNavItem> = [
  { id: 'overview', label: '决策总览', note: '结论与质量' },
  { id: 'performance', label: '收益与风险', note: '曲线与归因' },
  { id: 'holdings', label: '持仓暴露', note: '仓位与账户' },
  { id: 'review', label: '交易复盘', note: '信号与个股' },
  { id: 'details', label: '成交账单', note: '流水与导出' },
]

const DETAIL_SUBSECTIONS: ReadonlyArray<DetailSubsectionNavItem> = [
  { id: 'overview/rules', sectionId: 'overview', label: '执行条件', anchorId: 'overview-rules' },
  { id: 'performance/distribution', sectionId: 'performance', label: '回撤与分布', anchorId: 'performance-distribution' },
  { id: 'performance/risk', sectionId: 'performance', label: '风险研究', anchorId: 'performance-risk', expandPanels: ['advancedMetrics'] },
  { id: 'performance/cycles', sectionId: 'performance', label: '周期与市场', anchorId: 'performance-cycles', expandPanels: ['returnHeatmap'] },
  { id: 'holdings/current', sectionId: 'holdings', label: '当前持仓', anchorId: 'holdings-current' },
  { id: 'holdings/history', sectionId: 'holdings', label: '历史持仓', anchorId: 'holdings-history', expandPanels: ['holdingHistory'] },
  { id: 'holdings/heatmap', sectionId: 'holdings', label: '持仓热力', anchorId: 'holdings-heatmap', expandPanels: ['holdingsHeatmap'] },
  { id: 'review/signals', sectionId: 'review', label: '最近信号', anchorId: 'review-signals' },
  { id: 'review/holdings', sectionId: 'review', label: '持仓复盘', anchorId: 'review-holdings' },
  { id: 'review/stocks', sectionId: 'review', label: '个股复盘', anchorId: 'review-stocks', expandPanels: ['reviewStocks'] },
  { id: 'details/summary', sectionId: 'details', label: '账单摘要', anchorId: 'details-summary' },
  { id: 'details/executions', sectionId: 'details', label: '逐笔成交', anchorId: 'details-executions', expandPanels: ['executionRecords'] },
  { id: 'details/orders', sectionId: 'details', label: '订单流水', anchorId: 'details-orders', expandPanels: ['orderRecords'] },
]

const DETAIL_RANGE_OPTIONS: ReadonlyArray<DetailRangeOption> = [
  { value: '3m', label: '近3月', days: 90 },
  { value: '6m', label: '近6月', days: 180 },
  { value: '1y', label: '近1年', days: 365 },
  { value: 'all', label: '全部', days: null },
]

const LEDGER_PAGE_SIZE = 50

const DEFAULT_EXPANDED_PANELS: Record<DetailPanelId, boolean> = {
  advancedMetrics: false,
  scoreDetails: false,
  returnHeatmap: false,
  marketState: false,
  yearlyPerformance: false,
  holdingsHeatmap: false,
  reviewStocks: false,
  holdingHistory: false,
  executionRecords: false,
  orderRecords: false,
}

const CURRENT_HOLDING_DETAIL_COLUMNS: TableColumn[] = [
  { key: 'slot', label: '槽位' },
  { key: 'stock', label: '股票' },
  { key: 'direction', label: '方向', align: 'center' },
  { key: 'shares', label: '股数', align: 'right' },
  { key: 'close', label: '收盘价', align: 'right' },
  { key: 'cost_price', label: '成本价', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'nv', label: '净值', align: 'right' },
  { key: 'position_ratio', label: '仓位', align: 'right' },
]

const CURRENT_HOLDING_STOCK_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'slots_text', label: '涉及组合' },
  { key: 'close', label: '收盘价', align: 'right' },
  { key: 'cost_price', label: '成本价', align: 'right' },
  { key: 'shares', label: '有效股数', align: 'right' },
  { key: 'original_shares', label: '原始股数', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'position_ratio', label: '合计仓位', align: 'right' },
]

const CURRENT_HOLDING_STOCK_SIMPLE_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'shares', label: '当前股数', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
]

const CURRENT_HOLDING_SLOT_COLUMNS: TableColumn[] = [
  { key: 'slot', label: '槽位' },
  { key: 'stock_count', label: '持仓只数', align: 'right' },
  { key: 'stocks_text', label: '股票列表' },
  { key: 'shares', label: '有效股数', align: 'right' },
  { key: 'original_shares', label: '原始股数', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'nv', label: '净值', align: 'right' },
  { key: 'position_ratio', label: '合计仓位', align: 'right' },
]

const HOLDING_HISTORY_COLUMNS: TableColumn[] = [
  { key: 'date', label: '日期' },
  ...CURRENT_HOLDING_DETAIL_COLUMNS,
]

const RESEARCH_YEARLY_COLUMNS: TableColumn[] = [
  { key: 'period', label: '年度' },
  { key: 'return', label: '收益', align: 'right' },
  { key: 'max_drawdown', label: '最大回撤', align: 'right' },
  { key: 'day_count', label: '交易日', align: 'right' },
  { key: 'positive_days', label: '上涨日', align: 'right' },
  { key: 'negative_days', label: '下跌日', align: 'right' },
]

const MARKET_STATE_COLUMNS: TableColumn[] = [
  { key: 'label', label: '市场状态' },
  { key: 'day_count', label: '样本日', align: 'right' },
  { key: 'return', label: '策略收益', align: 'right' },
  { key: 'benchmark_return', label: '基准收益', align: 'right' },
  { key: 'excess_return', label: '超额', align: 'right' },
  { key: 'max_drawdown', label: '最大回撤', align: 'right' },
  { key: 'positive_day_ratio', label: '正收益日', align: 'right' },
]

const SCORE_COMPONENT_COLUMNS: TableColumn[] = [
  { key: 'component', label: '评分维度' },
  { key: 'score', label: '得分', align: 'right' },
  { key: 'weight', label: '权重', align: 'right' },
]

const REVIEW_STOCK_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'holding_days', label: '持仓日', align: 'right' },
  { key: 'date_range', label: '区间' },
  { key: 'latest_holding_value', label: '最新市值', align: 'right' },
  { key: 'max_holding_value', label: '最大市值', align: 'right' },
  { key: 'latest_unrealized_pnl', label: '最新浮盈', align: 'right' },
  { key: 'realized_return_sum', label: '交易收益和', align: 'right' },
  { key: 'avg_position_ratio', label: '平均仓位', align: 'right' },
  { key: 'trade_count', label: '交易数', align: 'right' },
]

const props = defineProps<{
  name: string
}>()

const loading = ref(true)
const error = ref('')
const detail = ref<LibraryDetailResponse | null>(null)
const trades = ref<TradesPayload | null>(null)
const holdings = ref<DailyHoldingsPayload | null>(null)
const metrics = ref<LibraryMetricsResponse | null>(null)
const analysis = ref<LibraryAnalysisResponse | null>(null)
const review = ref<LibraryReviewResponse | null>(null)
const netValue = ref<NetValuePayload | null>(null)
const focusDate = ref('')
const showcaseFocusDate = ref('')
const holdingsDisplayMode = ref<HoldingsDisplayMode>('simple')
const holdingsCurrentView = ref<HoldingsCurrentView>('detail')
const holdingsHistorySearchInput = ref('')
const holdingsHistorySearch = ref('')
const holdingsSlotFilter = ref('all')
const holdingsDirectionFilter = ref<'all' | 'buy' | 'sell' | 'hold'>('all')
const executionSearch = ref('')
const orderSearch = ref('')
const activeSection = ref<DetailSectionId>('overview')
const activeSubsection = ref<DetailSubsectionId | null>(null)
const compactNavigation = ref(false)
const expandedPanels = ref<Record<DetailPanelId, boolean>>({ ...DEFAULT_EXPANDED_PANELS })
const detailViewMode = ref<DetailViewMode>('simple')
const activeRange = ref<DetailRangeId>('all')
const supportingDataLoading = ref(false)
const supportingDataError = ref('')
const reviewDataLoading = ref(false)
const reviewDataError = ref('')
const coreDataWarning = ref('')
let scrollSpyFrame: number | null = null
let sectionNavigationIntent: SectionNavigationIntent | null = null
let pendingHashTarget: DetailNavigationTarget | null = null
let initialSectionNavigationComplete = false
let stickyLayoutResizeObserver: ResizeObserver | null = null
let observedStickyHeader: HTMLElement | null = null
let pendingSupportReanchor: DetailNavigationTarget | null = null
let pendingReviewReanchor: DetailNavigationTarget | null = null
let holdingHistorySearchTimer: number | null = null
let contextQueryReady = false

let loadToken = 0

const {
  backtestActionPending,
  backtestActionMessage,
  rerunCurrentStrategy,
  reset: resetBacktestTracking,
} = useDetailBacktestPolling({
  name: () => props.name,
  loadPage,
  hasError: () => Boolean(error.value),
})

const entry = computed<DetailEntryView>(() => mergeDetailEntry(detail.value, props.name))
const cacheActualEndDate = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const cacheConfig = isRecord(detail.value?.cache_config) ? detail.value.cache_config : {}
  const effectiveWindow = isRecord(cacheConfig.effective_window) ? cacheConfig.effective_window : {}
  return normalizeDateKey(
    readString(catalogEntry.cache_actual_end_time)
      || readString(effectiveWindow.end_time),
  )
})
const effectiveHoldings = computed<DailyHoldingsPayload | null>(() => (
  buildEffectiveDailyHoldings(holdings.value, cacheActualEndDate.value)
))
const holdingsDates = computed(() => effectiveHoldings.value?.dates ?? [])
const latestHoldingDate = computed(() => holdingsDates.value.reduce((latest, date) => {
  if (!latest) return date
  return normalizeDateKey(date) > normalizeDateKey(latest) ? date : latest
}, ''))
const effectiveHoldingsView = computed<HoldingsCurrentView>(() => (
  getEffectiveHoldingsCurrentView(holdingsDisplayMode.value, holdingsCurrentView.value)
))
const holdingsStatusText = computed(() => {
  if (loading.value) return '正在加载每日持仓...'
  if (supportingDataLoading.value) return '正在加载每日持仓与成交账单...'
  if (!effectiveHoldings.value) return '暂无每日持仓缓存，请先重新回测生成新版数据。'
  if (!holdingsDates.value.length) return '当前每日持仓缓存为空。'
  return `已加载 ${holdingsDates.value.length} 个交易日，可按日期查看账户摘要、持仓与成交。`
})
const holdingsSummary = computed<DailyHoldingsSummary | null>(() => {
  if (!effectiveHoldings.value || !focusDate.value) return null
  return effectiveHoldings.value.summary_by_date?.[focusDate.value] ?? null
})
const currentHoldingRawRows = computed<DailyHoldingRow[]>(() => {
  return getDailyHoldingsRowsForDate(effectiveHoldings.value, focusDate.value)
})
const currentHoldingViewRows = computed<Array<DailyHoldingRow | StockAggregatedHoldingRow | SlotAggregatedHoldingRow>>(() => {
  if (!focusDate.value) return []
  if (effectiveHoldingsView.value === 'stock') return buildHoldingsRowsByStock(currentHoldingRawRows.value)
  if (effectiveHoldingsView.value === 'slot') return buildHoldingsRowsBySlot(currentHoldingRawRows.value)
  return currentHoldingRawRows.value
})
const currentHoldingColumns = computed<TableColumn[]>(() => {
  if (effectiveHoldingsView.value === 'stock') {
    return holdingsDisplayMode.value === 'simple' ? CURRENT_HOLDING_STOCK_SIMPLE_COLUMNS : CURRENT_HOLDING_STOCK_COLUMNS
  }
  if (effectiveHoldingsView.value === 'slot') return CURRENT_HOLDING_SLOT_COLUMNS
  return CURRENT_HOLDING_DETAIL_COLUMNS
})
const currentHoldingDisplayRows = computed<TableRow[]>(() => {
  return buildCurrentHoldingDisplayRows(
    currentHoldingViewRows.value,
    effectiveHoldingsView.value,
    holdingsDisplayMode.value,
    focusDate.value,
  )
})
const holdingsSlotOptions = computed(() => resolveHoldingsSlotOptions(effectiveHoldings.value))
const holdingHistoryRows = computed<DailyHoldingHistoryRow[]>(() => flattenDailyHoldings(effectiveHoldings.value))
const holdingHistoryFilteredRows = computed<DailyHoldingHistoryRow[]>(() => {
  const slotFilter = normalizeHoldingsSlotFilterValue(holdingsSlotFilter.value, effectiveHoldings.value)
  const directionFilter = normalizeHoldingsDirectionFilterValue(holdingsDirectionFilter.value)
  return holdingHistoryRows.value.filter(row => historyRowMatchesFilters(row, {
    searchValue: holdingsHistorySearch.value,
    slotFilter,
    directionFilter,
  }))
})
const holdingHistoryDisplayRows = computed<TableRow[]>(() => {
  return holdingHistoryFilteredRows.value.map(row => buildDetailHoldingDisplayRow(row, row.trade_date || ''))
})
const latestHoldingsSummary = computed<DailyHoldingsSummary | null>(() => {
  if (!effectiveHoldings.value || !latestHoldingDate.value) return null
  return effectiveHoldings.value.summary_by_date?.[latestHoldingDate.value] ?? null
})
const overviewHoldingRawRows = computed<DailyHoldingRow[]>(() => {
  return getDailyHoldingsRowsForDate(effectiveHoldings.value, latestHoldingDate.value)
})
const overviewHoldingStockRows = computed<StockAggregatedHoldingRow[]>(() => {
  return buildHoldingsRowsByStock(overviewHoldingRawRows.value)
})
const latestPositionRatio = computed(() => {
  const positionValue = readNumber(latestHoldingsSummary.value?.position_value)
  const asset = readNumber(latestHoldingsSummary.value?.asset)
  if (positionValue != null && asset != null && asset > 0) return positionValue / asset
  const ratios = overviewHoldingStockRows.value
    .map(row => readNumber(row.position_ratio))
    .filter((value): value is number => value != null)
  return ratios.length ? ratios.reduce((sum, value) => sum + value, 0) : null
})
const latestCashRatio = computed(() => {
  const cash = readNumber(latestHoldingsSummary.value?.cash)
  const asset = readNumber(latestHoldingsSummary.value?.asset)
  if (cash != null && asset != null && asset > 0) return cash / asset
  const positionRatio = latestPositionRatio.value
  return positionRatio == null ? null : Math.max(0, 1 - positionRatio)
})
const overviewExposureRows = computed(() => {
  const asset = readNumber(latestHoldingsSummary.value?.asset)
  return overviewHoldingStockRows.value
    .map(row => {
      const holdingValue = readNumber(row.holding_value)
      const fallbackRatio = readNumber(row.position_ratio)
      const weight = holdingValue != null && asset != null && asset > 0
        ? holdingValue / asset
        : fallbackRatio
      const code = readString(row.code)
      const name = readString(row.name)
      return {
        key: `${code}-${name}`,
        label: [code, name].filter(Boolean).join(' ') || '未命名持仓',
        weight: weight == null ? 0 : Math.max(0, weight),
        value: formatMoney(holdingValue),
      }
    })
    .filter(row => row.weight > 0)
    .sort((left, right) => right.weight - left.weight)
    .slice(0, 5)
})
const overviewTopFiveConcentration = computed(() => (
  overviewExposureRows.value.reduce((sum, row) => sum + row.weight, 0)
))
const overviewExposureFacts = computed(() => [
  { label: '当前仓位', value: formatPercent(latestPositionRatio.value) },
  { label: '现金比例', value: formatPercent(latestCashRatio.value) },
  { label: '持仓股票', value: `${overviewHoldingStockRows.value.length} 只` },
  { label: 'Top 5 集中度', value: formatPercent(overviewTopFiveConcentration.value) },
])
const overviewExecutionFacts = computed(() => [
  {
    label: '最新持仓日',
    value: latestHoldingDate.value || '-',
    valueClass: '',
  },
  {
    label: '总资产',
    value: formatMoney(latestHoldingsSummary.value?.asset),
    valueClass: '',
  },
  {
    label: '浮动盈亏',
    value: formatSignedMoney(latestHoldingsSummary.value?.unrealized_pnl),
    valueClass: metricTrendClass(latestHoldingsSummary.value?.unrealized_pnl),
  },
  {
    label: '最新净值',
    value: formatPlainNumber(latestHoldingsSummary.value?.net_value, 4),
    valueClass: '',
  },
])
const overviewExecutionState = computed(() => {
  if (!latestHoldingDate.value) return { label: '等待持仓数据', tone: 'is-idle' }
  if (!overviewHoldingStockRows.value.length) return { label: '当前空仓', tone: 'is-idle' }
  return { label: '持仓运行中', tone: 'is-active' }
})
const activeRangeOption = computed(() => DETAIL_RANGE_OPTIONS.find(option => option.value === activeRange.value) ?? DETAIL_RANGE_OPTIONS[DETAIL_RANGE_OPTIONS.length - 1])
const effectiveNetValue = computed<NetValuePayload | null>(() => {
  return trimNetValuePayloadEnd(netValue.value, cacheActualEndDate.value)
})
const netValueDates = computed(() => Array.isArray(effectiveNetValue.value?.dates) ? effectiveNetValue.value.dates.map(String) : [])
const rangeStartDate = computed(() => {
  const dates = netValueDates.value
  const days = activeRangeOption.value.days
  if (!dates.length || !days) return ''
  const lastDate = parseLooseDate(dates[dates.length - 1])
  if (!lastDate) return ''
  const startDate = new Date(lastDate)
  startDate.setDate(startDate.getDate() - days)
  return formatDateForInput(startDate)
})
const visibleNetValue = computed<NetValuePayload | null>(() => {
  return sliceNetValuePayload(effectiveNetValue.value, rangeStartDate.value)
})
const visibleNetValueDates = computed(() => Array.isArray(visibleNetValue.value?.dates) ? visibleNetValue.value.dates.map(String) : [])
const visibleDateRangeText = computed(() => {
  const dates = visibleNetValueDates.value.length ? visibleNetValueDates.value : netValueDates.value
  if (!dates.length) return '-'
  return `${dates[0]} ~ ${dates[dates.length - 1]}`
})
const visibleCurveMetrics = computed<CurveMetricSnapshot>(() => computeCurveMetrics(visibleNetValue.value))
const fullCurveMetrics = computed<CurveMetricSnapshot>(() => computeCurveMetrics(effectiveNetValue.value, 1))
const fullMetricSnapshot = computed<MetricSnapshot>(() => ({
  cum_return: fullCurveMetrics.value.cum_return ?? entry.value.cum_return,
  max_drawdown: fullCurveMetrics.value.max_drawdown
    ?? normalizeDrawdownValue(readNumber(metrics.value?.max_drawdown))
    ?? normalizeDrawdownValue(entry.value.max_drawdown),
  ann_return: fullCurveMetrics.value.ann_return ?? readNumber(metrics.value?.ann_return),
  sharpe: fullCurveMetrics.value.sharpe ?? readNumber(metrics.value?.sharpe),
  win_rate: readNumber(metrics.value?.win_rate) ?? entry.value.win_rate,
  total_trades: readNumber(metrics.value?.total_trades) ?? entry.value.trade_count,
  avg_holding_days: readNumber(metrics.value?.avg_holding_days),
}))
const performanceMetricSnapshot = computed<MetricSnapshot>(() => {
  if (activeRange.value === 'all') return fullMetricSnapshot.value
  const curveMetrics = visibleCurveMetrics.value
  return {
    cum_return: curveMetrics.cum_return ?? fullMetricSnapshot.value.cum_return,
    max_drawdown: curveMetrics.max_drawdown ?? fullMetricSnapshot.value.max_drawdown,
    ann_return: curveMetrics.ann_return ?? fullMetricSnapshot.value.ann_return,
    sharpe: curveMetrics.sharpe ?? fullMetricSnapshot.value.sharpe,
    win_rate: readNumber(metrics.value?.win_rate) ?? entry.value.win_rate,
    total_trades: readNumber(metrics.value?.total_trades) ?? entry.value.trade_count,
    avg_holding_days: readNumber(metrics.value?.avg_holding_days),
  }
})
const detailCreatedDate = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  return formatDateText(readString(catalogEntry.created_at) || readString(catalogEntry.create_time) || readString(detail.value?.timestamp) || netValueDates.value[0])
})
const initialCapitalText = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const config = isRecord(detail.value?.config) ? detail.value.config : {}
  const portfolio = isRecord(config.portfolio) ? config.portfolio : {}
  const rawValue = readNumber(catalogEntry.initial_cash)
    ?? readNumber(catalogEntry.initial_capital)
    ?? readNumber(detail.value?.initial_cash)
    ?? readNumber(detail.value?.initial_capital)
    ?? readNumber(portfolio.initial_capital)
  return rawValue == null
    ? '-'
    : rawValue.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
})
const benchmarkLabel = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  return readString(netValue.value?.benchmark_label)
    || readString(netValue.value?.benchmark_name)
    || readString(catalogEntry.benchmark_label)
    || readString(catalogEntry.benchmark)
    || '基准'
})
const benchmarkDisplayText = computed(() => {
  const config = isRecord(detail.value?.config) ? detail.value.config : {}
  const backtest = isRecord(config.backtest) ? config.backtest : {}
  const code = readString(backtest.benchmark_code)
  const label = benchmarkLabel.value
  return code && !label.includes(code) ? `${label} ${code}` : label
})
const strategyPortfolioText = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  return readString(catalogEntry.portfolio_label)
    || readString(catalogEntry.position_text)
    || '-'
})
const strategyFrequencyText = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const configured = readString(catalogEntry.timeframe)
    || readString(catalogEntry.frequency)
    || readString(catalogEntry.rebalance_frequency)
  if (configured) return configured
  return netValueDates.value.length ? '日频' : '-'
})
const strategyDescription = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const buyLogic = readString(catalogEntry.buy_logic)
  const buyOverview = buyLogic.split(/；(?:源码阈值|具体阈值|完整条件)[:：]?/)[0].trim()
  const sellLogic = readString(catalogEntry.sell_logic)
  const sellOverview = sellLogic.split(/；(?:源码阈值|具体阈值|完整条件)[:：]?/)[0].trim()
  if (buyOverview && sellOverview) return `${buyOverview}。退出上，${sellOverview.replace(/[。；]+$/, '')}。`
  return buyOverview
    || readString(catalogEntry.summary).split(/；(?:卖出条件|仓位|风格)[:：]/)[0].replace(/^买入条件[:：]/, '').trim()
    || '当前策略尚未提供交易概览。'
})
const strategyCacheLabel = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const status = readString(catalogEntry.cache_status).toLowerCase()
  if (status === 'valid') return '缓存有效'
  if (status === 'stale') return '缓存待更新'
  return entry.value.status_label || '缓存状态未知'
})
const headlineMetricCards = computed<DashboardMetricCard[]>(() => {
  const snapshot = fullMetricSnapshot.value

  return [
    {
      key: 'cum_return',
      label: '累计收益',
      value: formatPercent(snapshot.cum_return),
      valueClass: metricTrendClass(snapshot.cum_return),
      note: `最终净值 ${formatPlainNumber(entry.value.final_net_value, 4)}`,
      accent: 'return',
      tone: buildReturnTone(snapshot.cum_return),
      progress: scaleMetricProgress(snapshot.cum_return, -0.1, 0.5),
    },
    {
      key: 'max_drawdown',
      label: '最大回撤',
      value: formatDrawdown(snapshot.max_drawdown),
      valueClass: 'metric-down',
      note: buildDrawdownMetricNote(),
      accent: 'risk',
      tone: buildDrawdownTone(snapshot.max_drawdown),
      progress: scaleMetricProgress(Math.abs(readNumber(snapshot.max_drawdown) ?? 0), 0.35, 0.05),
    },
    {
      key: 'ann_return',
      label: '年化收益',
      value: formatPercent(snapshot.ann_return),
      valueClass: metricTrendClass(snapshot.ann_return),
      note: buildReturnMetricNote(),
      accent: 'return',
      tone: buildReturnTone(snapshot.ann_return),
      progress: scaleMetricProgress(snapshot.ann_return, -0.1, 0.5),
    },
    {
      key: 'sharpe',
      label: '夏普比率',
      value: formatPlainNumber(snapshot.sharpe, 2),
      valueClass: metricQualityClass(snapshot.sharpe, 1.5, 0.5),
      note: buildSharpeMetricNote(),
      accent: 'quality',
      tone: buildSharpeTone(snapshot.sharpe),
      progress: scaleMetricProgress(snapshot.sharpe, 0, 2.5),
    },
    {
      key: 'win_rate',
      label: '胜率（全周期）',
      value: formatPercent(snapshot.win_rate),
      valueClass: metricQualityClass(snapshot.win_rate, 0.55, 0.45),
      note: buildWinRateMetricNote(),
      accent: 'quality',
      tone: buildWinRateTone(snapshot.win_rate),
      progress: scaleMetricProgress(snapshot.win_rate, 0.35, 0.7),
    },
    {
      key: 'total_trades',
      label: '交易次数（全周期）',
      value: formatInteger(snapshot.total_trades),
      valueClass: '',
      note: `成交样本 ${formatInteger(snapshot.total_trades)} 笔`,
      accent: 'trade',
      tone: buildSampleTone(snapshot.total_trades),
      progress: scaleMetricProgress(snapshot.total_trades, 0, 300),
    },
  ]
})
const strategyReportUrl = computed(() => libraryReportUrl(props.name))
const strategyLogicItems = computed<StrategyLogicItem[]>(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const description = isRecord(catalogEntry.strategy_description) ? catalogEntry.strategy_description : {}
  const semantics = isRecord(catalogEntry.strategy_semantics) ? catalogEntry.strategy_semantics : {}
  const riskControl = isRecord(catalogEntry.risk_control) ? catalogEntry.risk_control : {}
  const executionRules = resolveExecutionRules(detail.value)
  const buyRules = readStringList(executionRules.buy).map(humanizeRuleText)
  const sellRules = readStringList(executionRules.sell).map(humanizeRuleText)
  const timingRules = readStringList(executionRules.timing).map(translateTimingRule)
  const executionRiskRules = readStringList(executionRules.risk).map(humanizeRuleText)
  const rankingRules = readStringList(executionRules.ranking).map(humanizeRuleText)
  const universeRules = readStringList(executionRules.universe).map(humanizeRuleText)
  const dataRules = readStringList(executionRules.data).map(humanizeRuleText)
  const dependencyRules = readStringList(executionRules.dependencies).map(humanizeRuleText)
  const diagnosticRules = readStringList(executionRules.diagnostics).map(humanizeRuleText)
  const conditionTree = isRecord(executionRules.condition_tree) ? executionRules.condition_tree : {}
  const readConditions = (key: string, fallback: unknown): StrategyConditionNode[] => (
    readConditionNodes(conditionTree[key] ?? fallback)
      .map(collapseConditionNode)
      .map(humanizeConditionTree)
  )
  const buyConditionTree = readConditions('buy', executionRules.buy)
  const sellConditionTree = readConditions('sell', executionRules.sell)
  const timingConditionTree = readConditions('timing', executionRules.timing)
  const riskConditionTree = readConditions('risk', executionRules.risk)
  const hasSourceRules = [
    buyRules,
    sellRules,
    timingRules,
    executionRiskRules,
    rankingRules,
    universeRules,
    dataRules,
    dependencyRules,
    diagnosticRules,
  ].some(items => items.length > 0)
  const cacheConfig = isRecord(detail.value?.cache_config) ? detail.value.cache_config : {}
  const staticConfig = isRecord(cacheConfig.static) ? cacheConfig.static : {}
  const runConfig = isRecord(staticConfig.run) ? staticConfig.run : {}
  const executionPolicy = resolveExecutionPolicy(detail.value)
  const buyTimingValue = readString(executionPolicy.buy_timing)
    || readString(executionPolicy.exec_buy_timing)
    || readString(runConfig.exec_buy_timing)
  const sellTimingValue = readString(executionPolicy.sell_timing)
    || readString(executionPolicy.exec_sell_timing)
    || readString(runConfig.exec_sell_timing)
  const positionText = readString(catalogEntry.position_text)
  const holdingPeriod = readString(catalogEntry.holding_period) || readString(semantics.holding_period)
  const buyFallback = readString(catalogEntry.buy_logic)
    || readString(catalogEntry.entry)
    || readString(description.entry)
    || '按策略评分排序后买入符合条件的候选股。'
  const sellFallback = readString(catalogEntry.sell_logic)
    || readString(catalogEntry.exit)
    || readString(description.exit)
    || '出现策略卖出信号后调仓离场。'
  const buyLogic = buyRules.length ? buyRules.join('；') : humanizeRuleText(buyFallback)
  const sellLogic = sellRules.length ? sellRules.join('；') : humanizeRuleText(sellFallback)
  const ruleSource = readString(executionRules.source)
  const sourceStatus = readString(executionRules.source_status)
  const sourceLabel = ruleSource === 'manifest'
    ? '策略随附的完整规则清单'
    : ruleSource === 'static_ast' ? '根据当前策略自动整理的规则' : '策略摘要'
  const sourceNote = hasSourceRules
    ? `来自${sourceLabel}${sourceStatus === 'stale' ? '；规则可能不是当前版本' : ''}`
    : ''
  const buyNote = [
    sourceNote,
  ].filter(Boolean).join(' · ')
  const sellNote = [
    sourceNote,
  ].filter(Boolean).join(' · ')

  const useIndexTiming = readBoolean(catalogEntry.use_index_timing) === true
  const useBoardTiming = readBoolean(catalogEntry.use_board_timing) === true
  const timingPayload = isRecord(netValue.value?.timing) ? netValue.value.timing : {}
  const timingClauses = extractTimingConditions([
    buyLogic,
    readString(semantics.core_signal),
  ])
  const timingScope = [
    useIndexTiming ? `指数（${benchmarkDisplayText.value}）` : '',
    useBoardTiming ? '板块指数' : '',
  ].filter(Boolean).join(' + ')
  const timingDisabledByRule = timingRules.some(item => /未启用|false|disabled/i.test(item))
  const timingEnabled = !timingDisabledByRule && (
    timingRules.length > 0
    || useIndexTiming
    || useBoardTiming
    || readBoolean(timingPayload.enabled) === true
  )
  const timingValue = timingEnabled
    ? `${timingScope || '市场'}择时开启：${timingRules.join('；') || timingClauses[0] || '仅在择时许可通过的交易日允许新增仓位'}；择时不通过时暂停买入。`
    : timingRules.length
      ? timingRules.join('；')
      : '未启用独立指数/板块择时：仅当个股买入条件与组合筛选同时通过时新增仓位。'
  const timingSummary = isRecord(timingPayload.summary) ? timingPayload.summary : {}
  const timingStats = [
    readNumber(timingSummary.ok_days) != null ? `允许开仓 ${formatInteger(timingSummary.ok_days)} 天` : '',
    readNumber(timingSummary.blocked_days) != null ? `禁止开仓 ${formatInteger(timingSummary.blocked_days)} 天` : '',
  ].filter(Boolean).join('，')
  const executionNote = [
    `执行时点：买入${formatExecutionTiming(buyTimingValue, 'buy')}；卖出${formatExecutionTiming(sellTimingValue, 'sell')}。`,
    timingStats ? `回测统计：${timingStats}。` : '',
    timingRules.length ? sourceNote : '',
  ].filter(Boolean).join(' · ')

  const enableNv = readBoolean(riskControl.enable_nv) === true
  const enableDd = readBoolean(riskControl.enable_dd) === true
  const riskParts: string[] = []
  if (enableNv) {
    const warn = formatPercent(riskControl.nv_warn)
    const danger = formatPercent(riskControl.nv_danger)
    const clear = formatPercent(riskControl.nv_clear)
    riskParts.push(`净值风控：净值≤${warn}预警，≤${danger}危险，≤${clear}清仓/禁止开仓`)
  }
  if (enableDd) {
    const warn = formatPercent(riskControl.warn_dd)
    const danger = formatPercent(riskControl.danger_dd)
    const lock = formatPercent(riskControl.lock_dd)
    riskParts.push(`回撤风控：回撤≤${warn}预警，≤${danger}危险，≤${lock}锁定新增仓位`)
  }
  const riskValue = riskParts.length
    ? riskParts.join('；') + '。'
    : executionRiskRules.length
      ? `价格与组合风控：${executionRiskRules.join('；')}`
    : `未启用组合净值/回撤自动降仓；价格风险与卖出规则联动：${sellLogic}`
  const riskNote = [
    positionText ? `仓位上限：${positionText}` : '',
    holdingPeriod ? `持仓期限：${holdingPeriod}` : '',
    enableNv || enableDd ? '触发事件会在成交账单中标记为风控调仓' : '实际风控/调仓事件可在成交账单核对',
  ].filter(Boolean).join(' · ')

  return [
    {
      key: 'buy',
      label: '买入条件',
      rules: buyConditionTree.length ? buyConditionTree : buyRules.length ? conditionLeaves(buyRules) : conditionLeaves([buyFallback]),
      value: buyLogic,
      note: buyNote,
    },
    {
      key: 'sell',
      label: '卖出条件',
      rules: sellConditionTree.length ? sellConditionTree : sellRules.length ? conditionLeaves(sellRules) : conditionLeaves([sellFallback]),
      value: sellLogic,
      note: sellNote,
    },
    {
      key: 'timing',
      label: '择时条件',
      rules: timingConditionTree.length ? timingConditionTree : timingRules.length ? conditionLeaves(timingRules) : conditionLeaves([timingValue]),
      value: timingValue,
      note: executionNote,
    },
    {
      key: 'risk',
      label: '风控条件',
      rules: riskConditionTree.length
        ? riskConditionTree
        : executionRiskRules.length
          ? conditionLeaves(executionRiskRules)
        : riskParts.length
          ? conditionLeaves(riskParts)
          : conditionLeaves([riskValue]),
      value: riskValue,
      note: riskNote || '组合仓位按策略配置执行。',
    },
  ]
})

const strategyTradeWorkflow = computed<StrategyTradeWorkflow>(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const semantics = isRecord(catalogEntry.strategy_semantics) ? catalogEntry.strategy_semantics : {}
  const executionRules = resolveExecutionRules(detail.value)
  const buyRules = readStringList(executionRules.buy).map(humanizeRuleText)
  const sellRules = readStringList(executionRules.sell).map(humanizeRuleText)
  const buyTree = strategyLogicItems.value.find(item => item.key === 'buy')?.rules || []
  const sellTree = strategyLogicItems.value.find(item => item.key === 'sell')?.rules || []
  const timingItem = strategyLogicItems.value.find(item => item.key === 'timing')
  const riskItem = strategyLogicItems.value.find(item => item.key === 'risk')
  const universeRules = readStringList(executionRules.universe).map(humanizeRuleText)
  const rankingRules = readStringList(executionRules.ranking).map(humanizeRuleText)
  const positionText = readString(catalogEntry.position_text)
  const holdingPeriod = readString(catalogEntry.holding_period) || readString(semantics.holding_period)
  const executionPolicy = resolveExecutionPolicy(detail.value)
  const config = isRecord(detail.value?.config) ? detail.value.config : {}
  const runConfig = isRecord(config.run) ? config.run : {}
  const portfolioConfig = isRecord(config.portfolio) ? config.portfolio : {}
  const costConfig = isRecord(config.transaction_cost) ? config.transaction_cost : {}
  const tradeConstraints = isRecord(config.trade_constraints) ? config.trade_constraints : {}
  const signalAvailableAt = (
    readString(executionPolicy.signal_available_at)
    || readString(runConfig.signal_available_at)
  ).toLowerCase()
  const buyTiming = formatExecutionTiming(
    readString(executionPolicy.buy_timing) || readString(executionPolicy.exec_buy_timing),
    'buy',
  )
  const sellTiming = formatExecutionTiming(
    readString(executionPolicy.sell_timing) || readString(executionPolicy.exec_sell_timing),
    'sell',
  )
  const signalTiming = signalAvailableAt === 'after_close'
    ? '收盘后计算信号'
    : signalAvailableAt
      ? `信号可用时间：${humanizeRuleText(signalAvailableAt)}`
      : '信号计算时点未在回测记录中提供'

  const buyItems = uniqueNonEmpty([
    buyRules.length || buyTree.length ? '按下方“完整条件与阈值”逐项检查买入信号' : '当前规则清单未提供详细买入阈值',
    buyTree.some(node => node.operator === 'or' || node.children?.some(child => child.operator === 'or'))
      ? '存在多套入场路径，满足其中任意一套即可进入候选'
      : '买入条件同时成立后进入候选',
  ])
  const rankingItems = uniqueNonEmpty([
    universeRules.length ? `股票池：${universeRules.join('；')}` : '',
    rankingRules.length ? `排序：${rankingRules.join('；')}` : '',
    positionText && positionText !== '-' ? `组合仓位：${describePositionText(positionText)}（按策略配置分配）` : '',
    holdingPeriod ? `预期持仓期限：${holdingPeriod}` : '',
  ])
  const executionAssumptions = uniqueNonEmpty([
    readBoolean(executionPolicy.shift_t1_sell) === true || readBoolean(runConfig.exec_shift_t1) === true
      ? '卖出遵守 T+1：当日买入的股票不能当日卖出'
      : '',
    readBoolean(tradeConstraints.enable_limit) === true
      ? `考虑涨跌停不可成交；阈值约为涨停 ${formatPercent(tradeConstraints.limit_up_pct)}、跌停 ${formatPercent(tradeConstraints.limit_down_pct)}`
      : '',
    readBoolean(costConfig.enable) === true
      ? `交易成本：佣金 ${formatPercent(costConfig.commission_rate)}（最低 ${formatMoney(costConfig.min_commission)}），卖出印花税 ${formatPercent(costConfig.stamp_duty_rate)}，滑点 ${formatPlainNumber(costConfig.slippage_bps, 1)} 个基点`
      : '',
    readNumber(portfolioConfig.max_single_position_pct) != null
      ? `单只股票上限 ${formatPercent(portfolioConfig.max_single_position_pct)}`
      : '',
    readNumber(portfolioConfig.cash_buffer_pct) != null
      ? `现金预留 ${formatPercent(portfolioConfig.cash_buffer_pct)}`
      : '',
    readNumber(portfolioConfig.lot_size) != null
      ? `按 ${formatInteger(portfolioConfig.lot_size)} 股整数手成交`
      : '',
  ])

  const rawExitRules = uniqueNonEmpty([...sellRules, ...sellTree.flatMap(conditionNodeTexts)])
  const exitGroupsByKey = new Map<StrategyExitKey, string[]>()
  for (const rawRule of rawExitRules.length ? rawExitRules : ['卖出条件未在规则文件中提供，请以成交账单为准']) {
    for (const piece of splitExitRule(rawRule)) {
      const key = classifyExitRule(piece)
      exitGroupsByKey.set(key, [...(exitGroupsByKey.get(key) || []), piece])
    }
  }
  const exitOrder: StrategyExitKey[] = ['profit', 'stop', 'expiry', 'signal', 'other']
  const exitGroups = exitOrder
    .map(key => ({
      key,
      label: ruleGroupLabel(key),
      tone: ruleGroupTone(key),
      items: uniqueNonEmpty(exitGroupsByKey.get(key) || []),
    }))
    .filter(group => group.items.length)

  const sellOperator = sellTree[0]?.operator
  const priorityNote = sellOperator === 'and'
    ? '卖出条件以“同时满足”为准：同组条件全部成立才触发退出。'
    : sellOperator === 'or' || rawExitRules.some(rule => /或/.test(rule))
      ? '卖出条件以“任一满足即退出”为准；同日多个条件同时触发时，以实际成交账单记录为准。'
      : '条件之间的“同时满足 / 任一满足”以完整条件树为准；实际成交结果以订单流水为准。'

  const steps: StrategyWorkflowStep[] = [
    { key: 'observe', number: 1, label: '观察信号', title: '先确认数据和市场许可', items: [signalTiming, timingItem?.value || '先通过市场择时，再继续筛选个股。'] },
    { key: 'buy', number: 2, label: '形成买入候选', title: '个股条件按“同时 / 任一”关系判断', items: buyItems },
    { key: 'rank', number: 3, label: '排序与分配', title: '候选通过后再决定买哪些、买多少', items: rankingItems.length ? rankingItems : ['排序与组合容量未在当前规则文件中提供。'] },
    { key: 'execute', number: 4, label: '执行订单', title: '按回测成交口径落单', items: [`买入：${buyTiming}`, `卖出：${sellTiming}`, ...executionAssumptions, riskItem?.note || '实际成交以订单流水为准。'] },
    { key: 'exit', number: 5, label: '持仓与退出', title: '触发退出条件后检查成交', items: [priorityNote] },
  ]

  return { steps, exitGroups, priorityNote }
})

const strategyIndicators = computed<StrategyIndicatorDefinition[]>(() => {
  const executionRules = resolveExecutionRules(detail.value)
  return readStrategyIndicators(executionRules.indicators)
})

const executionConstraintGroups = computed<StrategyRuleGroup[]>(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const description = isRecord(catalogEntry.strategy_description) ? catalogEntry.strategy_description : {}
  const semantics = isRecord(catalogEntry.strategy_semantics) ? catalogEntry.strategy_semantics : {}
  const executionRules = resolveExecutionRules(detail.value)
  const universeRules = readStringList(executionRules.universe).map(humanizeRuleText)
  const rankingRules = readStringList(executionRules.ranking).map(humanizeRuleText)
  const dataRules = readStringList(executionRules.data).map(humanizeRuleText)
  const dependencyRules = readStringList(executionRules.dependencies).map(humanizeRuleText)
  const diagnosticRules = readStringList(executionRules.diagnostics).map(humanizeRuleText)
  const positionText = readString(catalogEntry.position_text)
  const holdingPeriod = readString(catalogEntry.holding_period) || readString(semantics.holding_period)
  const universe = readString(catalogEntry.market) || readString(semantics.market) || '策略股票池'
  const ranking = readString(catalogEntry.ranking) || readString(description.ranking)
  const cacheConfig = isRecord(detail.value?.cache_config) ? detail.value.cache_config : {}
  const staticConfig = isRecord(cacheConfig.static) ? cacheConfig.static : {}
  const runConfig = isRecord(staticConfig.run) ? staticConfig.run : {}
  const executionPolicy = resolveExecutionPolicy(detail.value)
  const buyTimingValue = readString(executionPolicy.buy_timing)
    || readString(executionPolicy.exec_buy_timing)
    || readString(runConfig.exec_buy_timing)
  const sellTimingValue = readString(executionPolicy.sell_timing)
    || readString(executionPolicy.exec_sell_timing)
    || readString(runConfig.exec_sell_timing)
  const timingRules = readStringList(executionRules.timing).map(translateTimingRule)
  const groups: StrategyRuleGroup[] = []

  const addGroup = (key: string, label: string, items: string[]) => {
    const normalized = items.map(item => item.trim()).filter(Boolean)
    if (normalized.length) groups.push({ key, label, items: normalized })
  }

  addGroup('universe', '股票池', universeRules.length ? universeRules : [universe])
  addGroup('ranking', '候选排序', rankingRules.length ? rankingRules : ranking ? [ranking] : [])
  addGroup('portfolio', '组合与执行', [
    positionText ? `组合约束：${positionText}` : '',
    holdingPeriod ? `持仓期限：${holdingPeriod}` : '',
    rankingRules.length || ranking ? '卖出后按同一排序规则补位' : '',
    `执行时点：买入${formatExecutionTiming(buyTimingValue, 'buy')}；卖出${formatExecutionTiming(sellTimingValue, 'sell')}`,
  ])
  addGroup('timing', '择时开关', timingRules.length
    ? timingRules
    : ['未启用独立指数/板块择时：仅当个股买入条件与组合筛选同时通过时新增仓位。'])
  addGroup('data', '所需行情数据', dataRules)
  addGroup('dependencies', '计算说明', dependencyRules)
  addGroup('diagnostics', '需注意', diagnosticRules)
  return groups
})

const strategyRuleProvenance = computed<StrategyRuleProvenance>(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const executionRules = resolveExecutionRules(detail.value)
  const source = readString(executionRules.source)
  const status = readString(executionRules.source_status) || (source ? 'unverified' : 'fallback')
  const statusLabels: Record<string, string> = {
    verified: '规则与当前策略版本一致',
    stale: '规则可能不是当前策略版本',
    unverified: '规则版本尚未自动核对',
    unavailable: '暂时无法核对规则版本',
    fallback: '仅有策略摘要，未提供完整规则清单',
  }
  const label = source === 'manifest'
    ? '策略随附的完整规则清单'
    : source === 'static_ast' ? '根据当前策略自动整理' : '策略摘要'
  return {
    label,
    status,
    statusLabel: statusLabels[status] || status,
    sourceFile: readString(executionRules.source_file) || readString(catalogEntry.source_file) || '-',
    sourceSha256: readString(executionRules.source_sha256) || readString(catalogEntry.source_sha256) || '',
  }
})

const researchScore = computed(() => analysis.value?.score ?? null)
const researchScoreClass = computed(() => {
  const score = readNumber(researchScore.value?.value)
  if (score == null) return ''
  if (score >= 65) return 'metric-up'
  if (score < 50) return 'metric-down'
  return ''
})
const researchConclusion = computed(() => {
  const cumulativeReturn = readNumber(fullMetricSnapshot.value.cum_return)
  const maxDrawdownValue = readNumber(fullMetricSnapshot.value.max_drawdown)
  if (cumulativeReturn == null) return '数据不足 · 待评估'
  if (maxDrawdownValue == null) {
    return cumulativeReturn > 0 ? '正收益 · 风险待评估' : '收益承压 · 风险待评估'
  }
  const maxDrawdown = Math.abs(maxDrawdownValue)
  const highReturn = cumulativeReturn != null && cumulativeReturn >= 0.5
  const elevatedRisk = maxDrawdown >= 0.25
  if (highReturn && elevatedRisk) return '高收益 · 高波动'
  if (highReturn) return '高收益 · 风险可控'
  if (cumulativeReturn != null && cumulativeReturn > 0 && elevatedRisk) return '正收益 · 回撤偏高'
  if (cumulativeReturn != null && cumulativeReturn > 0) return '正收益 · 表现稳健'
  return '收益承压 · 需要复核'
})
const researchConclusionTone = computed(() => {
  const cumulativeReturn = readNumber(fullMetricSnapshot.value.cum_return)
  const maxDrawdown = Math.abs(readNumber(fullMetricSnapshot.value.max_drawdown) ?? 0)
  if (cumulativeReturn == null) return 'is-neutral'
  if (cumulativeReturn <= 0) return 'is-negative'
  if (maxDrawdown >= 0.25) return 'is-caution'
  return 'is-positive'
})
const researchConclusionNote = computed(() => {
  const grade = readString(researchScore.value?.grade) || '-'
  const score = readNumber(researchScore.value?.value)
  return `评级 ${grade} · 研究评分 ${score == null ? '-' : score.toFixed(1)}`
})
const researchFactCards = computed(() => {
  const quality = analysis.value?.sample_quality ?? {}
  const profile = analysis.value?.return_profile ?? {}
  return [
    { label: '持仓覆盖率', value: formatPercent(quality.holding_coverage) },
    { label: '正收益交易日', value: formatPercent(profile.positive_day_ratio) },
    { label: '交易次数', value: formatInteger(fullMetricSnapshot.value.total_trades) },
    { label: '平均持仓', value: `${formatPlainNumber(fullMetricSnapshot.value.avg_holding_days, 2)} 天` },
  ]
})
const researchDiagnostics = computed(() => analysis.value?.diagnostics ?? [])
const researchWarnings = computed(() => analysis.value?.sample_quality?.warnings ?? [])
const displayResearchDiagnostics = computed(() => {
  const rows = [...researchDiagnostics.value]
  const hasVolatilityWarning = rows.some(item => item.code === 'high_volatility' || String(item.label || '').includes('波动'))
  const annualizedVolatility = fullCurveMetrics.value.ann_volatility
  if (!hasVolatilityWarning && annualizedVolatility != null && annualizedVolatility >= 0.45) {
    rows.push({
      code: 'derived_high_volatility',
      label: '年化波动率偏高',
      detail: `全周期年化波动率为 ${formatPercent(annualizedVolatility)}。`,
      severity: 'warning',
    })
  }
  return rows
})
const performanceMetricCells = computed<PerformanceMetricCell[]>(() => [
  {
    label: '卡玛比率',
    value: formatPlainNumber(metrics.value?.calmar, 2),
    note: '全周期年化收益 / 最大回撤',
    valueClass: metricQualityClass(metrics.value?.calmar, 1.5, 0.5),
  },
  {
    label: '索提诺比率',
    value: formatPlainNumber(readNumber(metrics.value?.sortino) ?? fullCurveMetrics.value.sortino, 2),
    note: '全周期下行风险调整收益',
    valueClass: metricQualityClass(readNumber(metrics.value?.sortino) ?? fullCurveMetrics.value.sortino, 1.5, 0.5),
  },
  {
    label: '信息比率',
    value: formatPlainNumber(readNumber(metrics.value?.information_ratio) ?? fullCurveMetrics.value.information_ratio, 2),
    note: `全周期相对 ${benchmarkLabel.value}`,
    valueClass: metricQualityClass(readNumber(metrics.value?.information_ratio) ?? fullCurveMetrics.value.information_ratio, 0.8, 0),
  },
  {
    label: '回撤修复期',
    value: metrics.value?.max_dd_recovery_days == null ? '-' : `${formatInteger(metrics.value.max_dd_recovery_days)} 天`,
    note: readString(metrics.value?.max_dd_recovery_date) || '未记录恢复日期',
  },
  {
    label: '盈亏比',
    value: formatPlainNumber(metrics.value?.profit_loss_ratio, 2),
    note: '全周期盈利交易 / 亏损交易',
    valueClass: metricQualityClass(metrics.value?.profit_loss_ratio, 1.5, 1),
  },
  {
    label: '平均持仓',
    value: `${formatPlainNumber(fullMetricSnapshot.value.avg_holding_days, 2)} 天`,
    note: `全周期 ${formatInteger(fullMetricSnapshot.value.total_trades)} 笔交易`,
  },
])
const performanceIntervalMetrics = computed<PerformanceMetricCell[]>(() => [
  {
    label: '区间收益',
    value: formatPercent(performanceMetricSnapshot.value.cum_return),
    note: visibleDateRangeText.value,
    valueClass: metricTrendClass(performanceMetricSnapshot.value.cum_return),
  },
  {
    label: '年化收益',
    value: formatPercent(performanceMetricSnapshot.value.ann_return),
    note: activeRangeOption.value.label,
    valueClass: metricTrendClass(performanceMetricSnapshot.value.ann_return),
  },
  {
    label: '最大回撤',
    value: formatDrawdown(performanceMetricSnapshot.value.max_drawdown),
    note: '区间峰谷回撤',
    valueClass: 'metric-down',
  },
  {
    label: '年化波动',
    value: formatPercent(visibleCurveMetrics.value.ann_volatility),
    note: '由区间日收益推导',
  },
  {
    label: '夏普比率',
    value: formatPlainNumber(performanceMetricSnapshot.value.sharpe, 2),
    note: buildSharpeMetricNote(performanceMetricSnapshot.value.sharpe),
    valueClass: metricQualityClass(performanceMetricSnapshot.value.sharpe, 1.5, 0.5),
  },
  {
    label: '净值点',
    value: formatInteger(visibleNetValueDates.value.length),
    note: '当前区间有效样本',
  },
])
const researchYearlyRows = computed<TableRow[]>(() => {
  const dates = Array.isArray(effectiveNetValue.value?.dates) ? effectiveNetValue.value.dates.map(String) : []
  const values = Array.isArray(effectiveNetValue.value?.net_value) ? effectiveNetValue.value.net_value.map(Number) : []
  const usableCount = Math.min(dates.length, values.length)
  if (!usableCount) {
    return (analysis.value?.period_stats?.yearly ?? []).map(row => ({
      period: row.period,
      return: formatPercent(row.return),
      max_drawdown: formatDrawdown(row.max_drawdown),
      day_count: formatInteger(row.day_count),
      positive_days: formatInteger(row.positive_days),
      negative_days: formatInteger(row.negative_days),
    }))
  }

  const yearIndices = new Map<string, number[]>()
  for (let index = 0; index < usableCount; index += 1) {
    if (!Number.isFinite(values[index]) || values[index] <= 0) continue
    const dateKey = normalizeDateKey(dates[index])
    const year = dateKey.slice(0, 4)
    if (!/^\d{4}$/.test(year)) continue
    const indices = yearIndices.get(year) ?? []
    indices.push(index)
    yearIndices.set(year, indices)
  }

  let previousValue = 1
  return Array.from(yearIndices.entries())
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([year, indices]) => {
      const baseline = previousValue
      let peak = baseline
      let prior = baseline
      let maxDrawdown = 0
      let positiveDays = 0
      let negativeDays = 0

      for (const index of indices) {
        const value = values[index]
        if (value > prior) positiveDays += 1
        else if (value < prior) negativeDays += 1
        peak = Math.max(peak, value)
        if (peak > 0) maxDrawdown = Math.max(maxDrawdown, 1 - value / peak)
        prior = value
      }

      const lastValue = values[indices[indices.length - 1]]
      const yearlyReturn = baseline > 0 ? lastValue / baseline - 1 : null
      previousValue = lastValue
      return {
        period: year,
        return: formatPercent(yearlyReturn),
        max_drawdown: formatDrawdown(maxDrawdown),
        day_count: formatInteger(indices.length),
        positive_days: formatInteger(positiveDays),
        negative_days: formatInteger(negativeDays),
      }
    })
})
const scoreComponentRows = computed<TableRow[]>(() => {
  const components = analysis.value?.score?.components ?? {}
  const weights = analysis.value?.score?.weights ?? {}
  const labels: Record<string, string> = {
    return_quality: '收益能力',
    risk_control: '回撤控制',
    stability: '稳定性',
    trade_quality: '交易质量',
    sample_quality: '样本质量',
    regime_robustness: '市场状态稳健性',
  }
  return Object.entries(labels).map(([key, label]) => ({
    component: label,
    score: formatPlainNumber(components[key as keyof typeof components], 1),
    weight: formatPercent(weights[key as keyof typeof weights]),
  }))
})
const marketStateRows = computed<TableRow[]>(() => {
  const rows = analysis.value?.market_state?.states?.trend ?? []
  return rows.map(row => ({
    label: row.label,
    day_count: formatInteger(row.day_count),
    return: formatPercent(row.return),
    benchmark_return: formatPercent(row.benchmark_return),
    excess_return: formatPercent(row.excess_return),
    max_drawdown: formatDrawdown(row.max_drawdown),
    positive_day_ratio: formatPercent(row.positive_day_ratio),
  }))
})
const marketStateBars = computed(() => {
  const rows = analysis.value?.market_state?.states?.trend ?? []
  const totalDays = rows.reduce((sum, row) => sum + Math.max(0, readNumber(row.day_count) ?? 0), 0)
  return rows.map((row, index) => {
    const dayCount = Math.max(0, readNumber(row.day_count) ?? 0)
    return {
      label: row.label || `状态 ${index + 1}`,
      percentage: totalDays > 0 ? (dayCount / totalDays) * 100 : 0,
      tone: ['bull', 'range', 'bear'][index] || 'range',
      dayCount,
      returnValue: readNumber(row.return),
      returnText: formatPercent(row.return),
      excessReturnText: formatPercent(row.excess_return),
      maxDrawdownText: formatDrawdown(row.max_drawdown),
    }
  })
})
const showcaseHoldingTargetDate = computed(() => {
  const target = normalizeDateKey(showcaseFocusDate.value)
  if (!target || !holdingsDates.value.length) return ''
  const datedHoldings = holdingsDates.value
    .map(date => ({ date, normalized: normalizeDateKey(date) }))
    .filter(item => item.normalized)
  return [...datedHoldings].reverse().find(item => item.normalized <= target)?.date
    || datedHoldings[0]?.date
    || ''
})
const canOpenShowcaseHolding = computed(() => Boolean(showcaseHoldingTargetDate.value))
const reviewMetricCards = computed(() => {
  const overview = review.value?.overview ?? {}
  return [
    { label: '覆盖交易日', value: formatInteger(overview.holding_date_count), valueClass: '' },
    { label: '涉及股票', value: formatInteger(overview.unique_stock_count), valueClass: '' },
    { label: '平均持仓数', value: formatPlainNumber(overview.avg_holding_count, 2), valueClass: '' },
    { label: '平均仓位', value: formatPercent(overview.avg_position_ratio), valueClass: '' },
    { label: '风控事件', value: formatInteger(overview.risk_event_count), valueClass: readNumber(overview.risk_event_count) ? 'metric-down' : '' },
    { label: '仓位变更', value: formatInteger(overview.position_change_count), valueClass: '' },
  ]
})
const reviewStockRows = computed<TableRow[]>(() => {
  const rows = review.value?.stocks ?? []
  return rows.slice(0, 30).map(row => ({
    stock: buildHoldingStockText(row.code, row.name, row.latest_unrealized_pnl),
    holding_days: formatInteger(row.holding_days),
    date_range: [row.first_date, row.last_date].filter(Boolean).join(' ~ ') || '-',
    latest_holding_value: formatMoney(row.latest_holding_value),
    max_holding_value: formatMoney(row.max_holding_value),
    latest_unrealized_pnl: formatSignedMoney(row.latest_unrealized_pnl),
    realized_return_sum: formatPercent(row.realized_return_sum),
    avg_position_ratio: formatPercent(row.avg_position_ratio),
    trade_count: formatInteger(row.trade_count),
  }))
})
const scoreDetailsSummary = computed(() => {
  const validRows = scoreComponentRows.value.filter(row => row.score !== '-')
  return validRows.length ? `缓存全周期 · ${validRows.length} 个评分维度` : '缓存全周期 · 暂无评分拆解'
})
const marketStateSummary = computed(() => {
  const labels = marketStateRows.value
    .map(row => String(row.label || '').trim())
    .filter(Boolean)
  return labels.length ? `缓存全周期 · ${labels.join('/')} ${labels.length} 类` : '缓存全周期 · 暂无市场状态切片'
})
const yearlyPerformanceSummary = computed(() => {
  return researchYearlyRows.value.length ? `实际数据全周期 · ${researchYearlyRows.value.length} 个年度表现` : '实际数据全周期 · 暂无年度表现'
})
const returnHeatmapSummary = computed(() => {
  const points = visibleNetValueDates.value.length
  const rangeLabel = activeRange.value === 'all' ? '全周期' : activeRangeOption.value.label
  return points ? `${rangeLabel} · 基于 ${points} 个净值点聚合` : `${rangeLabel} · 等待净值数据`
})
const holdingsHeatmapSummary = computed(() => {
  return holdingsDates.value.length ? `${holdingsDates.value.length} 个交易日仓位` : '暂无持仓缓存'
})
const reviewStocksSummary = computed(() => {
  const total = review.value?.stocks?.length ?? 0
  if (!total) return '股票复盘：暂无数据'
  return `股票复盘：展示 Top ${reviewStockRows.value.length} / ${total}`
})
const focusDateIndex = computed(() => holdingsDates.value.indexOf(focusDate.value))
const canShiftBackward = computed(() => focusDateIndex.value > 0)
const canShiftForward = computed(() => focusDateIndex.value >= 0 && focusDateIndex.value < holdingsDates.value.length - 1)
const dailyTradeRows = computed<TableRow[]>(() => {
  const records = Array.isArray(trades.value?.execution_records) ? trades.value.execution_records : []
  if (!focusDate.value) return []
  const targetDate = normalizeDateKey(focusDate.value)
  return records.filter(record => normalizeDateKey(record['日期']) === targetDate)
})
const dailyTradeSummary = computed(() => buildDailyTradeSummary(dailyTradeRows.value))
const dailyTradeColumns = computed<TableColumn[]>(() => {
  const rawColumns = Array.isArray(trades.value?.execution_columns) ? trades.value.execution_columns : []
  if (rawColumns.length) return rawColumns.map(column => ({ key: column, label: column }))
  const sample = dailyTradeRows.value[0]
  return sample ? Object.keys(sample).map(column => ({ key: column, label: column })) : []
})
const dailyTradeCards = computed(() => {
  const summary = dailyTradeSummary.value
  return [
    { label: '记录数', value: `${summary.recordCount} 条`, valueClass: '' },
    { label: '买入记录', value: `${summary.buyCount} 条`, valueClass: '' },
    { label: '卖出记录', value: `${summary.sellCount} 条`, valueClass: '' },
    { label: '风控/调仓', value: `${summary.riskCount} 条`, valueClass: summary.riskCount > 0 ? 'metric-down' : '' },
    { label: '净资金变动', value: formatSignedMoney(summary.netCashDelta), valueClass: metricTrendClass(summary.netCashDelta) },
    { label: '手续费+印花税', value: formatMoney(summary.totalCost), valueClass: '' },
  ]
})
const latestSignalData = computed(() => {
  const records = Array.isArray(trades.value?.records) ? trades.value.records : []
  const emptySignal: LatestSignalSummary = {
    date: '',
    items: [],
  }
  if (!records.length) {
    return {
      missingCode: false,
      buy: emptySignal,
      sell: emptySignal,
    }
  }

  const columns = resolveTradeColumns(records, Array.isArray(trades.value?.columns) ? trades.value.columns : [])
  if (!columns.code) {
    return {
      missingCode: true,
      buy: emptySignal,
      sell: emptySignal,
    }
  }

  return {
    missingCode: false,
    buy: columns.buyDate ? collectLatestSignal(records, columns.buyDate, columns.code, columns.name) : emptySignal,
    sell: columns.sellDate ? collectLatestSignal(records, columns.sellDate, columns.code, columns.name) : emptySignal,
  }
})
const latestSignalCards = computed(() => {
  return [
    {
      label: '最近买入信号',
      kind: 'buy' as const,
      emptyText: '暂无最近买入信号。',
      signal: latestSignalData.value.buy,
    },
    {
      label: '最近卖出信号',
      kind: 'sell' as const,
      emptyText: '暂无最近卖出信号。',
      signal: latestSignalData.value.sell,
    },
  ]
})
const holdingsSummaryCards = computed(() => {
  if (holdingsDisplayMode.value === 'simple') {
    return [
      { label: '总资产', value: formatMoney(holdingsSummary.value?.asset), valueClass: '' },
      { label: '今日盈亏', value: formatSignedMoney(holdingsSummary.value?.daily_pnl), valueClass: metricTrendClass(holdingsSummary.value?.daily_pnl) },
      { label: '持仓盈亏', value: formatSignedMoney(holdingsSummary.value?.unrealized_pnl), valueClass: metricTrendClass(holdingsSummary.value?.unrealized_pnl) },
      { label: '今日交易', value: `${dailyTradeSummary.value.recordCount} 笔`, valueClass: '' },
    ]
  }
  return [
    { label: '当日净值', value: formatPlainNumber(holdingsSummary.value?.net_value, 4), valueClass: '' },
    { label: '总资产', value: formatMoney(holdingsSummary.value?.asset), valueClass: '' },
    { label: '现金', value: formatMoney(holdingsSummary.value?.cash), valueClass: '' },
    { label: '持仓市值', value: formatMoney(holdingsSummary.value?.position_value), valueClass: '' },
    { label: '累计盈亏', value: formatSignedMoney(holdingsSummary.value?.cum_pnl), valueClass: metricTrendClass(holdingsSummary.value?.cum_pnl) },
    { label: '当日盈亏', value: formatSignedMoney(holdingsSummary.value?.daily_pnl), valueClass: metricTrendClass(holdingsSummary.value?.daily_pnl) },
    { label: '已实现盈亏', value: formatSignedMoney(holdingsSummary.value?.realized_pnl), valueClass: metricTrendClass(holdingsSummary.value?.realized_pnl) },
    { label: '浮动盈亏', value: formatSignedMoney(holdingsSummary.value?.unrealized_pnl), valueClass: metricTrendClass(holdingsSummary.value?.unrealized_pnl) },
    { label: '当日收益率', value: formatPercent(holdingsSummary.value?.daily_return), valueClass: metricTrendClass(holdingsSummary.value?.daily_return) },
    { label: '持仓数量', value: formatInteger(holdingsSummary.value?.holding_count), valueClass: '' },
  ]
})
const detailViewModeOptions: Array<{ value: DetailViewMode, label: string }> = [
  { value: 'simple', label: '展示' },
  { value: 'advanced', label: '研究' },
]
const isResearchMode = computed(() => detailViewMode.value === 'advanced')

// Convert holdings data for HoldingsHeatmapPanel
const flattenedHoldings = computed(() => {
  if (!effectiveHoldings.value) return null
  const result: Array<{
    trade_date: string
    position_ratio: number
  }> = []

  for (const date of effectiveHoldings.value.dates) {
    const summary = effectiveHoldings.value.summary_by_date?.[date]
    const positionValue = readNumber(summary?.position_value) ?? 0
    const asset = readNumber(summary?.asset) ?? 0
    result.push({
      trade_date: date,
      position_ratio: asset > 0 ? Number((positionValue / asset).toFixed(6)) : 0,
    })
  }

  return result.length > 0 ? result : null
})

// Convert trades data for TradeDistributionPanel
const tradeRecordsForDistribution = computed(() => {
  if (!trades.value?.records) return null

  const columns = resolveTradeColumns(
    trades.value.records,
    Array.isArray(trades.value.columns) ? trades.value.columns : []
  )

  if (!columns.code || !columns.buyDate || !columns.sellDate) return null

  const result: Array<{
    stock_code: string
    stock_name: string
    entry_date: string
    exit_date: string
    holding_days: number
    return_rate: number
  }> = []

  for (const row of trades.value.records) {
    const code = String(row[columns.code] || '').trim()
    const name = columns.name ? String(row[columns.name] || '').trim() : ''
    const buyDate = String(row[columns.buyDate] || '').trim()
    const sellDate = String(row[columns.sellDate] || '').trim()

    if (!code || !buyDate || !sellDate) continue

    // Calculate holding days
    const holdingDaysValue = row['持仓天数'] ?? row['持仓日'] ?? row['holding_days'] ?? row['hold_days']
    const holdingDays = readNumber(holdingDaysValue) ?? inferHoldingDays(buyDate, sellDate)

    // Get return rate
    const returnRateValue = row['收益率'] ?? row['return_rate'] ?? row['盈亏比例'] ?? row['盈亏'] ?? row['return']
    const returnRate = readRateValue(returnRateValue) ?? 0

    result.push({
      stock_code: code,
      stock_name: name,
      entry_date: buyDate,
      exit_date: sellDate,
      holding_days: holdingDays,
      return_rate: returnRate,
    })
  }

  return result.length > 0 ? result : null
})
const visibleTradeRecordsForDistribution = computed(() => {
  const records = tradeRecordsForDistribution.value
  const dates = visibleNetValueDates.value
  const startDate = normalizeDateKey(dates[0])
  const endDate = normalizeDateKey(dates[dates.length - 1])
  if (!records || !startDate || !endDate) return records
  const filtered = records.filter(record => {
    const entryDate = normalizeDateKey(record.entry_date)
    const exitDate = normalizeDateKey(record.exit_date)
    if (!entryDate || !exitDate) return false
    return exitDate >= startDate && entryDate <= endDate
  })
  return filtered.length ? filtered : null
})

const holdingsViewOptions = computed(() => ([
  { value: 'detail' as HoldingsCurrentView, label: '原始明细' },
  { value: 'stock' as HoldingsCurrentView, label: '按股票汇总' },
  { value: 'slot' as HoldingsCurrentView, label: '按槽位汇总' },
]))
const showHoldingsViewToggle = computed(() => holdingsDisplayMode.value === 'pro')
const showHoldingsHistory = computed(() => holdingsDisplayMode.value === 'pro')
const showHoldingsExport = computed(() => holdingsDisplayMode.value === 'pro')
const canExportFocusedHoldings = computed(() => Boolean(showHoldingsExport.value && focusDate.value && currentHoldingViewRows.value.length))
const holdingsCurrentViewLabelText = computed(() => holdingsCurrentViewLabel(effectiveHoldingsView.value))
const holdingsCurrentNote = computed(() => {
  if (!focusDate.value) return '当前没有可定位的交易日。'
  if (!currentHoldingRawRows.value.length) return `当前焦点日：${focusDate.value} · 该交易日没有持仓，视为当日空仓。`
  if (holdingsDisplayMode.value === 'simple') {
    return `当前焦点日：${focusDate.value} · 普通模式 · 默认按股票汇总展示`
  }
  return `当前焦点日：${focusDate.value} · ${holdingsCurrentViewLabelText.value}视图 · 导出跟随当前视图`
})
const holdingsHistoryNote = computed(() => {
  if (!effectiveHoldings.value) return '当前策略还没有可展示的按日持仓历史表。'
  if (!holdingHistoryRows.value.length) return '暂无按日持仓历史记录'
  if (holdingHistoryFilteredRows.value.length === holdingHistoryRows.value.length) {
    return `${holdingHistoryRows.value.length} 条按日持仓记录`
  }
  return `${holdingHistoryFilteredRows.value.length}/${holdingHistoryRows.value.length} 条按日持仓记录`
})
const holdingHistoryEmptyText = computed(() => {
  if (!effectiveHoldings.value || !holdingHistoryRows.value.length) return '当前策略还没有可展示的按日持仓历史表。'
  if (!holdingHistoryFilteredRows.value.length) return '当前筛选条件下没有匹配的持仓记录。'
  return '暂无按日持仓历史。'
})
const executionColumns = computed<TableColumn[]>(() => {
  const rawColumns = Array.isArray(trades.value?.execution_columns) ? trades.value.execution_columns : []
  if (rawColumns.length) return rawColumns.map(column => ({ key: column, label: column }))
  const sample = Array.isArray(trades.value?.execution_records) ? trades.value?.execution_records?.[0] : null
  return sample ? Object.keys(sample).map(column => ({ key: column, label: column })) : []
})
const executionRows = computed<TableRow[]>(() => Array.isArray(trades.value?.execution_records) ? trades.value.execution_records : [])
const latestExecutionRows = computed<TableRow[]>(() => (
  executionRows.value
    .map((row, index) => ({ row, index, date: ledgerRowDate(row) }))
    .sort((left, right) => right.date.localeCompare(left.date) || right.index - left.index)
    .slice(0, 5)
    .map(item => item.row)
))
const filteredExecutionRows = computed<TableRow[]>(() => filterLedgerRows(executionRows.value, executionSearch.value))
const canExportExecutionCsv = computed(() => filteredExecutionRows.value.length > 0)
const orderColumns = computed<TableColumn[]>(() => {
  const rawColumns = Array.isArray(trades.value?.order_columns) ? trades.value.order_columns : []
  if (rawColumns.length) return rawColumns.map(column => ({ key: column, label: column }))
  const sample = Array.isArray(trades.value?.order_records) ? trades.value?.order_records?.[0] : null
  return sample ? Object.keys(sample).map(column => ({ key: column, label: column })) : []
})
const orderRows = computed<TableRow[]>(() => Array.isArray(trades.value?.order_records) ? trades.value.order_records : [])
const filteredOrderRows = computed<TableRow[]>(() => filterLedgerRows(orderRows.value, orderSearch.value))
const canExportOrderCsv = computed(() => filteredOrderRows.value.length > 0)
const ledgerDateRangeText = computed(() => {
  const dates = executionRows.value
    .map(ledgerRowDate)
    .filter((value): value is string => Boolean(value))
    .sort()
  if (!dates.length) return '暂无可用成交日期'
  return dates[0] === dates[dates.length - 1]
    ? `成交日期 ${dates[0]}`
    : `成交区间 ${dates[0]} 至 ${dates[dates.length - 1]}`
})
const ledgerSummaryCards = computed(() => {
  const directions = executionRows.value.map(ledgerRowDirection)
  return [
    { label: '逐笔成交', value: `${executionRows.value.length} 条` },
    { label: '买入记录', value: `${directions.filter(value => value === 'buy').length} 条` },
    { label: '卖出记录', value: `${directions.filter(value => value === 'sell').length} 条` },
    { label: '订单流水', value: `${orderRows.value.length} 条` },
  ]
})
const holdingHistoryPanelSummary = computed(() => {
  if (!holdingHistoryRows.value.length) return '按日持仓历史：暂无数据'
  if (holdingHistoryFilteredRows.value.length === holdingHistoryRows.value.length) {
    return `按日持仓历史：${holdingHistoryRows.value.length} 条`
  }
  return `按日持仓历史：${holdingHistoryFilteredRows.value.length}/${holdingHistoryRows.value.length} 条`
})
const executionPanelSummary = computed(() => ledgerPanelSummary('逐笔成交', filteredExecutionRows.value.length, executionRows.value.length))
const executionPreviewSummary = computed(() => (
  executionRows.value.length
    ? `最近 ${latestExecutionRows.value.length} 条 · 共 ${executionRows.value.length} 条成交`
    : '暂无逐笔成交记录'
))
const orderPanelSummary = computed(() => ledgerPanelSummary('订单流水', filteredOrderRows.value.length, orderRows.value.length))
const pageTitle = computed(() => entry.value.title || props.name)
const detailStatusClass = computed(() => statusClass(entry.value.status))
const strategyMetaItems = computed(() => {
  return [
    { label: '初始资金', value: initialCapitalText.value },
    { label: '基准', value: benchmarkDisplayText.value },
    { label: '组合', value: strategyPortfolioText.value },
    { label: '频率', value: strategyFrequencyText.value },
  ]
})
const decisionMetricCards = computed(() => {
  const labels: Record<string, string> = {
    cum_return: '累计收益',
    max_drawdown: '最大回撤',
    ann_return: '年化收益',
    sharpe: '夏普比率',
    win_rate: '胜率',
  }
  return headlineMetricCards.value
    .filter(card => card.key in labels)
    .map(card => ({ ...card, label: labels[card.key] }))
})
const rerunButtonText = computed(() => backtestActionPending.value ? '提交中...' : '重新回测')
const backtestActionTone = computed(() => {
  const message = backtestActionMessage.value
  if (/失败|错误|未返回|不包含/.test(message)) return 'is-error'
  if (/取消|重试|运行/.test(message)) return 'is-warning'
  if (/完成|已加载/.test(message)) return 'is-success'
  return 'is-info'
})

function isDetailSectionId(value: string): value is DetailSectionId {
  return DETAIL_SECTIONS.some(section => section.id === value)
}

function isDetailSubsectionId(value: string): value is DetailSubsectionId {
  return DETAIL_SUBSECTIONS.some(subsection => subsection.id === value)
}

function detailSubsectionsForSection(sectionId: DetailSectionId): ReadonlyArray<DetailSubsectionNavItem> {
  return DETAIL_SUBSECTIONS.filter(subsection => subsection.sectionId === sectionId)
}

function detailSubsectionById(subsectionId: DetailSubsectionId): DetailSubsectionNavItem | undefined {
  return DETAIL_SUBSECTIONS.find(subsection => subsection.id === subsectionId)
}

function setPanelExpanded(panelId: DetailPanelId, isExpanded: boolean) {
  expandedPanels.value = {
    ...expandedPanels.value,
    [panelId]: isExpanded,
  }
  void nextTick().then(scheduleScrollSpy)
}

function expandDetailPanels(panelIds: readonly DetailPanelId[] = []) {
  if (!panelIds.length) return
  expandedPanels.value = panelIds.reduce<Record<DetailPanelId, boolean>>(
    (nextPanels, panelId) => ({ ...nextPanels, [panelId]: true }),
    { ...expandedPanels.value },
  )
  void nextTick().then(scheduleScrollSpy)
}

function applyDetailViewMode(mode: DetailViewMode) {
  detailViewMode.value = mode
  holdingsDisplayMode.value = normalizeHoldingsDisplayMode(mode === 'advanced' ? 'pro' : 'simple')
}

function setDetailViewMode(mode: DetailViewMode) {
  const sectionId = activeSection.value
  const shouldReanchorSection = mode === 'simple' && Boolean(
    activeSubsection.value || readDetailHashTarget()?.subsectionId,
  )
  applyDetailViewMode(mode)
  window.localStorage.setItem('strategy-detail-view-mode', mode)
  if (mode === 'simple') activeSubsection.value = null
  if (shouldReanchorSection) {
    void scrollToSection(sectionId, { focus: false, intent: 'restore' })
  } else if (mode === 'advanced') {
    void nextTick().then(scheduleScrollSpy)
  }
}

function setActiveRange(range: DetailRangeId) {
  activeRange.value = range
}

function readContextRange(): DetailRangeId {
  const value = new URL(window.location.href).searchParams.get('range') || ''
  return DETAIL_RANGE_OPTIONS.some(option => option.value === value)
    ? value as DetailRangeId
    : 'all'
}

function readContextFocusDate(): string {
  return normalizeDateKey(new URL(window.location.href).searchParams.get('date') || '')
}

function readContextViewMode(): DetailViewMode {
  const queryMode = new URL(window.location.href).searchParams.get('mode')
  if (queryMode === 'research' || queryMode === 'advanced') return 'advanced'
  if (queryMode === 'display' || queryMode === 'simple') return 'simple'
  return window.localStorage.getItem('strategy-detail-view-mode') === 'advanced' ? 'advanced' : 'simple'
}

function replaceContextQuery() {
  if (!contextQueryReady) return
  const url = new URL(window.location.href)
  const requestedMode = url.searchParams.get('mode')
  const preserveDisplayOverride = requestedMode === 'display' || requestedMode === 'simple'
  if (activeRange.value === 'all') url.searchParams.delete('range')
  else url.searchParams.set('range', activeRange.value)
  if (focusDate.value) url.searchParams.set('date', focusDate.value)
  else url.searchParams.delete('date')
  if (isResearchMode.value) url.searchParams.set('mode', 'research')
  else if (preserveDisplayOverride) url.searchParams.set('mode', 'display')
  else url.searchParams.delete('mode')
  window.history.replaceState(
    window.history.state,
    '',
    `${url.pathname}${url.search}${url.hash}`,
  )
}

async function openShowcaseHolding() {
  if (!showcaseHoldingTargetDate.value) return
  focusDate.value = showcaseHoldingTargetDate.value
  await scrollToSection('holdings')
}

async function openAllExecutionRecords() {
  setDetailViewMode('advanced')
  executionSearch.value = ''
  await scrollToSubsection('details/executions', { focus: false, intent: 'explicit' })
}

function retrySupportingData() {
  void loadSupportingData(loadToken)
  if (activeSection.value === 'review') void loadReviewData(loadToken)
}

function handleHoldingHistoryPanelToggle(isExpanded: boolean) {
  if (isExpanded) setDetailViewMode('advanced')
  setPanelExpanded('holdingHistory', isExpanded)
}

function readDetailHashTarget(): DetailNavigationTarget | null {
  const rawHash = window.location.hash.replace(/^#/, '')
  if (!rawHash) return null
  let decodedHash = rawHash
  try {
    decodedHash = decodeURIComponent(rawHash)
  } catch {
    decodedHash = rawHash
  }
  if (isDetailSubsectionId(decodedHash)) {
    const subsection = detailSubsectionById(decodedHash)
    return subsection
      ? { sectionId: subsection.sectionId, subsectionId: subsection.id }
      : null
  }
  return isDetailSectionId(decodedHash) ? { sectionId: decodedHash } : null
}

function replaceNavigationHash(target: DetailNavigationTarget) {
  const nextHash = `#${target.subsectionId ?? target.sectionId}`
  if (window.location.hash === nextHash) return
  const nextUrl = `${window.location.pathname}${window.location.search}${nextHash}`
  window.history.replaceState(window.history.state, '', nextUrl)
}

function replaceSectionHash(sectionId: DetailSectionId) {
  replaceNavigationHash({ sectionId })
}

function replaceSubsectionHash(subsectionId: DetailSubsectionId) {
  const subsection = detailSubsectionById(subsectionId)
  if (!subsection) return
  replaceNavigationHash({ sectionId: subsection.sectionId, subsectionId })
}

function getSectionActivationTop(targetElement?: HTMLElement): number {
  const header = document.querySelector<HTMLElement>('.strategy-workbench-v2 .result-detail-header')
  const mobileNavigation = window.matchMedia('(max-width: 1040px)').matches
    ? document.querySelector<HTMLElement>('.strategy-workbench-v2 .workbench-sidebar')
    : null
  let occupiedTop = 0
  for (const element of [header, mobileNavigation]) {
    if (!element) continue
    const position = window.getComputedStyle(element).position
    if (position !== 'fixed' && position !== 'sticky') continue
    const rect = element.getBoundingClientRect()

    if (targetElement && element === mobileNavigation) {
      const navigationPrecedesTarget = Boolean(
        element.compareDocumentPosition(targetElement) & Node.DOCUMENT_POSITION_FOLLOWING,
      )
      if (!navigationPrecedesTarget) continue
      occupiedTop += rect.height
      continue
    }

    if (rect.bottom <= occupiedTop || rect.top > occupiedTop + 2) continue
    occupiedTop += rect.height
  }
  return Math.round(occupiedTop + 16)
}

function syncStickyLayoutMetrics() {
  const pageRoot = document.querySelector<HTMLElement>('.strategy-workbench-v2')
  const header = document.querySelector<HTMLElement>('.strategy-workbench-v2 .result-detail-header')
  if (!pageRoot || !header) return
  pageRoot.style.setProperty('--detail-topbar-height', `${Math.ceil(header.getBoundingClientRect().height)}px`)
  scheduleScrollSpy()
}

function observeStickyLayout() {
  const header = document.querySelector<HTMLElement>('.strategy-workbench-v2 .result-detail-header')
  if (!header || observedStickyHeader === header) {
    syncStickyLayoutMetrics()
    return
  }

  stickyLayoutResizeObserver?.disconnect()
  stickyLayoutResizeObserver = new ResizeObserver(syncStickyLayoutMetrics)
  stickyLayoutResizeObserver.observe(header)
  observedStickyHeader = header
  syncStickyLayoutMetrics()
}

function setActiveNavigationFromScroll(
  sectionId: DetailSectionId,
  subsectionId: DetailSubsectionId | null = null,
) {
  activeSection.value = sectionId
  activeSubsection.value = subsectionId
  if (subsectionId) replaceSubsectionHash(subsectionId)
  else replaceSectionHash(sectionId)
}

function resolveActiveSubsectionFromScroll(
  sectionId: DetailSectionId,
  activationTop: number,
): DetailSubsectionId | null {
  if (!isResearchMode.value) return null
  const subsections = detailSubsectionsForSection(sectionId)
    .map(item => ({ item, element: document.getElementById(item.anchorId) }))
    .filter((entry): entry is { item: DetailSubsectionNavItem, element: HTMLElement } => (
      entry.element instanceof HTMLElement
    ))
  if (!subsections.length) return null

  let nextSubsection: DetailSubsectionId | null = null
  for (const subsection of subsections) {
    if (subsection.element.getBoundingClientRect().top > activationTop + 2) break
    nextSubsection = subsection.item.id
  }
  return nextSubsection
}

function updateActiveSectionFromScroll() {
  scrollSpyFrame = null
  if (loading.value || error.value) return

  if (sectionNavigationIntent) {
    activeSection.value = sectionNavigationIntent.sectionId
    activeSubsection.value = sectionNavigationIntent.subsectionId ?? null
    replaceNavigationHash(sectionNavigationIntent)
    return
  }

  const sections = DETAIL_SECTIONS
    .map(item => document.getElementById(item.id))
    .filter((section): section is HTMLElement => section instanceof HTMLElement)
  if (!sections.length) return

  const scrollingElement = document.scrollingElement ?? document.documentElement
  const maxScrollTop = Math.max(0, scrollingElement.scrollHeight - scrollingElement.clientHeight)
  if (maxScrollTop > 2 && scrollingElement.scrollTop >= maxScrollTop - 2) {
    const detailsSubsections = detailSubsectionsForSection('details')
      .filter(item => document.getElementById(item.anchorId) instanceof HTMLElement)
    const finalSubsection = isResearchMode.value && detailsSubsections.length
      ? detailsSubsections[detailsSubsections.length - 1].id
      : null
    setActiveNavigationFromScroll('details', finalSubsection)
    return
  }

  const activationTop = getSectionActivationTop()
  let nextSection = sections[0].id as DetailSectionId
  for (const section of sections) {
    if (section.getBoundingClientRect().top > activationTop + 2) break
    nextSection = section.id as DetailSectionId
  }
  setActiveNavigationFromScroll(
    nextSection,
    resolveActiveSubsectionFromScroll(nextSection, activationTop),
  )
}

function scheduleScrollSpy() {
  if (scrollSpyFrame !== null) return
  scrollSpyFrame = window.requestAnimationFrame(updateActiveSectionFromScroll)
}

function keepActiveSidebarLinkVisible() {
  const navigation = document.querySelector<HTMLElement>('.strategy-workbench-v2 .research-main-tabs')
  if (!navigation) return
  if (compactNavigation.value) {
    navigation.scrollTop = 0
    return
  }

  const activeLink = navigation.querySelector<HTMLElement>('.research-subnav-link[aria-current="location"]')
    ?? navigation.querySelector<HTMLElement>('.research-main-tab.active')
  if (!activeLink || navigation.scrollHeight <= navigation.clientHeight) return

  const navigationRect = navigation.getBoundingClientRect()
  const linkRect = activeLink.getBoundingClientRect()
  const edgeGap = 8
  if (linkRect.top < navigationRect.top + edgeGap) {
    navigation.scrollTop -= navigationRect.top + edgeGap - linkRect.top
  } else if (linkRect.bottom > navigationRect.bottom - edgeGap) {
    navigation.scrollTop += linkRect.bottom - navigationRect.bottom + edgeGap
  }
}

function handleViewportResize() {
  compactNavigation.value = window.matchMedia('(max-width: 1040px)').matches
  scheduleScrollSpy()
  void nextTick().then(keepActiveSidebarLinkVisible)
}

async function syncSectionFromHash() {
  const hashTarget = readDetailHashTarget()
  if (!hashTarget) {
    sectionNavigationIntent = null
    activeSubsection.value = null
    scheduleScrollSpy()
    return
  }
  sectionNavigationIntent = { ...hashTarget, source: 'history' }
  activeSection.value = hashTarget.sectionId
  activeSubsection.value = hashTarget.subsectionId ?? null
  pendingSupportReanchor = null
  pendingReviewReanchor = null
  if (loading.value || error.value) {
    pendingHashTarget = hashTarget
    return
  }
  await scrollToNavigationTarget(hashTarget, { updateHash: false, focus: false, intent: 'history' })
}

async function scrollToSection(
  sectionId: string,
  options: ScrollToSectionOptions = {},
) {
  if (!isDetailSectionId(sectionId)) return
  const { updateHash = true, focus = true, intent = 'explicit' } = options
  if (intent) sectionNavigationIntent = { sectionId, source: intent }
  activeSection.value = sectionId
  activeSubsection.value = null
  if (updateHash) replaceSectionHash(sectionId)
  await nextTick()
  const section = document.getElementById(sectionId)
  if (!section) return
  pendingSupportReanchor = supportingDataLoading.value ? { sectionId } : null
  pendingReviewReanchor = null
  const targetTop = window.scrollY + section.getBoundingClientRect().top - getSectionActivationTop(section)
  window.scrollTo({ top: Math.max(0, targetTop), behavior: 'auto' })
  if (focus) section.focus({ preventScroll: true })
}

async function scrollToSubsection(
  subsectionId: string,
  options: ScrollToSectionOptions = {},
) {
  if (!isDetailSubsectionId(subsectionId)) return
  const subsection = detailSubsectionById(subsectionId)
  if (!subsection) return
  const { updateHash = true, focus = true, intent = 'explicit' } = options

  if (!isResearchMode.value) applyDetailViewMode('advanced')
  expandDetailPanels(subsection.expandPanels)
  if (intent) {
    sectionNavigationIntent = {
      sectionId: subsection.sectionId,
      subsectionId,
      source: intent,
    }
  }
  activeSection.value = subsection.sectionId
  activeSubsection.value = subsectionId
  if (updateHash) replaceSubsectionHash(subsectionId)

  await nextTick()
  const target = document.getElementById(subsection.anchorId)
  if (!target) return
  const navigationTarget = { sectionId: subsection.sectionId, subsectionId }
  pendingSupportReanchor = supportingDataLoading.value ? navigationTarget : null
  pendingReviewReanchor = subsectionId === 'review/stocks' && !review.value
    ? navigationTarget
    : null
  const targetTop = window.scrollY + target.getBoundingClientRect().top - getSectionActivationTop(target)
  window.scrollTo({ top: Math.max(0, targetTop), behavior: 'auto' })
  if (focus) target.focus({ preventScroll: true })
}

async function scrollToNavigationTarget(
  target: DetailNavigationTarget,
  options: ScrollToSectionOptions = {},
) {
  if (target.subsectionId) {
    await scrollToSubsection(target.subsectionId, options)
    return
  }
  await scrollToSection(target.sectionId, options)
}

function handleHashChange() {
  void syncSectionFromHash()
}

function cancelDeferredSectionNavigation() {
  pendingHashTarget = null
  pendingSupportReanchor = null
  pendingReviewReanchor = null
}

function handleNavigationInterrupt(event: KeyboardEvent | Event) {
  if (event instanceof KeyboardEvent) {
    const scrollingKeys = new Set(['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End', ' '])
    if (!scrollingKeys.has(event.key)) return
  }
  sectionNavigationIntent = null
  cancelDeferredSectionNavigation()
  scheduleScrollSpy()
}

watchEffect(() => {
  document.title = `${pageTitle.value} - 策略详情`
})

onMounted(() => {
  activeRange.value = readContextRange()
  applyDetailViewMode(readContextViewMode())
  compactNavigation.value = window.matchMedia('(max-width: 1040px)').matches
  contextQueryReady = true
  window.addEventListener('hashchange', handleHashChange)
  window.addEventListener('popstate', handleHashChange)
  window.addEventListener('scroll', scheduleScrollSpy, { passive: true })
  window.addEventListener('resize', handleViewportResize)
  window.addEventListener('wheel', handleNavigationInterrupt, { passive: true })
  window.addEventListener('touchstart', handleNavigationInterrupt, { passive: true })
  window.addEventListener('pointerdown', handleNavigationInterrupt, { passive: true })
  window.addEventListener('keydown', handleNavigationInterrupt)
  void syncSectionFromHash()
})

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', handleHashChange)
  window.removeEventListener('popstate', handleHashChange)
  window.removeEventListener('scroll', scheduleScrollSpy)
  window.removeEventListener('resize', handleViewportResize)
  window.removeEventListener('wheel', handleNavigationInterrupt)
  window.removeEventListener('touchstart', handleNavigationInterrupt)
  window.removeEventListener('pointerdown', handleNavigationInterrupt)
  window.removeEventListener('keydown', handleNavigationInterrupt)
  if (scrollSpyFrame !== null) window.cancelAnimationFrame(scrollSpyFrame)
  if (holdingHistorySearchTimer !== null) window.clearTimeout(holdingHistorySearchTimer)
  stickyLayoutResizeObserver?.disconnect()
  stickyLayoutResizeObserver = null
  observedStickyHeader = null
})

watch(
  () => props.name,
  () => {
    sectionNavigationIntent = null
    resetBacktestTracking()
    executionSearch.value = ''
    orderSearch.value = ''
    pendingHashTarget = readDetailHashTarget()
    initialSectionNavigationComplete = false
    void loadPage()
  },
  { immediate: true },
)

watch(holdingsDates, nextDates => {
  if (!nextDates.length) {
    focusDate.value = ''
    return
  }
  if (focusDate.value && nextDates.includes(focusDate.value)) return
  const requestedFocusDate = readContextFocusDate()
  if (requestedFocusDate && nextDates.includes(requestedFocusDate)) {
    focusDate.value = requestedFocusDate
    return
  }
  focusDate.value = resolveInitialFocusDate(effectiveHoldings.value)
})

watch(visibleNetValueDates, nextDates => {
  if (!nextDates.length) {
    showcaseFocusDate.value = ''
    return
  }
  if (showcaseFocusDate.value && nextDates.includes(showcaseFocusDate.value)) return
  showcaseFocusDate.value = nextDates[nextDates.length - 1]
})

watch(holdingsSlotOptions, () => {
  holdingsSlotFilter.value = normalizeHoldingsSlotFilterValue(holdingsSlotFilter.value, effectiveHoldings.value)
})

watch(holdingsHistorySearchInput, value => {
  if (holdingHistorySearchTimer !== null) window.clearTimeout(holdingHistorySearchTimer)
  holdingHistorySearchTimer = window.setTimeout(() => {
    holdingsHistorySearch.value = value
    holdingHistorySearchTimer = null
  }, 180)
})

watch([activeRange, focusDate, detailViewMode], replaceContextQuery)

watch(
  [activeSection, activeSubsection, compactNavigation, detailViewMode, loading],
  async () => {
    await nextTick()
    keepActiveSidebarLinkVisible()
  },
  { flush: 'post' },
)

watch([activeSection, loading], ([sectionId, isLoading]) => {
  if (!isLoading && sectionId === 'review' && detail.value) void loadReviewData(loadToken)
})

watch([loading, error], async ([isLoading, currentError]) => {
  if (isLoading || currentError) return
  await nextTick()
  observeStickyLayout()

  const target = pendingHashTarget
    ?? (!initialSectionNavigationComplete ? readDetailHashTarget() : null)
  pendingHashTarget = null
  initialSectionNavigationComplete = true

  if (target) {
    await scrollToNavigationTarget(target, { updateHash: false, focus: false, intent: 'restore' })
    if (supportingDataLoading.value) pendingSupportReanchor = target
  }
  scheduleScrollSpy()
}, { flush: 'post' })

watch(supportingDataLoading, async (isLoading, wasLoading) => {
  if (isLoading || !wasLoading || !pendingSupportReanchor) return
  const target = pendingSupportReanchor
  pendingSupportReanchor = null
  await nextTick()
  await scrollToNavigationTarget(target, { updateHash: false, focus: false, intent: 'restore' })
  scheduleScrollSpy()
})

watch(reviewDataLoading, async (isLoading, wasLoading) => {
  if (isLoading || !wasLoading || !pendingReviewReanchor) return
  const target = pendingReviewReanchor
  pendingReviewReanchor = null
  await nextTick()
  await scrollToNavigationTarget(target, { updateHash: false, focus: false, intent: 'restore' })
  scheduleScrollSpy()
})

async function loadPage() {
  if (initialSectionNavigationComplete) {
    pendingHashTarget = readDetailHashTarget() ?? {
      sectionId: activeSection.value,
      subsectionId: activeSubsection.value ?? undefined,
    }
    initialSectionNavigationComplete = false
  }
  loadToken += 1
  const currentToken = loadToken
  loading.value = true
  error.value = ''
  coreDataWarning.value = ''
  supportingDataError.value = ''
  supportingDataLoading.value = false
  reviewDataError.value = ''
  reviewDataLoading.value = false
  detail.value = null
  trades.value = null
  holdings.value = null
  metrics.value = null
  analysis.value = null
  review.value = null
  netValue.value = null
  showcaseFocusDate.value = ''

  const [detailResult, netValueResult, metricsResult, analysisResult] = await Promise.allSettled([
    fetchLibraryDetail(props.name),
    fetchLibraryNetValue(props.name),
    fetchLibraryMetrics(props.name),
    fetchLibraryAnalysis(props.name),
  ])

  if (currentToken !== loadToken) return

  if (detailResult.status === 'fulfilled') {
    detail.value = detailResult.value
  }

  if (netValueResult.status === 'fulfilled') {
    netValue.value = netValueResult.value
  }

  if (metricsResult.status === 'fulfilled') {
    metrics.value = metricsResult.value
  }

  if (analysisResult.status === 'fulfilled') {
    analysis.value = analysisResult.value
  }

  if (!detail.value) {
    error.value = '未找到该策略的缓存详情，请先确认策略名称有效并已完成回测。'
  }

  const failedCoreSources = [
    netValueResult.status === 'rejected' ? '净值' : '',
    metricsResult.status === 'rejected' ? '指标' : '',
    analysisResult.status === 'rejected' ? '研究分析' : '',
  ].filter(Boolean)
  if (failedCoreSources.length) {
    coreDataWarning.value = `部分核心数据加载失败：${failedCoreSources.join('、')}`
  }

  loading.value = false
  if (detail.value) void loadSupportingData(currentToken)
}

async function loadSupportingData(currentToken: number) {
  supportingDataLoading.value = true
  supportingDataError.value = ''

  const [tradesResult, holdingsResult] = await Promise.allSettled([
    fetchLibraryTrades(props.name),
    fetchLibraryHoldings(props.name),
  ])

  if (currentToken !== loadToken) return

  if (tradesResult.status === 'fulfilled') trades.value = tradesResult.value
  if (holdingsResult.status === 'fulfilled') holdings.value = holdingsResult.value

  const failedSources = [
    tradesResult.status === 'rejected' ? '交易账单' : '',
    holdingsResult.status === 'rejected' ? '每日持仓' : '',
  ].filter(Boolean)
  if (failedSources.length) {
    supportingDataError.value = `部分明细数据加载失败：${failedSources.join('、')}`
  }

  const requestedFocusDate = readContextFocusDate()
  focusDate.value = requestedFocusDate && holdingsDates.value.includes(requestedFocusDate)
    ? requestedFocusDate
    : resolveInitialFocusDate(effectiveHoldings.value)
  supportingDataLoading.value = false
}

async function loadReviewData(currentToken: number) {
  if (reviewDataLoading.value || review.value) return
  reviewDataLoading.value = true
  reviewDataError.value = ''

  try {
    const result = await fetchLibraryReview(props.name)
    if (currentToken !== loadToken) return
    review.value = result
  } catch {
    if (currentToken !== loadToken) return
    reviewDataError.value = '持仓交易复盘加载失败，请稍后重试。'
  } finally {
    if (currentToken === loadToken) reviewDataLoading.value = false
  }
}

function shiftFocus(step: number) {
  const currentIndex = focusDateIndex.value
  if (currentIndex < 0) return
  const nextIndex = currentIndex + step
  if (nextIndex < 0 || nextIndex >= holdingsDates.value.length) return
  focusDate.value = holdingsDates.value[nextIndex]
}

function statusClass(status: string): string {
  const normalized = String(status || '').trim().toLowerCase()
  if (normalized === 'completed' || normalized === 'cached') return 'status-completed'
  if (normalized === 'failed' || normalized === 'config_failed') return 'status-failed'
  if (normalized === 'no_signal') return 'status-no-signal'
  return 'status-idle'
}

function mergeDetailEntry(payload: LibraryDetailResponse | null, fallbackName: string): DetailEntryView {
  const data = payload && typeof payload === 'object' ? payload : {}
  const catalogEntry = isRecord(data.catalog_entry) ? data.catalog_entry : {}
  const result = isRecord(data.result) ? data.result : {}
  const extra = isRecord(data.extra) ? data.extra : {}
  return {
    name: readString(data.name) || readString(catalogEntry.name) || fallbackName,
    title: readString(catalogEntry.title) || readString(data.title) || fallbackName,
    status: readString(data.status) || readString(extra.status) || readString(catalogEntry.status) || 'idle',
    status_label: readString(data.status_label) || readString(catalogEntry.status_label) || '策略详情',
    timestamp: readString(data.timestamp) || readString(catalogEntry.timestamp) || null,
    cum_return: readNumber(data.cum_return) ?? readNumber(catalogEntry.cum_return) ?? readNumber(result.cum_return),
    max_drawdown: readNumber(data.max_drawdown) ?? readNumber(catalogEntry.max_drawdown) ?? readNumber(result.max_drawdown),
    win_rate: readNumber(data.win_rate) ?? readNumber(catalogEntry.win_rate) ?? readNumber(result.actual_segment_win_rate),
    trade_count: readNumber(data.trade_count) ?? readNumber(catalogEntry.trade_count) ?? readNumber(result.actual_segment_trade_count),
    final_net_value: readNumber(data.final_net_value) ?? readNumber(catalogEntry.final_net_value) ?? readNumber(result.final_net_value),
  }
}

function normalizeKey(value: unknown): string {
  return String(value || '').trim().toLowerCase().replace(/[\s_-]+/g, '')
}

function findColumn(columns: string[], matchers: Array<(normalized: string, raw: string) => boolean>): string | null {
  for (const column of columns) {
    const raw = String(column || '')
    const normalized = normalizeKey(raw)
    if (matchers.some(matcher => matcher(normalized, raw))) {
      return raw
    }
  }
  return null
}

function resolveTradeColumns(records: TableRow[], columns: string[]): ResolvedTradeColumns {
  const tradeColumns = columns.length ? columns : (records[0] ? Object.keys(records[0]) : [])
  return {
    code: findColumn(tradeColumns, [
      key => ['stockcode', 'securitycode', 'code', 'tscode', 'symbol', 'ticker'].includes(key),
      (_, raw) => raw.includes('股票代码') || raw.includes('证券代码'),
    ]),
    name: findColumn(tradeColumns, [
      key => ['stockname', 'securityname', 'name'].includes(key),
      (_, raw) => raw.includes('股票名称') || raw === '名称',
    ]),
    buyDate: findColumn(tradeColumns, [
      key => key === 'buydate' || key === 'entrydate' || key === 'buyday' || key === 'entryday' || key.includes('buy'),
      (_, raw) => raw.includes('买入') || raw.includes('入场'),
    ]),
    sellDate: findColumn(tradeColumns, [
      key => key === 'selldate' || key === 'exitdate' || key === 'sellday' || key === 'exitday' || key.includes('sell') || key.includes('exit'),
      (_, raw) => raw.includes('卖出') || raw.includes('出场'),
    ]),
  }
}

function signalDateKey(value: unknown): string {
  const text = String(value || '').trim()
  if (!text || text === '-' || text.toLowerCase() === 'nan' || text.toLowerCase() === 'none') {
    return ''
  }
  const digits = text.replace(/\D/g, '')
  if (digits.length >= 8) {
    return digits.slice(0, 8)
  }
  return text
}

function dateText(value: string): string {
  return /^\d{8}$/.test(value)
    ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`
    : value
}

function collectLatestSignal(
  records: TableRow[],
  dateColumn: string,
  codeColumn: string,
  nameColumn: string | null,
): LatestSignalSummary {
  let latestKey = ''
  for (const row of records) {
    const dateKey = signalDateKey(row?.[dateColumn])
    if (dateKey && dateKey > latestKey) {
      latestKey = dateKey
    }
  }

  if (!latestKey) {
    return {
      date: '',
      items: [],
    }
  }

  const itemsByCode = new Map<string, LatestSignalItem>()
  for (const row of records) {
    if (signalDateKey(row?.[dateColumn]) !== latestKey) continue
    const code = String(row?.[codeColumn] || '').trim()
    if (!code) continue
    const name = nameColumn ? String(row?.[nameColumn] || '').trim() : ''
    itemsByCode.set(code, { code, name })
  }

  return {
    date: dateText(latestKey),
    items: Array.from(itemsByCode.values()).sort((left, right) => left.code.localeCompare(right.code, 'zh-CN')),
  }
}

function formatSignalItem(item: LatestSignalItem): string {
  return item.name ? `${item.code} ${item.name}` : item.code
}

function resolveInitialFocusDate(payload: DailyHoldingsPayload | null): string {
  const dates = payload?.dates ?? []
  if (!dates.length) return ''
  for (let index = dates.length - 1; index >= 0; index -= 1) {
    const dateKey = dates[index]
    const rows = getDailyHoldingsRowsForDate(payload, dateKey)
    if (rows.length) return dateKey
  }
  return dates[dates.length - 1]
}

function holdingsCurrentViewLabel(value: HoldingsCurrentView): string {
  if (value === 'stock') return '按股票汇总'
  if (value === 'slot') return '按槽位汇总'
  return '原始明细'
}

function buildDetailHoldingDisplayRow(row: DailyHoldingRow, dateKey: string): TableRow {
  const code = String(row.code || '').trim()
  const name = String(row.name || '').trim()
  const scaled = holdingSharesScaled(row)
  return {
    date: dateKey,
    slot: row.slot ? String(row.slot) : '-',
    stock: buildHoldingStockText(code, name, row.unrealized_pnl),
    direction: holdingDirectionLabel(row.dir),
    shares: formatHoldingShares(row.shares, scaled),
    close: formatCurrencyUnit(row.close, 2),
    cost_price: formatCurrencyUnit(row.cost_price, 4),
    original_shares: formatInteger(row.original_shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    nv: formatPlainNumber(row.nv, 4),
    position_ratio: formatHoldingRatio(row.effective_position_ratio ?? row.utilization_rate),
  }
}

function buildStockHoldingDisplayRow(row: StockAggregatedHoldingRow, simple: boolean): TableRow {
  const scaled = holdingSharesScaled({
    shares_scaled: row.shares_scaled,
    shares: row.shares,
    original_shares: row.original_shares,
  })
  return {
    stock: buildHoldingStockText(row.code, row.name, row.unrealized_pnl),
    slots_text: String(row.slots_text || '-'),
    close: formatCurrencyUnit(row.close, 2),
    cost_price: formatCurrencyUnit(row.cost_price, 4),
    shares: formatHoldingShares(row.shares, scaled),
    original_shares: formatInteger(row.original_shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    position_ratio: simple ? undefined : formatHoldingRatio(row.position_ratio),
  }
}

function buildSlotHoldingDisplayRow(row: SlotAggregatedHoldingRow): TableRow {
  const scaled = holdingSharesScaled({
    shares_scaled: row.shares_scaled,
    shares: row.shares,
    original_shares: row.original_shares,
  })
  return {
    slot: String(row.slot || '-'),
    stock_count: formatInteger(row.stock_count),
    stocks_text: buildSlotStockListText(row.stock_items, row.stocks_text),
    shares: formatHoldingShares(row.shares, scaled),
    original_shares: formatInteger(row.original_shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    nv: formatPlainNumber(row.nv, 4),
    position_ratio: formatHoldingRatio(row.position_ratio),
  }
}

function buildCurrentHoldingDisplayRows(
  rows: Array<DailyHoldingRow | StockAggregatedHoldingRow | SlotAggregatedHoldingRow>,
  view: HoldingsCurrentView,
  mode: HoldingsDisplayMode,
  dateKey: string,
): TableRow[] {
  if (view === 'stock') {
    return rows.map(row => buildStockHoldingDisplayRow(row as StockAggregatedHoldingRow, mode === 'simple'))
  }
  if (view === 'slot') {
    return rows.map(row => buildSlotHoldingDisplayRow(row as SlotAggregatedHoldingRow))
  }
  return rows.map(row => buildDetailHoldingDisplayRow(row as DailyHoldingRow, dateKey))
}

function normalizeHoldingsTradeDirection(direction: unknown, source: unknown): '' | 'buy' | 'sell' {
  const rawDirection = String(direction || '').trim()
  const rawSource = String(source || '').trim()
  if (rawDirection === '买入' || rawDirection === '加仓' || rawDirection === '恢复') return 'buy'
  if (rawDirection === '卖出' || rawDirection === '减仓') return 'sell'
  if (rawSource === '风控') {
    const lowered = rawDirection.toLowerCase()
    if (lowered === 'buy') return 'buy'
    if (lowered === 'sell') return 'sell'
  }
  return ''
}

function getExecutionTaxCost(row: TableRow): number | null {
  return readNumber(row['手续费+印花税']) ?? readNumber(row['总成本'])
}

function buildDailyTradeSummary(rows: TableRow[]) {
  let buyCount = 0
  let sellCount = 0
  let riskCount = 0
  let totalCost = 0
  let netCashDelta = 0
  for (const row of rows) {
    const direction = String(row['方向'] || '').trim()
    const source = String(row['来源'] || '').trim()
    const normalizedDirection = normalizeHoldingsTradeDirection(direction, source)
    const totalCostValue = getExecutionTaxCost(row)
    const cashDeltaValue = readNumber(row['资金变动'])
    if (normalizedDirection === 'buy') buyCount += 1
    if (normalizedDirection === 'sell') sellCount += 1
    if (source === '风控' || direction === '减仓' || direction === '加仓' || direction === '恢复') riskCount += 1
    if (totalCostValue != null) totalCost += totalCostValue
    if (cashDeltaValue != null) netCashDelta += cashDeltaValue
  }
  return {
    recordCount: rows.length,
    buyCount,
    sellCount,
    riskCount,
    totalCost: Number(totalCost.toFixed(2)),
    netCashDelta: Number(netCashDelta.toFixed(2)),
  }
}

function buildFocusedHoldingsExportRows(dateKey: string): Array<Record<string, string | number | null>> {
  const safeView = effectiveHoldingsView.value
  if (safeView === 'stock') {
    return (currentHoldingViewRows.value as StockAggregatedHoldingRow[]).map(row => ({
      日期: dateKey,
      视图: holdingsCurrentViewLabel(safeView),
      股票代码: String(row.code || ''),
      股票名称: String(row.name || ''),
      涉及组合: String(row.slots_text || ''),
      收盘价: row.close ?? null,
      成本价: row.cost_price ?? null,
      有效股数: row.shares ?? null,
      原始股数: row.original_shares ?? null,
      股数说明: holdingSharesScaled({
        shares_scaled: row.shares_scaled,
        shares: row.shares,
        original_shares: row.original_shares,
      }) ? '风控缩放' : '',
      成本市值: row.cost_value ?? null,
      持仓市值: row.holding_value ?? null,
      浮动盈亏: row.unrealized_pnl ?? null,
      浮动盈亏比: row.unrealized_pnl_pct ?? null,
      合计仓位: row.position_ratio ?? null,
    }))
  }
  if (safeView === 'slot') {
    return (currentHoldingViewRows.value as SlotAggregatedHoldingRow[]).map(row => ({
      日期: dateKey,
      视图: holdingsCurrentViewLabel(safeView),
      槽位: String(row.slot || ''),
      持仓只数: row.stock_count ?? null,
      股票列表: buildSlotStockListText(row.stock_items, row.stocks_text),
      有效股数: row.shares ?? null,
      原始股数: row.original_shares ?? null,
      股数说明: holdingSharesScaled({
        shares_scaled: row.shares_scaled,
        shares: row.shares,
        original_shares: row.original_shares,
      }) ? '风控缩放' : '',
      成本市值: row.cost_value ?? null,
      持仓市值: row.holding_value ?? null,
      浮动盈亏: row.unrealized_pnl ?? null,
      浮动盈亏比: row.unrealized_pnl_pct ?? null,
      净值: row.nv ?? null,
      合计仓位: row.position_ratio ?? null,
    }))
  }
  return (currentHoldingViewRows.value as DailyHoldingRow[]).map(row => ({
    日期: dateKey,
    视图: holdingsCurrentViewLabel(safeView),
    槽位: String(row.slot || ''),
    股票代码: String(row.code || ''),
    股票名称: String(row.name || ''),
    方向: holdingDirectionLabel(row.dir),
    收盘价: row.close ?? null,
    成本价: row.cost_price ?? null,
    有效股数: row.shares ?? null,
    原始股数: row.original_shares ?? null,
    股数说明: holdingSharesScaled(row) ? '风控缩放' : '',
    成本市值: row.cost_value ?? null,
    持仓市值: row.holding_value ?? null,
    浮动盈亏: row.unrealized_pnl ?? null,
    浮动盈亏比: row.unrealized_pnl_pct ?? null,
    净值: row.nv ?? null,
    仓位: row.effective_position_ratio ?? row.utilization_rate ?? null,
  }))
}

function csvEscapeCell(value: unknown): string {
  const text = String(value ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

const HTML_ESCAPE_MAP: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

function htmlEscapeCell(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, char => HTML_ESCAPE_MAP[char] || char)
}

function downloadTextFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType })
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => window.URL.revokeObjectURL(url), 0)
}

function safeDownloadName(value: string): string {
  return (value || 'strategy').replace(/[<>:"/\\|?*\x00-\x1F]+/g, '_')
}

function filterLedgerRows(rows: TableRow[], queryValue: string): TableRow[] {
  const query = String(queryValue || '').trim().toLowerCase()
  if (!query) return rows
  return rows.filter(row => Object.values(row).some(value => String(value ?? '').toLowerCase().includes(query)))
}

function ledgerRowValue(row: TableRow, keys: string[]): unknown {
  for (const key of keys) {
    const value = row[key]
    if (value !== null && value !== undefined && String(value).trim()) return value
  }
  return null
}

function ledgerRowDate(row: TableRow): string {
  return normalizeDateKey(ledgerRowValue(row, ['日期', '成交日期', 'trade_date', 'date', 'timestamp', 'datetime']))
}

function ledgerRowDirection(row: TableRow): 'buy' | 'sell' | 'other' {
  const value = String(ledgerRowValue(row, ['方向', '成交方向', 'direction', 'side', 'action']) ?? '').trim().toLowerCase()
  if (value.includes('买') || value === 'buy') return 'buy'
  if (value.includes('卖') || value === 'sell') return 'sell'
  return 'other'
}

function ledgerPanelSummary(label: string, visible: number, total: number): string {
  return visible === total ? `${label}：${total} 条` : `${label}：${visible}/${total} 条`
}

function buildTableCsv(rows: ReadonlyArray<Record<string, unknown>>, columnKeys?: string[]): string {
  if (!rows.length) return ''
  const columns = columnKeys?.length ? columnKeys : Object.keys(rows[0])
  return `\uFEFF${[
    columns.map(csvEscapeCell).join(','),
    ...rows.map(row => columns.map(column => csvEscapeCell(row[column])).join(',')),
  ].join('\r\n')}`
}

function buildHoldingsCsv(rows: Array<Record<string, string | number | null>>): string {
  return buildTableCsv(rows)
}

function buildHoldingsExcelHtml(rows: Array<Record<string, string | number | null>>): string {
  if (!rows.length) return ''
  const columns = Object.keys(rows[0])
  return `
    <html xmlns:o="urn:schemas-microsoft-com:office:office"
          xmlns:x="urn:schemas-microsoft-com:office:excel"
          xmlns="http://www.w3.org/TR/REC-html40">
      <head>
        <meta charset="UTF-8">
      </head>
      <body>
        <table>
          <thead>
            <tr>${columns.map(column => `<th>${htmlEscapeCell(column)}</th>`).join('')}</tr>
          </thead>
          <tbody>
            ${rows.map(row => `
              <tr>${columns.map(column => `<td>${htmlEscapeCell(row[column])}</td>`).join('')}</tr>
            `).join('')}
          </tbody>
        </table>
      </body>
    </html>`.trim()
}

function exportFocusedHoldings(format: 'csv' | 'xls') {
  const dateKey = String(focusDate.value || '').trim()
  const rows = buildFocusedHoldingsExportRows(dateKey)
  if (!dateKey || !rows.length) return
  const strategyName = safeDownloadName(props.name || 'strategy')
  const viewSuffix = effectiveHoldingsView.value
  if (format === 'xls') {
    downloadTextFile(
      `${strategyName}_daily_holdings_${dateKey}_${viewSuffix}.xls`,
      buildHoldingsExcelHtml(rows),
      'application/vnd.ms-excel;charset=utf-8;',
    )
    return
  }
  downloadTextFile(
    `${strategyName}_daily_holdings_${dateKey}_${viewSuffix}.csv`,
    buildHoldingsCsv(rows),
    'text/csv;charset=utf-8',
  )
}

function exportExecutionRecordsCsv() {
  const rows = filteredExecutionRows.value
  if (!rows.length) return
  const strategyName = safeDownloadName(props.name || 'strategy')
  const columns = executionColumns.value.map(column => column.key)
  downloadTextFile(
    `${strategyName}_executions.csv`,
    buildTableCsv(rows, columns),
    'text/csv;charset=utf-8',
  )
}

function exportOrderRecordsCsv() {
  const rows = filteredOrderRows.value
  if (!rows.length) return
  const strategyName = safeDownloadName(props.name || 'strategy')
  const columns = orderColumns.value.map(column => column.key)
  downloadTextFile(
    `${strategyName}_orders.csv`,
    buildTableCsv(rows, columns),
    'text/csv;charset=utf-8',
  )
}

function resetHoldingsHistoryFilters() {
  holdingsHistorySearchInput.value = ''
  holdingsHistorySearch.value = ''
  holdingsSlotFilter.value = 'all'
  holdingsDirectionFilter.value = 'all'
}

function holdingHistoryRowKey(row: TableRow, index: number): string {
  return [row.date, row.slot, row.stock, row.direction, index].map(value => String(value ?? '')).join('-')
}

function buildReturnMetricNote(): string {
  const monthlyTrend = metrics.value?.monthly_trend
  if (Array.isArray(monthlyTrend) && monthlyTrend.length) {
    const latest = monthlyTrend[monthlyTrend.length - 1]
    const period = String(latest?.period || '').trim()
    return `${period || '最近月'} ${formatPercent(latest?.return)}`
  }
  return `累计 ${formatPercent(fullMetricSnapshot.value.cum_return)}`
}

function buildDrawdownMetricNote(): string {
  const endDate = readString(metrics.value?.max_drawdown_end_date)
  const recoveryDays = readNumber(metrics.value?.max_dd_recovery_days)
  const recoveryText = recoveryDays == null ? '未恢复' : `${formatInteger(recoveryDays)} 天恢复`
  return endDate ? `${endDate} · ${recoveryText}` : recoveryText
}

function buildSharpeMetricNote(value: unknown = fullMetricSnapshot.value.sharpe): string {
  const sharpe = readNumber(value)
  if (sharpe == null) return '等待净值波动率样本'
  if (sharpe >= 2) return '评级：卓越'
  if (sharpe >= 1.5) return '评级：优秀'
  if (sharpe >= 1) return '评级：良好'
  if (sharpe >= 0.5) return '评级：一般'
  return '评级：偏弱'
}

function buildWinRateMetricNote(): string {
  const winRate = readNumber(metrics.value?.win_rate) ?? entry.value.win_rate
  const totalTrades = readNumber(metrics.value?.total_trades) ?? entry.value.trade_count
  if (winRate == null || totalTrades == null) return '等待交易样本'
  const wins = Math.round(winRate * totalTrades)
  return `${wins}/${Math.round(totalTrades)} 笔盈利`
}

const detailPageContext = reactive({
  analysis,
  review,
  reviewDataLoading,
  reviewDataError,
  supportingDataLoading,
  strategyLogicItems,
  executionConstraintGroups,
  strategyRuleProvenance,
  strategyTradeWorkflow,
  strategyIndicators,
  researchScore,
  researchScoreClass,
  researchFactCards,
  displayResearchDiagnostics,
  researchWarnings,
  marketStateBars,
  overviewExecutionState,
  overviewExecutionFacts,
  latestSignalData,
  latestSignalCards,
  overviewExposureFacts,
  overviewExposureRows,
  latestHoldingDate,
  activeRange,
  activeRangeOption,
  visibleDateRangeText,
  visibleNetValue,
  performanceIntervalMetrics,
  performanceMetricCells,
  isResearchMode,
  expandedPanels,
  scoreDetailsSummary,
  scoreComponentRows,
  scoreComponentColumns: SCORE_COMPONENT_COLUMNS,
  returnHeatmapSummary,
  marketStateSummary,
  marketStateRows,
  marketStateColumns: MARKET_STATE_COLUMNS,
  yearlyPerformanceSummary,
  researchYearlyRows,
  researchYearlyColumns: RESEARCH_YEARLY_COLUMNS,
  visibleTradeRecordsForDistribution,
  holdingsStatusText,
  holdingsDisplayMode,
  holdingsCurrentView,
  effectiveHoldingsView,
  holdingsViewOptions,
  showHoldingsViewToggle,
  showHoldingsHistory,
  showHoldingsExport,
  focusDate,
  holdingsDates,
  canShiftBackward,
  canShiftForward,
  holdingsSummaryCards,
  holdingsCurrentNote,
  canExportFocusedHoldings,
  currentHoldingColumns,
  currentHoldingDisplayRows,
  dailyTradeCards,
  dailyTradeColumns,
  dailyTradeRows,
  holdingsHistoryNote,
  holdingsHistorySearchInput,
  holdingsSlotFilter,
  holdingsSlotOptions,
  holdingsDirectionFilter,
  holdingHistoryDisplayRows,
  holdingHistoryEmptyText,
  holdingHistoryPanelSummary,
  holdingsHeatmapSummary,
  flattenedHoldings,
  holdingHistoryColumns: HOLDING_HISTORY_COLUMNS,
  reviewMetricCards,
  reviewStockRows,
  reviewStocksSummary,
  reviewStockColumns: REVIEW_STOCK_COLUMNS,
  ledgerDateRangeText,
  ledgerSummaryCards,
  executionPreviewSummary,
  executionPanelSummary,
  executionColumns,
  latestExecutionRows,
  executionRows,
  filteredExecutionRows,
  executionSearch,
  canExportExecutionCsv,
  orderPanelSummary,
  orderColumns,
  orderRows,
  filteredOrderRows,
  orderSearch,
  canExportOrderCsv,
  ledgerPageSize: LEDGER_PAGE_SIZE,
  getLoadToken: () => loadToken,
  setPanelExpanded: (panelId: string, expanded: boolean) => {
    setPanelExpanded(panelId as DetailPanelId, expanded)
  },
  handleHoldingHistoryPanelToggle,
  shiftFocus,
  normalizeHoldingsCurrentView,
  scrollToSection,
  openAllExecutionRecords,
  setDetailViewMode,
  loadReviewData,
  exportFocusedHoldings,
  exportExecutionRecordsCsv,
  exportOrderRecordsCsv,
  resetHoldingsHistoryFilters,
  holdingHistoryRowKey,
  formatSignalItem,
  formatPlainNumber,
  formatPercent,
  metricTrendClass,
})

provide(
  DETAIL_PAGE_CONTEXT_KEY,
  detailPageContext as unknown as DetailPageContext,
)

</script>

<template>
  <section
    class="detail-layout research-detail-page strategy-demo-page result-detail strategy-workbench-v2"
    :class="{
      'has-backtest-note': Boolean(backtestActionMessage),
      'is-research-mode': isResearchMode,
    }"
  >
    <section v-if="loading" class="strategy-detail-state" aria-live="polite" aria-busy="true">
      <div class="strategy-loading-mark" aria-hidden="true"></div>
      <div>
        <strong>正在载入回测结果</strong>
        <span>正在汇总净值、指标与研究数据...</span>
      </div>
      <div class="strategy-loading-grid" aria-hidden="true">
        <i v-for="index in 6" :key="index"></i>
      </div>
    </section>

    <section v-else-if="error" class="strategy-detail-state strategy-detail-error" role="alert">
      <strong>策略详情加载失败</strong>
      <span>{{ error }}</span>
      <div class="strategy-state-actions">
        <a class="secondary-btn" href="/"><ArrowLeft :size="16" aria-hidden="true" />返回策略库</a>
        <button class="primary-btn" type="button" @click="loadPage"><RefreshCw :size="16" aria-hidden="true" />重新加载</button>
      </div>
    </section>

    <template v-else>
      <header class="research-topbar result-detail-header">
        <div class="detail-breadcrumb" aria-label="面包屑">
          <a class="breadcrumb-home" href="/">
            <Zap class="breadcrumb-brand-icon" :size="16" fill="currentColor" aria-hidden="true" />
            <span class="breadcrumb-label-desktop">策略库</span>
            <span class="breadcrumb-label-mobile">急速回测</span>
          </a>
          <span class="breadcrumb-separator">/</span>
          <strong>{{ pageTitle }}</strong>
        </div>

        <div class="research-topbar-actions">
          <a class="strategy-switcher" href="/" title="返回策略库切换策略" aria-label="切换策略">
            <Layers :size="16" aria-hidden="true" />
            <span>切换策略</span>
            <ChevronRight :size="16" aria-hidden="true" />
          </a>
          <div class="detail-view-mode-control topbar-view-mode-control" role="group" aria-label="详情视图模式">
            <button
              v-for="option in detailViewModeOptions"
              :key="option.value"
              class="detail-view-mode-button"
              type="button"
              :class="{ active: detailViewMode === option.value }"
              :aria-pressed="detailViewMode === option.value"
              :aria-label="`${option.label}模式`"
              :title="`${option.label}模式`"
              @click="setDetailViewMode(option.value)"
            >
              <Activity v-if="option.value === 'simple'" :size="14" aria-hidden="true" />
              <TableProperties v-else :size="14" aria-hidden="true" />
              {{ option.label }}
            </button>
          </div>
          <label class="research-date-range" title="选择收益观察区间">
            <CalendarDays :size="16" aria-hidden="true" />
            <span class="research-date-range-copy">
              <strong>收益观察区间 · {{ activeRangeOption.label }}</strong>
              <small>{{ visibleDateRangeText }}</small>
            </span>
            <select
              :value="activeRange"
              aria-label="收益观察区间"
              @change="setActiveRange(($event.target as HTMLSelectElement).value as DetailRangeId)"
            >
              <option v-for="option in DETAIL_RANGE_OPTIONS" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
          </label>
          <button class="secondary-btn icon-btn command-icon command-refresh" type="button" title="刷新数据" aria-label="刷新数据" @click="loadPage">
            <RefreshCw :size="18" aria-hidden="true" />
          </button>
          <a class="secondary-btn icon-btn command-icon command-download" :href="strategyReportUrl" target="_blank" rel="noreferrer" title="查看报告（新窗口）" aria-label="查看报告（新窗口）">
            <ReceiptText :size="18" aria-hidden="true" />
          </a>
          <button class="primary-btn rerun-command" type="button" title="按策略默认完整区间重新回测" aria-label="按策略默认完整区间重新回测" :disabled="backtestActionPending" @click="rerunCurrentStrategy">
            <RefreshCw v-if="backtestActionPending" :size="16" class="is-spinning" aria-hidden="true" />
            <Play v-else :size="16" fill="currentColor" aria-hidden="true" />
            {{ rerunButtonText }}
          </button>
        </div>
        <p v-if="backtestActionMessage" class="backtest-action-note" :class="backtestActionTone" aria-live="polite">{{ backtestActionMessage }}</p>
      </header>

      <div class="result-report">
        <div class="research-main-column main-content result-report-main">
          <section id="overview" class="strategy-identity-band" tabindex="-1" aria-labelledby="strategy-detail-title">
            <div class="strategy-identity-title-row">
              <h1 id="strategy-detail-title">{{ pageTitle }}</h1>
              <code>{{ entry.name }}</code>
              <span class="status-pill" :class="detailStatusClass">
                <TriangleAlert v-if="detailStatusClass === 'status-failed'" :size="14" aria-hidden="true" />
                <Info v-else-if="detailStatusClass === 'status-no-signal' || detailStatusClass === 'status-idle'" :size="14" aria-hidden="true" />
                <CircleCheck v-else :size="14" aria-hidden="true" />
                {{ entry.status_label }}
              </span>
              <div class="detail-view-mode-control identity-view-mode-control" role="group" aria-label="详情视图模式">
                <button
                  v-for="option in detailViewModeOptions"
                  :key="option.value"
                  class="detail-view-mode-button"
                  type="button"
                  :class="{ active: detailViewMode === option.value }"
                  :aria-pressed="detailViewMode === option.value"
                  :title="`${option.label}模式`"
                  @click="setDetailViewMode(option.value)"
                >
                  <Activity v-if="option.value === 'simple'" :size="14" aria-hidden="true" />
                  <TableProperties v-else :size="14" aria-hidden="true" />
                  {{ option.label }}
                </button>
              </div>
            </div>
            <div class="strategy-identity-meta">
              <span v-for="(item, index) in strategyMetaItems" :key="item.label">
                <CircleDollarSign v-if="index === 0" :size="17" aria-hidden="true" />
                <Bookmark v-else-if="index === 1" :size="17" aria-hidden="true" />
                <Layers v-else-if="index === 2" :size="17" aria-hidden="true" />
                <CalendarDays v-else :size="17" aria-hidden="true" />
                <em>{{ item.label }}</em><strong :title="item.value">{{ item.value }}</strong>
              </span>
            </div>
            <p class="strategy-identity-description">{{ strategyDescription }}</p>
          </section>

          <section class="strategy-showcase-grid" aria-label="全周期净值与核心表现">
            <NetValueChartPanel
              class="showcase-chart-panel"
              :data="visibleNetValue"
              :baseline-value="activeRange === 'all' ? 1 : null"
              :focus-date="showcaseFocusDate"
              title="策略净值走势"
              :note="`${activeRangeOption.label} · ${visibleDateRangeText} · 策略、基准、超额与回撤。`"
              :show-controls="false"
              :show-data-zoom="true"
              variant="workbench"
              @focus-date="showcaseFocusDate = $event"
            />

            <section class="panel showcase-summary-panel" :class="researchConclusionTone">
              <header class="panel-head showcase-summary-head">
                <div>
                  <span class="showcase-eyebrow">全周期表现</span>
                  <h2>{{ researchConclusion }}</h2>
                  <p class="panel-note">{{ researchConclusionNote }}</p>
                </div>
                <BadgeCheck v-if="researchConclusionTone === 'is-positive'" :size="20" aria-hidden="true" />
                <TriangleAlert v-else-if="researchConclusionTone === 'is-caution' || researchConclusionTone === 'is-negative'" :size="20" aria-hidden="true" />
                <Info v-else :size="20" aria-hidden="true" />
              </header>
              <div class="showcase-metric-grid">
                <article v-for="card in decisionMetricCards" :key="card.key">
                  <span>{{ card.label }}</span>
                  <strong :class="card.valueClass">{{ card.value }}</strong>
                  <small>全周期</small>
                </article>
              </div>
              <div class="showcase-actions">
                <button
                  class="secondary-btn showcase-holding-action"
                  type="button"
                  :disabled="!canOpenShowcaseHolding"
                  @click="openShowcaseHolding"
                >
                  <WalletCards :size="16" aria-hidden="true" />
                  查看 {{ showcaseHoldingTargetDate || '该日' }} 持仓
                </button>
                <button class="primary-btn showcase-analysis-action" type="button" @click="scrollToSection('performance')">
                  <ChartNoAxesCombined :size="16" aria-hidden="true" />
                  深入分析
                </button>
              </div>
            </section>
          </section>

          <aside class="workbench-sidebar">
            <a class="workbench-brand" href="/" aria-label="返回急速回测策略库">
              <span><Zap :size="20" fill="currentColor" aria-hidden="true" /></span>
              <strong>急速回测</strong>
            </a>

            <a class="workbench-library-link" href="/">
              <Layers :size="19" aria-hidden="true" />
              <span>策略库</span>
            </a>

            <span class="workbench-nav-label">本地策略</span>
            <nav class="research-main-tabs" aria-label="详情分区">
              <div
                v-for="section in DETAIL_SECTIONS"
                :key="section.id"
                class="research-nav-group"
              >
                <a
                  class="research-main-tab"
                  :href="`#${section.id}`"
                  :class="{ active: activeSection === section.id }"
                  :aria-current="activeSection === section.id && (!activeSubsection || compactNavigation)
                    ? 'location'
                    : undefined"
                  :aria-expanded="isResearchMode
                    && !compactNavigation
                    && detailSubsectionsForSection(section.id).length
                    ? activeSection === section.id
                    : undefined"
                  :aria-controls="isResearchMode
                    && !compactNavigation
                    && detailSubsectionsForSection(section.id).length
                    ? `detail-subnav-${section.id}`
                    : undefined"
                  @click.prevent="scrollToSection(section.id)"
                >
                  <Activity v-if="section.id === 'overview'" :size="19" aria-hidden="true" />
                  <ChartNoAxesCombined v-else-if="section.id === 'performance'" :size="19" aria-hidden="true" />
                  <WalletCards v-else-if="section.id === 'holdings'" :size="19" aria-hidden="true" />
                  <ListChecks v-else-if="section.id === 'review'" :size="19" aria-hidden="true" />
                  <ReceiptText v-else :size="19" aria-hidden="true" />
                  <span>
                    <strong>{{ section.label }}</strong>
                    <small>{{ section.note }}</small>
                  </span>
                </a>
                <nav
                  v-if="isResearchMode
                    && !compactNavigation
                    && detailSubsectionsForSection(section.id).length"
                  v-show="activeSection === section.id"
                  :id="`detail-subnav-${section.id}`"
                  class="research-subnav"
                  :aria-label="`${section.label}二级导航`"
                >
                  <a
                    v-for="subsection in detailSubsectionsForSection(section.id)"
                    :key="subsection.id"
                    class="research-subnav-link"
                    :class="{ active: activeSubsection === subsection.id }"
                    :href="`#${subsection.id}`"
                    :aria-current="activeSubsection === subsection.id ? 'location' : undefined"
                    @click.prevent="scrollToSubsection(subsection.id)"
                  >
                    {{ subsection.label }}
                  </a>
                </nav>
              </div>
            </nav>

            <footer class="workbench-sidebar-footer">
              <span><i></i>{{ strategyCacheLabel }}</span>
              <small>更新于 {{ detailCreatedDate || '-' }}</small>
            </footer>
          </aside>

          <div id="detail-workspace" class="detail-content-shell research-content-shell">
            <div v-if="coreDataWarning" class="strategy-data-notice warning" role="alert">
              <span>{{ coreDataWarning }}</span>
              <button class="secondary-btn" type="button" @click="loadPage">
                <RefreshCw :size="14" aria-hidden="true" />重试核心数据
              </button>
            </div>
            <div
              v-if="supportingDataLoading"
              class="strategy-data-notice"
              aria-live="polite"
            >
              <span class="strategy-data-spinner" aria-hidden="true"></span>
              正在载入持仓与交易数据...
            </div>
            <div v-else-if="supportingDataError" class="strategy-data-notice danger" role="alert">
              <span>{{ supportingDataError }}</span>
              <button class="secondary-btn" type="button" @click="retrySupportingData">
                <RefreshCw :size="14" aria-hidden="true" />重试明细
              </button>
            </div>
            <div class="detail-section-stack">
          <DetailOverviewSection />

          <DetailPerformanceSection />

          <DetailHoldingsSection />

          <DetailReviewSection />

          <DetailLedgerSection />
            </div>
          </div>
        </div>

      </div>
    </template>
  </section>
</template>

<style src="./strategy-detail-workbench.css"></style>
