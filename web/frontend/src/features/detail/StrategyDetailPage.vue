<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch, watchEffect } from 'vue'
import {
  Activity,
  ArrowLeft,
  BadgeCheck,
  Bookmark,
  CalendarDays,
  ChartNoAxesCombined,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  CircleDollarSign,
  Info,
  Layers,
  ListChecks,
  Play,
  RefreshCw,
  ReceiptText,
  ShieldCheck,
  TableProperties,
  TriangleAlert,
  WalletCards,
  Zap,
} from '@lucide/vue'
import { fetchBacktestStatus, startBacktestRun } from '../../api/backtest'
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
import PanelSummaryCard from '../../components/PanelSummaryCard.vue'
import DataTable from '../../components/DataTable.vue'
import CollapsiblePanel from './components/CollapsiblePanel.vue'
import DetailSectionHeader from './components/DetailSectionHeader.vue'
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
import type {
  BacktestProgress,
  BacktestRunResult,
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
  TableRow,
  TradesPayload,
} from '../../types/library'

const NetValueChartPanel = defineAsyncComponent(() => import('../../components/NetValueChartPanel.vue'))
const DrawdownChartPanel = defineAsyncComponent(() => import('../../components/DrawdownChartPanel.vue'))
const ReturnHeatmapPanel = defineAsyncComponent(() => import('../../components/ReturnHeatmapPanel.vue'))
const HoldingsHeatmapPanel = defineAsyncComponent(() => import('../../components/HoldingsHeatmapPanel.vue'))
const TradeDistributionPanel = defineAsyncComponent(() => import('../../components/TradeDistributionPanel.vue'))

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

interface CurveMetricSnapshot {
  cum_return: number | null
  max_drawdown: number | null
  ann_return: number | null
  sharpe: number | null
  ann_volatility: number | null
  sortino: number | null
  information_ratio: number | null
}

interface StrategyLogicItem {
  label: string
  value: string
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

const TRADING_DAYS_PER_YEAR = 250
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
const backtestActionPending = ref(false)
const backtestActionMessage = ref('')
const supportingDataLoading = ref(false)
const supportingDataError = ref('')
const reviewDataLoading = ref(false)
const reviewDataError = ref('')
const coreDataWarning = ref('')
let detailBacktestPollTimer: number | null = null
let detailBacktestStatusRequestPending = false
let detailBacktestTrackingActive = false
let trackedDetailBacktestTaskId = ''
const handledDetailBacktestResultKeys = new Set<string>()
const loadedDetailBacktestResultKeys = new Set<string>()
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
  return readString(catalogEntry.buy_logic)
    || readString(catalogEntry.summary)
    || '当前策略尚未提供研究摘要。'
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
  const positionText = readString(catalogEntry.position_text)
  const holdingPeriod = readString(catalogEntry.holding_period) || readString(semantics.holding_period)
  const structure = [positionText ? `组合 ${positionText}` : '', holdingPeriod ? `持有 ${holdingPeriod}` : '']
    .filter(Boolean)
    .join(' · ')

  return [
    {
      label: '买入逻辑',
      value: readString(catalogEntry.buy_logic) || readString(catalogEntry.entry) || readString(description.entry),
    },
    {
      label: '卖出逻辑',
      value: readString(catalogEntry.sell_logic) || readString(catalogEntry.exit) || readString(description.exit),
    },
    {
      label: '持仓结构',
      value: structure,
    },
  ].filter(item => item.value)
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

async function rerunCurrentStrategy() {
  if (backtestActionPending.value) return
  backtestActionPending.value = true
  backtestActionMessage.value = ''
  let accepted = false
  try {
    const response = await startBacktestRun({ names: [props.name] })
    if (response.ok) {
      accepted = true
      beginDetailBacktestTracking(response.data?.progress)
      backtestActionMessage.value = '回测任务已提交，正在等待执行结果。'
      ensureDetailBacktestPolling()
      await pollDetailBacktestStatus()
      return
    }
    if (response.status === 409 && response.data?.progress) {
      accepted = true
      const progress = response.data.progress
      beginDetailBacktestTracking(progress)
      const current = String(progress.current || '').trim()
      backtestActionMessage.value = current
        ? `已有回测任务在运行，正在跟踪：${current}`
        : '已有回测任务在运行，正在跟踪任务进度。'
      ensureDetailBacktestPolling()
      await pollDetailBacktestStatus()
      return
    }
    if (response.status === 409) {
      backtestActionMessage.value = '已有回测任务在运行，但未返回可跟踪的任务进度。'
      return
    }
    backtestActionMessage.value = response.data?.error ? `启动失败：${response.data.error}` : '启动回测失败，请稍后重试。'
  } catch (err) {
    backtestActionMessage.value = err instanceof Error ? `启动失败：${err.message}` : '启动回测失败，请稍后重试。'
  } finally {
    if (!accepted) backtestActionPending.value = false
  }
}

function retrySupportingData() {
  void loadSupportingData(loadToken)
  if (activeSection.value === 'review') void loadReviewData(loadToken)
}

function ensureDetailBacktestPolling() {
  if (detailBacktestPollTimer != null) return
  detailBacktestPollTimer = window.setInterval(() => {
    void pollDetailBacktestStatus()
  }, 2000)
}

function stopDetailBacktestPolling() {
  if (detailBacktestPollTimer == null) return
  window.clearInterval(detailBacktestPollTimer)
  detailBacktestPollTimer = null
}

function isFailedBacktestResult(result: BacktestRunResult): boolean {
  const status = String(result.status || '').trim().toLowerCase()
  return status === 'failed' || status === 'config_failed' || status.includes('failed') || Boolean(String(result.error || '').trim())
}

function isSuccessfulBacktestResult(result: BacktestRunResult): boolean {
  const status = String(result.status || '').trim().toLowerCase()
  return status === 'completed' || status === 'cached' || status === 'no_signal'
}

function detailBacktestResultKey(result: BacktestRunResult, index: number): string {
  return [
    index,
    String(result.name || result.module || '').trim(),
    String(result.status || '').trim().toLowerCase(),
    String(result.duration_sec ?? ''),
    String(result.error || '').trim(),
  ].join('|')
}

function beginDetailBacktestTracking(progress?: BacktestProgress | null) {
  detailBacktestTrackingActive = true
  trackedDetailBacktestTaskId = String(progress?.task_id || '').trim()
  handledDetailBacktestResultKeys.clear()
  loadedDetailBacktestResultKeys.clear()
}

function collectNewDetailBacktestResults(progress: BacktestProgress): Array<{ result: BacktestRunResult; key: string }> {
  const taskId = String(progress.task_id || '').trim()
  if (taskId && trackedDetailBacktestTaskId && taskId !== trackedDetailBacktestTaskId) {
    trackedDetailBacktestTaskId = taskId
    handledDetailBacktestResultKeys.clear()
    loadedDetailBacktestResultKeys.clear()
  } else if (taskId && !trackedDetailBacktestTaskId) {
    trackedDetailBacktestTaskId = taskId
  }

  const results = Array.isArray(progress.results) ? progress.results : []
  const fresh: Array<{ result: BacktestRunResult; key: string }> = []
  results.forEach((result, index) => {
    const key = detailBacktestResultKey(result, index)
    if (handledDetailBacktestResultKeys.has(key)) return
    handledDetailBacktestResultKeys.add(key)
    fresh.push({ result, key })
  })
  return fresh
}

function detailBacktestErrorMessage(result: BacktestRunResult): string {
  const errorText = String(result.error || '').trim()
  if (errorText) return errorText
  return String(result.status || '').trim().toLowerCase() === 'config_failed'
    ? '策略配置校验失败。'
    : '回测执行失败，任务未生成可用结果。'
}

function setDetailBacktestResultMessage(result: BacktestRunResult) {
  if (isFailedBacktestResult(result)) {
    backtestActionMessage.value = `回测失败：${detailBacktestErrorMessage(result)}`
    return
  }

  if (!isSuccessfulBacktestResult(result)) {
    const status = String(result.status || '').trim() || '未知状态'
    backtestActionMessage.value = `回测任务已结束，但未确认成功：${status}`
    return
  }

  const noSignal = String(result.status || '').trim().toLowerCase() === 'no_signal'
  backtestActionMessage.value = noSignal
    ? (error.value
      ? '回测完成，但未产生交易信号，因此没有可展示的新结果。'
      : '回测完成，当前区间未产生交易信号。')
    : (error.value
      ? '回测已完成，但最新结果加载失败，请使用“重新加载”重试。'
      : '已加载最新回测结果。')
}

async function refreshDetailBacktestResult(result: BacktestRunResult, key: string) {
  if (!isFailedBacktestResult(result) && !isSuccessfulBacktestResult(result)) return
  backtestActionMessage.value = '回测已完成，正在刷新结果。'
  await loadPage()
  if (!error.value) loadedDetailBacktestResultKeys.add(key)
  setDetailBacktestResultMessage(result)
}

async function finishDetailBacktest(progress: BacktestProgress) {
  stopDetailBacktestPolling()
  detailBacktestTrackingActive = false
  backtestActionPending.value = false

  if (progress.cancelled) {
    const reason = String((progress as BacktestProgress & { error?: string }).error || '').trim()
    backtestActionMessage.value = reason && reason !== 'cancelled'
      ? `回测已取消：${reason}`
      : '回测已取消，当前页面继续保留原结果。'
    return
  }

  const results = Array.isArray(progress.results) ? progress.results : []
  const currentIndex = results.findIndex(result => String(result.name || '').trim() === props.name)
  const currentResult = currentIndex >= 0 ? results[currentIndex] : undefined
  if (!currentResult) {
    backtestActionMessage.value = results.length
      ? '运行中的回测任务已结束，但该任务不包含当前策略。'
      : '回测任务已结束，但未返回当前策略的执行结果。'
    return
  }

  const key = detailBacktestResultKey(currentResult, currentIndex)
  if (!loadedDetailBacktestResultKeys.has(key)) {
    await refreshDetailBacktestResult(currentResult, key)
    return
  }
  setDetailBacktestResultMessage(currentResult)
}

async function pollDetailBacktestStatus() {
  if (detailBacktestStatusRequestPending) return
  detailBacktestStatusRequestPending = true
  try {
    const progress = await fetchBacktestStatus()
    if (progress.running) {
      if (!detailBacktestTrackingActive) beginDetailBacktestTracking(progress)
      const freshResults = collectNewDetailBacktestResults(progress)
      const completed = Number(progress.completed || 0)
      const total = Number(progress.total || 0)
      const current = String(progress.current || '').trim()
      backtestActionPending.value = true
      backtestActionMessage.value = current
        ? `回测中 ${completed}/${total}，当前 ${current}`
        : `回测中 ${completed}/${total}`
      const currentResult = freshResults.find(({ result }) => String(result.name || '').trim() === props.name)
      if (currentResult) await refreshDetailBacktestResult(currentResult.result, currentResult.key)
      return
    }
    if (!detailBacktestTrackingActive) return
    collectNewDetailBacktestResults(progress)
    await finishDetailBacktest(progress)
  } catch {
    backtestActionMessage.value = '回测状态同步失败，正在重试。'
  } finally {
    detailBacktestStatusRequestPending = false
  }
}

function sliceNetValuePayload(payload: NetValuePayload | null, startDate: string): NetValuePayload | null {
  if (!payload) return null
  const dates = Array.isArray(payload.dates) ? payload.dates.map(String) : []
  if (!dates.length || !startDate) return payload
  const startIndex = dates.findIndex(date => date >= startDate)
  if (startIndex <= 0) return payload
  return {
    ...payload,
    dates: dates.slice(startIndex),
    net_value: sliceNumberArray(payload.net_value, startIndex),
    benchmark_net_value: sliceNumberArray(payload.benchmark_net_value, startIndex),
    excess_net_value: sliceNumberArray(payload.excess_net_value, startIndex),
  }
}

function trimNetValuePayloadEnd(payload: NetValuePayload | null, endDate: string): NetValuePayload | null {
  if (!payload || !endDate) return payload
  const dates = Array.isArray(payload.dates) ? payload.dates.map(String) : []
  if (!dates.length || dates[dates.length - 1] <= endDate) return payload

  let endIndex = dates.length - 1
  while (endIndex >= 0 && dates[endIndex] > endDate) endIndex -= 1
  if (endIndex < 0) return payload

  const endExclusive = endIndex + 1
  return {
    ...payload,
    dates: dates.slice(0, endExclusive),
    net_value: sliceNumberArrayEnd(payload.net_value, endExclusive),
    benchmark_net_value: sliceNumberArrayEnd(payload.benchmark_net_value, endExclusive),
    excess_net_value: sliceNumberArrayEnd(payload.excess_net_value, endExclusive),
  }
}

function sliceNumberArray(values: number[] | undefined, startIndex: number): number[] | undefined {
  if (!Array.isArray(values)) return values
  return values.slice(startIndex)
}

function sliceNumberArrayEnd(values: number[] | undefined, endExclusive: number): number[] | undefined {
  if (!Array.isArray(values)) return values
  return values.slice(0, endExclusive)
}

function computeCurveMetrics(
  payload: NetValuePayload | null,
  initialValue: number | null = null,
): CurveMetricSnapshot {
  const values = Array.isArray(payload?.net_value)
    ? payload.net_value.map(Number).filter(value => Number.isFinite(value) && value > 0)
    : []
  if (values.length < 2) {
    return {
      cum_return: null,
      max_drawdown: null,
      ann_return: null,
      sharpe: null,
      ann_volatility: null,
      sortino: null,
      information_ratio: null,
    }
  }

  const first = values[0]
  const last = values[values.length - 1]
  const normalizedInitialValue = Number(initialValue)
  const hasInitialValue = Number.isFinite(normalizedInitialValue) && normalizedInitialValue > 0
  const baseline = hasInitialValue ? normalizedInitialValue : first
  const cumReturn = baseline > 0 ? (last / baseline) - 1 : null
  let peak = baseline
  let maxDrawdown = 0
  const dailyReturns: number[] = []
  let previous = baseline

  for (const current of values) {
    if (current > peak) peak = current
    if (peak > 0) {
      maxDrawdown = Math.max(maxDrawdown, 1 - (current / peak))
    }
    if (previous > 0) {
      const dailyReturn = (current / previous) - 1
      if (Number.isFinite(dailyReturn)) dailyReturns.push(dailyReturn)
    }
    previous = current
  }

  const periodCount = hasInitialValue ? values.length : values.length - 1
  const annualReturn = baseline > 0 && last > 0
    ? Math.pow(last / baseline, TRADING_DAYS_PER_YEAR / Math.max(1, periodCount)) - 1
    : null
  const sharpe = computeAnnualizedSharpe(dailyReturns)
  const annVolatility = computeAnnualizedVolatility(dailyReturns)
  const sortino = computeAnnualizedSortino(dailyReturns)
  const benchmarkValues = Array.isArray(payload?.benchmark_net_value)
    ? payload.benchmark_net_value.map(Number).filter(value => Number.isFinite(value) && value > 0)
    : []
  const informationRatio = benchmarkValues.length === values.length
    ? computeAnnualizedInformationRatio(
      dailyReturns,
      computeDailyReturns(benchmarkValues, hasInitialValue ? normalizedInitialValue : null),
    )
    : null

  return {
    cum_return: cumReturn,
    max_drawdown: maxDrawdown,
    ann_return: Number.isFinite(annualReturn) ? annualReturn : null,
    sharpe,
    ann_volatility: annVolatility,
    sortino,
    information_ratio: informationRatio,
  }
}

function computeAnnualizedSharpe(values: number[]): number | null {
  if (values.length < 2) return null
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  const variance = values.reduce((sum, value) => sum + ((value - mean) ** 2), 0) / values.length
  const std = Math.sqrt(variance)
  if (!Number.isFinite(std) || std <= 0) return null
  return (mean / std) * Math.sqrt(TRADING_DAYS_PER_YEAR)
}

function computeDailyReturns(values: number[], initialValue: number | null = null): number[] {
  const returns: number[] = []
  const normalizedInitialValue = Number(initialValue)
  const hasInitialValue = Number.isFinite(normalizedInitialValue) && normalizedInitialValue > 0
  let previous = hasInitialValue ? normalizedInitialValue : values[0]
  const startIndex = hasInitialValue ? 0 : 1
  for (let index = startIndex; index < values.length; index += 1) {
    if (previous > 0) {
      const value = (values[index] / previous) - 1
      if (Number.isFinite(value)) returns.push(value)
    }
    previous = values[index]
  }
  return returns
}

function computeAnnualizedVolatility(values: number[]): number | null {
  if (values.length < 2) return null
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  const variance = values.reduce((sum, value) => sum + ((value - mean) ** 2), 0) / values.length
  const volatility = Math.sqrt(variance) * Math.sqrt(TRADING_DAYS_PER_YEAR)
  return Number.isFinite(volatility) ? volatility : null
}

function computeAnnualizedSortino(values: number[]): number | null {
  if (values.length < 2) return null
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  const downsideVariance = values.reduce((sum, value) => sum + (Math.min(0, value) ** 2), 0) / values.length
  const downsideDeviation = Math.sqrt(downsideVariance)
  if (!Number.isFinite(downsideDeviation) || downsideDeviation <= 0) return null
  return (mean / downsideDeviation) * Math.sqrt(TRADING_DAYS_PER_YEAR)
}

function computeAnnualizedInformationRatio(strategyReturns: number[], benchmarkReturns: number[]): number | null {
  const count = Math.min(strategyReturns.length, benchmarkReturns.length)
  if (count < 2) return null
  const activeReturns = strategyReturns.slice(0, count).map((value, index) => value - benchmarkReturns[index])
  return computeAnnualizedSharpe(activeReturns)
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
  stopDetailBacktestPolling()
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
    stopDetailBacktestPolling()
    backtestActionPending.value = false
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

function formatHoldingRatio(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return `${(num * 100).toFixed(2)}%`
}

function formatHoldingShares(value: unknown, scaled = false): string {
  const base = formatInteger(value)
  if (!scaled || base === '-') return base
  return `${base}（风控缩放）`
}

function buildHoldingStockText(codeValue: unknown, nameValue: unknown, pnlValue: unknown): string {
  const code = String(codeValue || '').trim()
  const name = String(nameValue || '').trim()
  const base = [code, name].filter(Boolean).join(' ') || '-'
  const pnl = readNumber(pnlValue)
  if (pnl == null) return base
  if (pnl > 0) return `${base} · 盈利 ${formatSignedMoney(pnl)}`
  if (pnl < 0) return `${base} · 亏损 ${formatSignedMoney(pnl)}`
  return `${base} · 持平 0.00`
}

function buildSlotStockListText(items: unknown, fallbackText: unknown): string {
  if (Array.isArray(items) && items.length) {
    return items.map(item => buildHoldingStockText(
      isRecord(item) ? item.code : '',
      isRecord(item) ? item.name : '',
      isRecord(item) ? item.unrealized_pnl : null,
    )).join('；')
  }
  const fallback = String(fallbackText || '').trim()
  return fallback || '-'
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

function metricTrendClass(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return ''
  if (num > 0) return 'metric-up'
  if (num < 0) return 'metric-down'
  return ''
}

function metricQualityClass(value: unknown, goodThreshold: number, weakThreshold: number): string {
  const num = readNumber(value)
  if (num == null) return ''
  if (num >= goodThreshold) return 'metric-up'
  if (num < weakThreshold) return 'metric-down'
  return ''
}

function scaleMetricProgress(value: unknown, min: number, max: number): number {
  const num = readNumber(value)
  if (num == null || min === max) return 0
  const ratio = (num - min) / (max - min)
  return Math.round(Math.max(0, Math.min(1, ratio)) * 100)
}

function buildReturnTone(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '待评估'
  if (num >= 0.3) return '强收益'
  if (num >= 0.1) return '稳健'
  if (num >= 0) return '温和'
  return '承压'
}

function buildDrawdownTone(value: unknown): string {
  const num = Math.abs(readNumber(value) ?? Number.NaN)
  if (!Number.isFinite(num)) return '待评估'
  if (num < 0.1) return '低风险'
  if (num <= 0.2) return '中风险'
  return '高风险'
}

function buildSharpeTone(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '待评估'
  if (num >= 2) return '卓越'
  if (num >= 1.5) return '优秀'
  if (num >= 1) return '良好'
  if (num >= 0.5) return '一般'
  return '偏弱'
}

function buildWinRateTone(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '待评估'
  if (num >= 0.6) return '高胜率'
  if (num >= 0.5) return '均衡'
  if (num >= 0.45) return '偏低'
  return '低胜率'
}

function buildSampleTone(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '待评估'
  if (num >= 200) return '样本充足'
  if (num >= 50) return '样本可用'
  if (num > 0) return '样本偏少'
  return '无交易'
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

function formatPercent(value: unknown, digits = 2): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return `${(num * 100).toFixed(digits)}%`
}

function formatDrawdown(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return `-${(Math.abs(num) * 100).toFixed(2)}%`
}

function normalizeDrawdownValue(value: unknown): number | null {
  const num = readNumber(value)
  return num == null ? null : Math.abs(num)
}

function formatMoney(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return num.toFixed(2)
}

function formatSignedMoney(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return num > 0 ? `+${num.toFixed(2)}` : num.toFixed(2)
}

function formatCurrencyUnit(value: unknown, digits: number): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return num.toFixed(digits)
}

function formatInteger(value: unknown): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return `${Math.round(num)}`
}

function formatPlainNumber(value: unknown, digits: number): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return num.toFixed(digits)
}

function formatDateText(value: unknown): string {
  const text = String(value || '').trim()
  if (!text) return ''
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return text.replace('T', ' ').slice(0, 10)
}

function formatDateForInput(date: Date): string {
  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  return `${year}-${month}-${day}`
}

function normalizeDateKey(value: unknown): string {
  const text = String(value || '').trim()
  if (!text) return ''
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  const normalized = text.replace('T', ' ').slice(0, 10)
  if (/^\d{4}-\d{2}-\d{2}$/.test(normalized)) return normalized
  const date = new Date(text)
  if (Number.isNaN(date.getTime())) return ''
  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  return `${year}-${month}-${day}`
}

function inferHoldingDays(entryValue: unknown, exitValue: unknown): number {
  const entry = parseLooseDate(entryValue)
  const exit = parseLooseDate(exitValue)
  if (!(entry && exit)) return 0
  const msPerDay = 24 * 60 * 60 * 1000
  return Math.max(0, Math.round((exit.getTime() - entry.getTime()) / msPerDay))
}

function parseLooseDate(value: unknown): Date | null {
  const text = String(value || '').trim()
  if (!text) return null
  const normalized = /^\d{8}$/.test(text)
    ? `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
    : text.replace('T', ' ').slice(0, 10)
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function readString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function readNumber(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function readRateValue(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  const text = String(value || '').trim()
  if (!text) return null
  if (text.endsWith('%')) {
    const parsedPercent = Number(text.slice(0, -1))
    return Number.isFinite(parsedPercent) ? parsedPercent / 100 : null
  }
  const parsed = Number(text)
  return Number.isFinite(parsed) ? parsed : null
}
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
          <section class="detail-section analysis-panel" aria-label="决策总览研究摘要">
            <DetailSectionHeader
              title="决策总览"
              description="全周期研究质量、市场适应性与当前执行状态。"
            >
              <template #icon><Activity :size="19" /></template>
            </DetailSectionHeader>

            <div class="detail-primary-grid">
              <section class="panel risk-card insight-panel overview-risk-panel detail-grid-wide">
                <header class="panel-head">
                  <div>
                    <h2 class="panel-title"><ShieldCheck :size="18" aria-hidden="true" />研究质量与风险</h2>
                    <p class="panel-note">基于全周期样本质量、交易表现与风险标签。</p>
                  </div>
                </header>

                <div v-if="analysis" class="research-panel-body">
                  <div class="risk-score-row">
                    <div>
                      <strong :class="researchScoreClass">{{ formatPlainNumber(researchScore?.value, 1) }}</strong>
                      <span>研究评分</span>
                    </div>
                    <div>
                      <strong :class="researchScoreClass">{{ researchScore?.grade || '-' }}</strong>
                      <span>研究评级</span>
                    </div>
                  </div>

                  <dl class="risk-fact-grid">
                    <div v-for="item in researchFactCards" :key="item.label">
                      <dt>{{ item.label }}</dt>
                      <dd>{{ item.value }}</dd>
                    </div>
                  </dl>

                  <div class="risk-diagnostic-block">
                    <h3>诊断</h3>
                    <div class="risk-diagnostic-list">
                      <div
                        v-for="item in displayResearchDiagnostics"
                        :key="item.code"
                        :class="`diagnostic-${item.severity || 'info'}`"
                      >
                        <TriangleAlert v-if="item.severity === 'danger' || item.severity === 'warning'" :size="16" aria-hidden="true" />
                        <Info v-else :size="16" aria-hidden="true" />
                        <span>{{ item.label }}</span>
                      </div>
                      <div v-for="item in researchWarnings" :key="item.code" class="diagnostic-info">
                        <Info :size="16" aria-hidden="true" />
                        <span>{{ item.label }}</span>
                      </div>
                      <div v-if="!displayResearchDiagnostics.length && !researchWarnings.length" class="diagnostic-ok">
                        <BadgeCheck :size="16" aria-hidden="true" />
                        <span>暂无显著风险标签</span>
                      </div>
                      <div class="diagnostic-ok">
                        <CircleCheck :size="16" aria-hidden="true" />
                        <span>样本数量 {{ analysis.sample_quality?.date_count ? '可用' : '待补充' }}</span>
                      </div>
                    </div>
                  </div>

                </div>
                <div v-else class="empty-state detail-page-feedback">
                  暂无研究分析缓存，请确认策略已完成回测并生成有效净值曲线。
                </div>
              </section>

              <section class="panel overview-regime-panel">
                <header class="panel-head">
                  <div>
                    <h2 class="panel-title"><ChartNoAxesCombined :size="17" aria-hidden="true" />市场适应性</h2>
                    <p class="panel-note">全周期按市场状态拆分收益、超额与回撤。</p>
                  </div>
                </header>
                <div v-if="marketStateBars.length" class="overview-regime-list">
                  <article v-for="item in marketStateBars" :key="item.label" class="overview-regime-row">
                    <div class="overview-regime-heading">
                      <span><i :class="`is-${item.tone}`"></i>{{ item.label }}</span>
                      <small>{{ item.dayCount }} 天 · {{ item.percentage.toFixed(1) }}%</small>
                    </div>
                    <dl class="overview-regime-metrics">
                      <div>
                        <dt>策略收益</dt>
                        <dd :class="metricTrendClass(item.returnValue)">{{ item.returnText }}</dd>
                      </div>
                      <div>
                        <dt>超额收益</dt>
                        <dd>{{ item.excessReturnText }}</dd>
                      </div>
                      <div>
                        <dt>最大回撤</dt>
                        <dd class="metric-down">{{ item.maxDrawdownText }}</dd>
                      </div>
                    </dl>
                    <div class="overview-regime-track" aria-hidden="true">
                      <i :class="`is-${item.tone}`" :style="{ width: `${item.percentage}%` }"></i>
                    </div>
                  </article>
                </div>
                <div v-else class="empty-state detail-page-feedback">暂无市场状态切片。</div>
              </section>

              <section class="panel overview-execution-panel">
                <header class="panel-head">
                  <div>
                    <h2 class="panel-title"><Activity :size="17" aria-hidden="true" />当前执行状态</h2>
                    <p class="panel-note">最新真实持仓日与最近一次买卖信号。</p>
                  </div>
                  <span class="overview-execution-state" :class="overviewExecutionState.tone">
                    {{ overviewExecutionState.label }}
                  </span>
                </header>
                <div v-if="supportingDataLoading" class="overview-holdings-loading">
                  <span class="strategy-data-spinner" aria-hidden="true"></span>正在载入执行状态...
                </div>
                <template v-else>
                  <div class="overview-execution-facts">
                    <article v-for="fact in overviewExecutionFacts" :key="fact.label">
                      <span>{{ fact.label }}</span>
                      <strong :class="fact.valueClass">{{ fact.value }}</strong>
                    </article>
                  </div>
                  <div v-if="latestSignalData.missingCode" class="overview-execution-note">
                    交易记录缺少股票代码列，无法汇总最近信号。
                  </div>
                  <div v-else class="overview-execution-signals">
                    <article v-for="card in latestSignalCards" :key="card.label" :class="card.kind">
                      <span>{{ card.label }}</span>
                      <strong>{{ card.signal.date || '暂无' }}</strong>
                      <small>{{ card.signal.items.slice(0, 3).map(formatSignalItem).join(' / ') || card.emptyText }}</small>
                    </article>
                  </div>
                </template>
              </section>
            </div>

            <section class="panel overview-holdings-panel overview-holdings-wide overview-exposure-snapshot">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title"><WalletCards :size="17" aria-hidden="true" />组合暴露快照</h2>
                  <p class="panel-note">持仓日 {{ latestHoldingDate || '-' }} · 扫描仓位、现金与集中度，不重复完整持仓表。</p>
                </div>
                <button class="secondary-btn" type="button" @click="scrollToSection('holdings')">
                  查看持仓暴露<ChevronRight :size="16" aria-hidden="true" />
                </button>
              </header>
              <div v-if="supportingDataLoading" class="overview-holdings-loading">
                <span class="strategy-data-spinner" aria-hidden="true"></span>正在载入组合暴露...
              </div>
              <div v-else class="overview-exposure-body">
                <div class="overview-exposure-facts">
                  <article v-for="fact in overviewExposureFacts" :key="fact.label">
                    <span>{{ fact.label }}</span>
                    <strong>{{ fact.value }}</strong>
                  </article>
                </div>
                <div v-if="overviewExposureRows.length" class="overview-exposure-list" aria-label="持仓权重前五">
                  <article v-for="row in overviewExposureRows" :key="row.key">
                    <div>
                      <strong>{{ row.label }}</strong>
                      <span>{{ formatPercent(row.weight) }} · {{ row.value }}</span>
                    </div>
                    <div class="overview-exposure-track" aria-hidden="true">
                      <i :style="{ width: `${Math.min(100, row.weight * 100)}%` }"></i>
                    </div>
                  </article>
                </div>
                <div v-else class="empty-state detail-page-feedback">
                  {{ latestHoldingDate ? '最新持仓日为空仓。' : '当前没有可定位的持仓交易日。' }}
                </div>
              </div>
            </section>
          </section>

          <section
            id="performance"
            class="detail-section"
            tabindex="-1"
            aria-label="收益与风险"
          >
            <DetailSectionHeader
              title="收益与风险"
              description="区间收益、回撤路径、交易分布与风险指标。"
            >
              <template #icon><ChartNoAxesCombined :size="19" /></template>
              <template #actions>
                <span class="section-context-chip">{{ activeRangeOption.label }} · {{ visibleDateRangeText }}</span>
              </template>
            </DetailSectionHeader>

            <section class="panel performance-interval-panel performance-interval-wide">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title"><Activity :size="17" aria-hidden="true" />当前区间摘要</h2>
                  <p class="panel-note">{{ visibleDateRangeText }}</p>
                </div>
                <span class="performance-interval-range">{{ activeRangeOption.label }}</span>
              </header>
              <div class="detail-metric-strip">
                <article v-for="item in performanceIntervalMetrics" :key="item.label">
                  <span>{{ item.label }}</span>
                  <strong :class="item.valueClass">{{ item.value }}</strong>
                  <small>{{ item.note }}</small>
                </article>
              </div>
            </section>

            <div
              id="performance-distribution"
              class="detail-primary-grid performance-secondary-grid detail-subsection-anchor"
              tabindex="-1"
            >
              <DrawdownChartPanel
                :data="visibleNetValue"
                :baseline-value="activeRange === 'all' ? 1 : null"
              />

              <TradeDistributionPanel
                :trades="visibleTradeRecordsForDistribution"
                title="交易分布"
              />
            </div>

            <div v-if="isResearchMode" class="detail-drilldown-stack">
            <CollapsiblePanel
              id="performance-risk"
              class="detail-subsection-anchor"
              tabindex="-1"
              title="高级风险指标"
              summary="卡玛、索提诺、信息比率、修复期与交易质量"
              :model-value="expandedPanels.advancedMetrics"
              @update:model-value="setPanelExpanded('advancedMetrics', $event)"
            >
              <div class="detail-metric-strip performance-advanced-metrics">
                <article v-for="item in performanceMetricCells" :key="item.label">
                  <span>{{ item.label }}</span>
                  <strong :class="item.valueClass">{{ item.value }}</strong>
                  <small>{{ item.note }}</small>
                </article>
              </div>
            </CollapsiblePanel>
            <CollapsiblePanel
              title="评分拆解"
              :summary="scoreDetailsSummary"
              :model-value="expandedPanels.scoreDetails"
              @update:model-value="setPanelExpanded('scoreDetails', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <span class="panel-note">评分由收益、回撤、稳定性、交易质量、样本质量与市场状态稳健性加权生成。</span>
                </div>
                <DataTable
                  :columns="SCORE_COMPONENT_COLUMNS"
                  :rows="scoreComponentRows"
                  empty-text="暂无评分拆解。"
                  aria-label="评分拆解"
                  sortable
                  sticky-first-column
                  compact
                />
              </div>
            </CollapsiblePanel>

            <CollapsiblePanel
              id="performance-cycles"
              class="detail-subsection-anchor"
              tabindex="-1"
              title="收益热力图"
              :summary="returnHeatmapSummary"
              :model-value="expandedPanels.returnHeatmap"
              @update:model-value="setPanelExpanded('returnHeatmap', $event)"
            >
              <ReturnHeatmapPanel
                :data="visibleNetValue"
                :baseline-value="activeRange === 'all' ? 1 : null"
                embedded
              />
            </CollapsiblePanel>

            <CollapsiblePanel
              title="市场状态切片"
              :summary="marketStateSummary"
              :model-value="expandedPanels.marketState"
              @update:model-value="setPanelExpanded('marketState', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <span class="panel-note">按基准 20 日趋势切分上涨市、震荡市、下跌市；基准缺失时使用策略净值代用。</span>
                </div>
                <DataTable
                  :columns="MARKET_STATE_COLUMNS"
                  :rows="marketStateRows"
                  empty-text="暂无市场状态切片。"
                  aria-label="市场状态切片"
                  sortable
                  sticky-first-column
                  compact
                />
              </div>
            </CollapsiblePanel>

            <CollapsiblePanel
              title="年度表现"
              :summary="yearlyPerformanceSummary"
              :model-value="expandedPanels.yearlyPerformance"
              @update:model-value="setPanelExpanded('yearlyPerformance', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <span class="panel-note">按净值点所在年度汇总收益、回撤和涨跌日数。</span>
                </div>
                <DataTable
                  :columns="RESEARCH_YEARLY_COLUMNS"
                  :rows="researchYearlyRows"
                  empty-text="暂无可展示的年度表现。"
                  aria-label="年度表现"
                  sortable
                  sticky-first-column
                  compact
                />
              </div>
            </CollapsiblePanel>
            </div>
          </section>

          <section
            id="holdings"
            class="detail-section"
            tabindex="-1"
            aria-label="持仓暴露"
          >
            <DetailSectionHeader
              title="持仓暴露"
              description="账户快照、持仓结构与仓位变化。"
            >
              <template #icon><WalletCards :size="19" /></template>
            </DetailSectionHeader>

            <section
              id="holdings-current"
              class="panel daily-holdings-panel detail-subsection-anchor"
              tabindex="-1"
            >
              <header class="panel-head holdings-panel-head">
                <div>
                  <h2 class="panel-title"><WalletCards :size="17" aria-hidden="true" />每日持仓回看</h2>
                  <p class="panel-note">{{ holdingsStatusText }}</p>
                </div>
                <div class="detail-toolbar holdings-toolbar">
                  <div v-if="showHoldingsViewToggle" class="range-chip-group" role="group" aria-label="持仓汇总方式">
                    <button
                      v-for="option in holdingsViewOptions"
                      :key="option.value"
                      class="toolbar-btn"
                      type="button"
                      :class="{ active: holdingsCurrentView === option.value }"
                      :aria-pressed="holdingsCurrentView === option.value"
                      @click="holdingsCurrentView = normalizeHoldingsCurrentView(option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                  <span class="detail-focus-date">焦点日期：{{ focusDate || '--' }}</span>
                  <select
                    class="backtest-input detail-date-select"
                    :value="focusDate"
                    :disabled="!holdingsDates.length"
                    aria-label="焦点交易日"
                    @change="focusDate = ($event.target as HTMLSelectElement).value"
                  >
                    <option v-for="dateValue in holdingsDates" :key="dateValue" :value="dateValue">
                      {{ dateValue }}
                    </option>
                  </select>
                  <button
                    class="secondary-btn icon-btn"
                    type="button"
                    :disabled="!canShiftBackward"
                    aria-label="上一交易日"
                    title="上一交易日"
                    @click="shiftFocus(-1)"
                  >
                    <ChevronLeft :size="17" aria-hidden="true" />
                  </button>
                  <button
                    class="secondary-btn icon-btn"
                    type="button"
                    :disabled="!canShiftForward"
                    aria-label="下一交易日"
                    title="下一交易日"
                    @click="shiftFocus(1)"
                  >
                    <ChevronRight :size="17" aria-hidden="true" />
                  </button>
                </div>
              </header>

              <div class="detail-subsection">
                <div class="detail-subsection-head">
                  <h3>当日账户摘要</h3>
                  <span class="panel-note">
                    {{ holdingsDisplayMode === 'simple' ? '展示模式聚焦总资产、今日盈亏、持仓盈亏与今日交易。' : '研究模式展示完整账户净值、资产、现金、持仓与盈亏口径。' }}
                  </span>
                </div>
                <div class="detail-metric-strip">
                  <PanelSummaryCard
                    v-for="card in holdingsSummaryCards"
                    :key="card.label"
                    :label="card.label"
                    :value="card.value"
                    :value-class="card.valueClass"
                  />
                </div>
              </div>

              <div class="detail-subsection">
                <div class="detail-subsection-head">
                  <h3>当日持仓</h3>
                  <span class="panel-note">{{ holdingsCurrentNote }}</span>
                </div>
                <div v-if="showHoldingsExport" class="detail-toolbar detail-toolbar-inline detail-toolbar-subsection">
                  <button class="secondary-btn" type="button" :disabled="!canExportFocusedHoldings" @click="exportFocusedHoldings('csv')">导出 CSV</button>
                  <button class="secondary-btn" type="button" :disabled="!canExportFocusedHoldings" @click="exportFocusedHoldings('xls')">导出 Excel</button>
                </div>
                <DataTable
                  :columns="currentHoldingColumns"
                  :rows="currentHoldingDisplayRows"
                  :empty-text="focusDate ? '该交易日没有持仓，视为当日空仓。' : '当前没有可定位的交易日。'"
                  aria-label="当日持仓"
                  sortable
                  column-chooser
                  sticky-first-column
                />
              </div>

              <div class="detail-subsection">
                <div class="detail-subsection-head">
                  <h3>当日交易记录</h3>
                  <span class="panel-note">默认使用逐笔成交账单，已包含风控减仓、加仓与恢复记录。</span>
                </div>
                <div class="detail-metric-strip">
                  <PanelSummaryCard
                    v-for="card in dailyTradeCards"
                    :key="card.label"
                    :label="card.label"
                    :value="card.value"
                  />
                </div>
                <DataTable
                  :columns="dailyTradeColumns"
                  :rows="dailyTradeRows"
                  empty-text="当前焦点日没有逐笔成交记录。"
                  aria-label="当日交易记录"
                  sortable
                  column-chooser
                  sticky-first-column
                />
              </div>

            </section>

            <div v-if="isResearchMode" class="detail-drilldown-stack">
              <CollapsiblePanel
                id="holdings-history"
                class="detail-subsection-anchor"
                tabindex="-1"
                title="按日持仓历史表"
                :summary="holdingHistoryPanelSummary"
                :model-value="expandedPanels.holdingHistory"
                @update:model-value="handleHoldingHistoryPanelToggle"
              >
                <div v-if="showHoldingsHistory" class="detail-subsection single-subsection">
                  <div class="detail-subsection-head compact-head">
                    <span class="panel-note">{{ holdingsHistoryNote }}</span>
                  </div>
                  <div class="detail-toolbar detail-toolbar-inline detail-toolbar-subsection" role="group" aria-label="按日持仓筛选">
                    <label>
                      <span class="sr-only">搜索按日持仓</span>
                      <input
                        v-model="holdingsHistorySearchInput"
                        class="backtest-input holdings-filter-input"
                        type="search"
                        placeholder="搜索日期 / 槽位 / 股票 / 方向"
                      />
                    </label>
                    <label>
                      <span class="sr-only">筛选持仓槽位</span>
                      <select
                        v-model="holdingsSlotFilter"
                        class="backtest-input holdings-filter-select"
                        :disabled="!holdingsSlotOptions.length"
                      >
                        <option value="all">全部槽位</option>
                        <option v-for="slot in holdingsSlotOptions" :key="slot" :value="slot">{{ slot }}</option>
                      </select>
                    </label>
                    <label>
                      <span class="sr-only">筛选持仓方向</span>
                      <select v-model="holdingsDirectionFilter" class="backtest-input holdings-filter-select">
                        <option value="all">全部方向</option>
                        <option value="buy">买入</option>
                        <option value="sell">卖出</option>
                        <option value="hold">持有中</option>
                      </select>
                    </label>
                    <button class="secondary-btn" type="button" @click="resetHoldingsHistoryFilters">清空筛选</button>
                  </div>
                  <DataTable
                    :columns="HOLDING_HISTORY_COLUMNS"
                    :rows="holdingHistoryDisplayRows"
                    :empty-text="holdingHistoryEmptyText"
                    :row-key="holdingHistoryRowKey"
                    :page-size="50"
                    aria-label="按日持仓历史"
                    sortable
                    column-chooser
                    sticky-first-column
                    compact
                  />
                </div>
                <div v-else class="empty-state detail-page-feedback">
                  切换到高级核对后可查看按日持仓历史表。
                </div>
              </CollapsiblePanel>

              <CollapsiblePanel
                id="holdings-heatmap"
                class="detail-subsection-anchor"
                tabindex="-1"
                title="持仓热力图"
                :summary="holdingsHeatmapSummary"
                :model-value="expandedPanels.holdingsHeatmap"
                @update:model-value="setPanelExpanded('holdingsHeatmap', $event)"
              >
                <HoldingsHeatmapPanel :holdings="flattenedHoldings" embedded />
              </CollapsiblePanel>
            </div>
          </section>

          <section
            id="review"
            class="detail-section"
            tabindex="-1"
            aria-label="交易复盘"
          >
            <DetailSectionHeader
              title="交易复盘"
              description="最近信号、交易诊断与个股贡献。"
            >
              <template #icon><ListChecks :size="19" /></template>
            </DetailSectionHeader>

            <div class="detail-primary-grid review-primary-grid">
            <section
              id="review-signals"
              class="panel recent-signals-panel detail-subsection-anchor"
              tabindex="-1"
            >
              <header class="panel-head">
                <div>
                  <h2 class="panel-title"><Activity :size="17" aria-hidden="true" />最近信号</h2>
                  <p class="panel-note">显示最近一次买入信号和卖出信号对应的股票列表。</p>
                </div>
              </header>

              <div v-if="latestSignalData.missingCode" class="empty-state detail-page-feedback">
                交易记录缺少股票代码列，无法汇总最近信号。
              </div>
              <div v-else class="signal-grid">
                <article
                  v-for="card in latestSignalCards"
                  :key="card.label"
                  class="signal-card"
                  :class="card.kind"
                >
                  <div class="signal-card-head">
                    <div>
                      <div class="signal-card-label">{{ card.label }}</div>
                      <div class="signal-card-date">{{ card.signal.date ? `最新日期：${card.signal.date}` : '暂无信号记录' }}</div>
                    </div>
                    <span class="status-pill">{{ card.signal.items.length }} 只</span>
                  </div>
                  <div class="signal-card-note">按最近一次{{ card.label }}日期聚合同一批股票。</div>
                  <div v-if="card.signal.items.length" class="signal-pills">
                    <span
                      v-for="item in card.signal.items"
                      :key="item.code"
                      class="signal-pill"
                    >
                      {{ formatSignalItem(item) }}
                    </span>
                  </div>
                  <div v-else class="signal-empty">{{ card.emptyText }}</div>
                </article>
              </div>
            </section>

            <section
              id="review-holdings"
              class="panel review-panel detail-subsection-anchor"
              tabindex="-1"
            >
              <header class="panel-head">
                <div>
                  <h2 class="panel-title"><ListChecks :size="17" aria-hidden="true" />持仓交易复盘</h2>
                  <p class="panel-note">聚合展示持仓周期、仓位变化与交易贡献。</p>
                </div>
              </header>
              <div v-if="reviewDataLoading" class="overview-holdings-loading" aria-live="polite">
                <span class="strategy-data-spinner" aria-hidden="true"></span>正在载入持仓交易复盘...
              </div>
              <div v-else-if="reviewDataError" class="empty-state detail-page-feedback">
                <span>{{ reviewDataError }}</span>
                <button class="secondary-btn" type="button" @click="loadReviewData(loadToken)">
                  <RefreshCw :size="14" aria-hidden="true" />重试复盘数据
                </button>
              </div>
              <div v-else-if="review" class="research-panel-body">
                <div class="detail-metric-strip">
                  <PanelSummaryCard
                    v-for="card in reviewMetricCards"
                    :key="card.label"
                    :label="card.label"
                    :value="card.value"
                    :value-class="card.valueClass"
                  />
                </div>
              </div>
              <div v-else class="empty-state detail-page-feedback">
                暂无持仓交易复盘数据，请确认交易与每日持仓缓存已生成。
              </div>
            </section>
            </div>

            <section v-if="strategyLogicItems.length" class="panel strategy-logic-panel" aria-labelledby="strategy-logic-title">
              <header class="panel-head">
                <div>
                  <h2 id="strategy-logic-title" class="panel-title"><ListChecks :size="17" aria-hidden="true" />交易逻辑</h2>
                  <p class="panel-note">策略定义中的市场范围、入场条件、退出规则与排序依据。</p>
                </div>
              </header>
              <dl class="strategy-logic-list">
                <div v-for="item in strategyLogicItems" :key="item.label">
                  <dt>{{ item.label }}</dt>
                  <dd>{{ item.value }}</dd>
                </div>
              </dl>
            </section>

            <div v-if="isResearchMode" class="detail-drilldown-stack">
              <CollapsiblePanel
                id="review-stocks"
                class="detail-subsection-anchor"
                tabindex="-1"
                title="股票复盘 Top 30"
                :summary="reviewStocksSummary"
                :model-value="expandedPanels.reviewStocks"
                @update:model-value="setPanelExpanded('reviewStocks', $event)"
              >
                <div class="detail-subsection single-subsection">
                  <div class="detail-subsection-head compact-head">
                    <span class="panel-note">按总盈亏绝对值排序，便于快速定位主要贡献与拖累。</span>
                  </div>
                  <DataTable
                    :columns="REVIEW_STOCK_COLUMNS"
                    :rows="reviewStockRows"
                    empty-text="暂无可复盘的持仓股票。"
                    aria-label="股票复盘前三十"
                    sortable
                    column-chooser
                    sticky-first-column
                    compact
                  />
                </div>
              </CollapsiblePanel>
            </div>
          </section>

          <section
            id="details"
            class="detail-section"
            tabindex="-1"
            aria-label="成交账单"
          >
            <DetailSectionHeader
              title="成交账单"
              description="逐笔成交、订单流水与核对入口。"
            >
              <template #icon><ReceiptText :size="19" /></template>
            </DetailSectionHeader>

            <section
              id="details-summary"
              class="panel ledger-summary-panel detail-subsection-anchor"
              tabindex="-1"
            >
              <header class="panel-head">
                <div>
                  <h2 class="panel-title"><ReceiptText :size="17" aria-hidden="true" />账单概览</h2>
                  <p class="panel-note">{{ ledgerDateRangeText }}</p>
                </div>
              </header>
              <div class="detail-metric-strip">
                <PanelSummaryCard
                  v-for="card in ledgerSummaryCards"
                  :key="card.label"
                  :label="card.label"
                  :value="card.value"
                />
              </div>
            </section>

            <section v-if="!isResearchMode" class="panel ledger-preview-panel">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title"><ListChecks :size="17" aria-hidden="true" />最近成交</h2>
                  <p class="panel-note">{{ executionPreviewSummary }}</p>
                </div>
                <button class="secondary-btn ledger-preview-action" type="button" @click="openAllExecutionRecords">
                  查看全部成交<ChevronRight :size="16" aria-hidden="true" />
                </button>
              </header>
              <DataTable
                :columns="executionColumns"
                :rows="latestExecutionRows"
                :empty-text="supportingDataLoading ? '正在加载逐笔成交记录...' : '暂无逐笔成交记录。'"
                aria-label="最近五条逐笔成交"
                sticky-first-column
                compact
              />
            </section>

            <div v-if="isResearchMode" class="detail-drilldown-stack">
            <CollapsiblePanel
              id="details-executions"
              class="detail-subsection-anchor"
              tabindex="-1"
              title="逐笔成交"
              :summary="executionPanelSummary"
              :model-value="expandedPanels.executionRecords"
              @update:model-value="setPanelExpanded('executionRecords', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <div class="detail-toolbar detail-toolbar-inline ledger-toolbar">
                    <label class="ledger-search-control">
                      <span class="sr-only">搜索逐笔成交</span>
                      <input
                        v-model="executionSearch"
                        class="backtest-input ledger-search-input"
                        type="search"
                        placeholder="搜索日期、代码、方向或状态"
                        aria-label="搜索逐笔成交"
                      />
                    </label>
                    <span class="panel-note">{{ executionPanelSummary }}</span>
                    <button class="secondary-btn" type="button" title="导出当前筛选结果" :disabled="!canExportExecutionCsv" @click="exportExecutionRecordsCsv">
                      <TableProperties :size="16" aria-hidden="true" />导出 CSV
                    </button>
                  </div>
                </div>
                <DataTable
                  :columns="executionColumns"
                  :rows="filteredExecutionRows"
                  :empty-text="executionRows.length ? '当前搜索没有匹配的逐笔成交记录。' : '暂无逐笔成交记录。'"
                  :page-size="LEDGER_PAGE_SIZE"
                  aria-label="逐笔成交"
                  sortable
                  column-chooser
                  sticky-first-column
                  compact
                />
              </div>
            </CollapsiblePanel>

            <CollapsiblePanel
              id="details-orders"
              class="detail-subsection-anchor"
              tabindex="-1"
              title="订单流水"
              :summary="orderPanelSummary"
              :model-value="expandedPanels.orderRecords"
              @update:model-value="setPanelExpanded('orderRecords', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <div class="detail-toolbar detail-toolbar-inline ledger-toolbar">
                    <label class="ledger-search-control">
                      <span class="sr-only">搜索订单流水</span>
                      <input
                        v-model="orderSearch"
                        class="backtest-input ledger-search-input"
                        type="search"
                        placeholder="搜索日期、代码、方向或状态"
                        aria-label="搜索订单流水"
                      />
                    </label>
                    <span class="panel-note">{{ orderPanelSummary }}</span>
                    <button class="secondary-btn" type="button" title="导出当前筛选结果" :disabled="!canExportOrderCsv" @click="exportOrderRecordsCsv">
                      <TableProperties :size="16" aria-hidden="true" />导出 CSV
                    </button>
                  </div>
                </div>
                <DataTable
                  :columns="orderColumns"
                  :rows="filteredOrderRows"
                  :empty-text="orderRows.length ? '当前搜索没有匹配的订单流水。' : '当前策略没有订单流水数据。'"
                  :page-size="LEDGER_PAGE_SIZE"
                  aria-label="订单流水"
                  sortable
                  column-chooser
                  sticky-first-column
                  compact
                />
              </div>
            </CollapsiblePanel>
            </div>
          </section>
            </div>
          </div>
        </div>

      </div>
    </template>
  </section>
</template>

<style src="./strategy-detail-workbench.css"></style>
