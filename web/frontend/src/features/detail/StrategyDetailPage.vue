<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch, watchEffect } from 'vue'
import { buildLegacyDetailUrl, hasSeparateLegacyOrigin } from '../../utils/legacy'
import { startBacktestRun } from '../../api/backtest'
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
import {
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

interface DecisionRiskItem {
  key: string
  tone: 'danger' | 'warning' | 'info' | 'ok'
  text: string
}

interface SignalHistoryChip {
  key: string
  label: string
  tone: 'buy' | 'sell' | 'hold'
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
}

type DetailSectionId = 'overview' | 'performance' | 'holdings' | 'details'
type DetailPanelId =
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
  { id: 'overview', label: '总览', note: '结论与风险' },
  { id: 'performance', label: '表现分析', note: '曲线与分布' },
  { id: 'holdings', label: '交易分析', note: '信号与复盘' },
  { id: 'details', label: '持仓分析', note: '账单与入口' },
]

const DETAIL_RANGE_OPTIONS: ReadonlyArray<DetailRangeOption> = [
  { value: '3m', label: '近3月', days: 90 },
  { value: '6m', label: '近6月', days: 180 },
  { value: '1y', label: '近1年', days: 365 },
  { value: 'all', label: '全部', days: null },
]

const DEFAULT_EXPANDED_PANELS: Record<DetailPanelId, boolean> = {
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
  { key: 'total_pnl', label: '盈亏指标', align: 'right' },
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
const holdingsDisplayMode = ref<HoldingsDisplayMode>('simple')
const holdingsCurrentView = ref<HoldingsCurrentView>('detail')
const holdingsHistorySearch = ref('')
const holdingsSlotFilter = ref('all')
const holdingsDirectionFilter = ref<'all' | 'buy' | 'sell' | 'hold'>('all')
const activeSection = ref<DetailSectionId>('overview')
const expandedPanels = ref<Record<DetailPanelId, boolean>>({ ...DEFAULT_EXPANDED_PANELS })
const detailViewMode = ref<DetailViewMode>('simple')
const activeRange = ref<DetailRangeId>('all')
const backtestActionPending = ref(false)
const backtestActionMessage = ref('')

let loadToken = 0

const entry = computed<DetailEntryView>(() => mergeDetailEntry(detail.value, props.name))
const holdingsDates = computed(() => holdings.value?.dates ?? [])
const effectiveHoldingsView = computed<HoldingsCurrentView>(() => (
  getEffectiveHoldingsCurrentView(holdingsDisplayMode.value, holdingsCurrentView.value)
))
const holdingsStatusText = computed(() => {
  if (loading.value) return '正在加载每日持仓...'
  if (!holdings.value) return '暂无每日持仓缓存，请先重新回测生成新版数据。'
  if (!holdingsDates.value.length) return '当前每日持仓缓存为空。'
  return `已加载 ${holdingsDates.value.length} 个交易日，可按日期查看账户摘要、持仓与成交。`
})
const holdingsSummary = computed<DailyHoldingsSummary | null>(() => {
  if (!holdings.value || !focusDate.value) return null
  return holdings.value.summary_by_date?.[focusDate.value] ?? null
})
const currentHoldingRawRows = computed<DailyHoldingRow[]>(() => {
  return getDailyHoldingsRowsForDate(holdings.value, focusDate.value)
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
const holdingsSlotOptions = computed(() => resolveHoldingsSlotOptions(holdings.value))
const holdingHistoryRows = computed<DailyHoldingHistoryRow[]>(() => flattenDailyHoldings(holdings.value))
const holdingHistoryFilteredRows = computed<DailyHoldingHistoryRow[]>(() => {
  const slotFilter = normalizeHoldingsSlotFilterValue(holdingsSlotFilter.value, holdings.value)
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
const activeRangeOption = computed(() => DETAIL_RANGE_OPTIONS.find(option => option.value === activeRange.value) ?? DETAIL_RANGE_OPTIONS[DETAIL_RANGE_OPTIONS.length - 1])
const netValueDates = computed(() => Array.isArray(netValue.value?.dates) ? netValue.value.dates.map(String) : [])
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
  return sliceNetValuePayload(netValue.value, rangeStartDate.value)
})
const visibleNetValueDates = computed(() => Array.isArray(visibleNetValue.value?.dates) ? visibleNetValue.value.dates.map(String) : [])
const visibleDateRangeText = computed(() => {
  const dates = visibleNetValueDates.value.length ? visibleNetValueDates.value : netValueDates.value
  if (!dates.length) return '-'
  return `${dates[0]} ~ ${dates[dates.length - 1]}`
})
const visibleCurveMetrics = computed<CurveMetricSnapshot>(() => computeCurveMetrics(visibleNetValue.value))
const displayMetricSnapshot = computed<MetricSnapshot>(() => {
  const useVisibleCurve = activeRange.value !== 'all'
  const curveMetrics = visibleCurveMetrics.value
  return {
    cum_return: useVisibleCurve ? curveMetrics.cum_return ?? entry.value.cum_return : entry.value.cum_return,
    max_drawdown: useVisibleCurve
      ? curveMetrics.max_drawdown ?? readNumber(metrics.value?.max_drawdown) ?? entry.value.max_drawdown
      : readNumber(metrics.value?.max_drawdown) ?? entry.value.max_drawdown,
    ann_return: useVisibleCurve ? curveMetrics.ann_return ?? readNumber(metrics.value?.ann_return) : readNumber(metrics.value?.ann_return),
    sharpe: useVisibleCurve ? curveMetrics.sharpe ?? readNumber(metrics.value?.sharpe) : readNumber(metrics.value?.sharpe),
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
  const rawValue = readNumber(catalogEntry.initial_cash)
    ?? readNumber(catalogEntry.initial_capital)
    ?? readNumber(detail.value?.initial_cash)
    ?? readNumber(detail.value?.initial_capital)
  return formatMoney(rawValue ?? 1000000)
})
const benchmarkLabel = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  return readString(netValue.value?.benchmark_label)
    || readString(netValue.value?.benchmark_name)
    || readString(catalogEntry.benchmark_label)
    || readString(catalogEntry.benchmark)
    || '基准'
})
const headlineMetricCards = computed<DashboardMetricCard[]>(() => {
  const snapshot = displayMetricSnapshot.value

  return [
    {
      key: 'cum_return',
      label: '累计收益',
      value: formatPercent(snapshot.cum_return),
      valueClass: metricTrendClass(snapshot.cum_return),
      note: activeRange.value === 'all' ? `最终净值 ${formatPlainNumber(entry.value.final_net_value, 4)}` : visibleDateRangeText.value,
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
      label: '胜率',
      value: formatPercent(snapshot.win_rate),
      valueClass: metricQualityClass(snapshot.win_rate, 0.55, 0.45),
      note: buildWinRateMetricNote(),
      accent: 'quality',
      tone: buildWinRateTone(snapshot.win_rate),
      progress: scaleMetricProgress(snapshot.win_rate, 0.35, 0.7),
    },
    {
      key: 'total_trades',
      label: '交易次数',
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
const researchScore = computed(() => analysis.value?.score ?? null)
const researchScoreClass = computed(() => {
  const score = readNumber(researchScore.value?.value)
  if (score == null) return ''
  if (score >= 65) return 'metric-up'
  if (score < 50) return 'metric-down'
  return ''
})
const researchMetricCards = computed(() => {
  if (!analysis.value) return []
  const quality = analysis.value.sample_quality ?? {}
  const profile = analysis.value.return_profile ?? {}
  const scoreValue = readNumber(researchScore.value?.value)
  return [
    { label: '研究评分', value: scoreValue == null ? '-' : `${scoreValue.toFixed(1)} / 100`, valueClass: researchScoreClass.value },
    { label: '评级', value: researchScore.value?.grade || '-', valueClass: researchScoreClass.value },
    { label: '持仓覆盖率', value: formatPercent(quality.holding_coverage), valueClass: '' },
    { label: '正收益交易日', value: formatPercent(profile.positive_day_ratio), valueClass: '' },
  ]
})
const researchDiagnostics = computed(() => analysis.value?.diagnostics ?? [])
const researchWarnings = computed(() => analysis.value?.sample_quality?.warnings ?? [])
const decisionUpdatedText = computed(() => {
  const sampleQuality = analysis.value?.sample_quality
  const visibleDates = visibleNetValueDates.value
  const allDates = netValueDates.value
  const endDate = readString(sampleQuality?.end_date)
    || (visibleDates.length ? visibleDates[visibleDates.length - 1] : '')
    || (allDates.length ? allDates[allDates.length - 1] : '')
  const timestamp = formatTimestamp(entry.value.timestamp)
  if (endDate) return `${endDate}${timestamp && timestamp !== '尚无回测时间' ? ` ${timestamp.slice(11, 16)}` : ''}`
  return timestamp
})
const decisionCoreView = computed(() => buildDecisionCoreView())
const decisionRiskItems = computed<DecisionRiskItem[]>(() => buildDecisionRiskItems())
const signalHistoryChips = computed<SignalHistoryChip[]>(() => buildSignalHistoryChips())
const performanceMetricCells = computed<PerformanceMetricCell[]>(() => [
  {
    label: '年化收益',
    value: formatPercent(displayMetricSnapshot.value.ann_return),
    note: `区间 ${visibleDateRangeText.value}`,
    valueClass: metricTrendClass(displayMetricSnapshot.value.ann_return),
  },
  {
    label: '年化波动',
    value: formatPercent(readNumber(metrics.value?.ann_volatility) ?? readNumber(metrics.value?.volatility)),
    note: '由净值日收益波动推导',
  },
  {
    label: '夏普比率',
    value: formatPlainNumber(displayMetricSnapshot.value.sharpe, 2),
    note: buildSharpeMetricNote(),
    valueClass: metricQualityClass(displayMetricSnapshot.value.sharpe, 1.5, 0.5),
  },
  {
    label: '卡玛比率',
    value: formatPlainNumber(metrics.value?.calmar, 2),
    note: '年化收益 / 最大回撤',
    valueClass: metricQualityClass(metrics.value?.calmar, 1.5, 0.5),
  },
  {
    label: '索提诺比率',
    value: formatPlainNumber(metrics.value?.sortino, 2),
    note: '若后端未缓存则显示为空',
    valueClass: metricQualityClass(metrics.value?.sortino, 1.5, 0.5),
  },
  {
    label: '信息比率',
    value: formatPlainNumber(metrics.value?.information_ratio, 2),
    note: `相对 ${benchmarkLabel.value}`,
    valueClass: metricQualityClass(metrics.value?.information_ratio, 0.8, 0),
  },
  {
    label: '最大回撤',
    value: formatDrawdown(displayMetricSnapshot.value.max_drawdown),
    note: readString(metrics.value?.max_drawdown_end_date) || '等待回撤区间',
    valueClass: 'metric-down',
  },
  {
    label: '最大回撤修复期',
    value: metrics.value?.max_dd_recovery_days == null ? '-' : `${formatInteger(metrics.value.max_dd_recovery_days)} 天`,
    note: readString(metrics.value?.max_dd_recovery_date) || '未记录恢复日期',
  },
  {
    label: '胜率',
    value: formatPercent(displayMetricSnapshot.value.win_rate),
    note: buildWinRateMetricNote(),
    valueClass: metricQualityClass(displayMetricSnapshot.value.win_rate, 0.55, 0.45),
  },
  {
    label: '盈亏比',
    value: formatPlainNumber(metrics.value?.profit_loss_ratio, 2),
    note: '盈利交易 / 亏损交易',
    valueClass: metricQualityClass(metrics.value?.profit_loss_ratio, 1.5, 1),
  },
  {
    label: '交易次数',
    value: formatInteger(displayMetricSnapshot.value.total_trades),
    note: `平均持仓 ${formatPlainNumber(displayMetricSnapshot.value.avg_holding_days, 2)} 天`,
  },
  {
    label: '平均持仓天数',
    value: `${formatPlainNumber(displayMetricSnapshot.value.avg_holding_days, 2)} 天`,
    note: '成交账单持仓周期',
  },
])
const researchYearlyRows = computed<TableRow[]>(() => {
  const rows = analysis.value?.period_stats?.yearly ?? []
  return rows.map(row => ({
    period: row.period,
    return: formatPercent(row.return),
    max_drawdown: formatDrawdown(row.max_drawdown),
    day_count: formatInteger(row.day_count),
    positive_days: formatInteger(row.positive_days),
    negative_days: formatInteger(row.negative_days),
  }))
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
    stock: buildHoldingStockText(row.code, row.name, row.total_pnl),
    holding_days: formatInteger(row.holding_days),
    date_range: [row.first_date, row.last_date].filter(Boolean).join(' ~ ') || '-',
    latest_holding_value: formatMoney(row.latest_holding_value),
    max_holding_value: formatMoney(row.max_holding_value),
    total_pnl: formatSignedNumber(row.total_pnl, 4),
    avg_position_ratio: formatPercent(row.avg_position_ratio),
    trade_count: formatInteger(row.trade_count),
  }))
})
const scoreDetailsSummary = computed(() => {
  const validRows = scoreComponentRows.value.filter(row => row.score !== '-')
  return validRows.length ? `${validRows.length} 个评分维度` : '暂无评分拆解'
})
const marketStateSummary = computed(() => {
  const labels = marketStateRows.value
    .map(row => String(row.label || '').trim())
    .filter(Boolean)
  return labels.length ? `市场状态：${labels.join('/')} ${labels.length} 类` : '市场状态：暂无切片'
})
const yearlyPerformanceSummary = computed(() => {
  return researchYearlyRows.value.length ? `${researchYearlyRows.value.length} 个年度表现` : '暂无年度表现'
})
const returnHeatmapSummary = computed(() => {
  const points = Array.isArray(netValue.value?.dates) ? netValue.value.dates.length : 0
  return points ? `基于 ${points} 个净值点聚合` : '等待净值数据'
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
  return records.filter(record => normalizeDateKey(record['日期']) === focusDate.value)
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
  { value: 'simple', label: '普通视图' },
  { value: 'advanced', label: '高级核对' },
]

// Convert holdings data for HoldingsHeatmapPanel
const flattenedHoldings = computed(() => {
  if (!holdings.value) return null
  const result: Array<{
    trade_date: string
    position_ratio: number
  }> = []

  for (const date of holdings.value.dates) {
    const summary = holdings.value.summary_by_date?.[date]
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
  const startDate = rangeStartDate.value
  if (!records || !startDate) return records
  const filtered = records.filter(record => {
    const entryDate = normalizeDateKey(record.entry_date)
    const exitDate = normalizeDateKey(record.exit_date)
    return (exitDate && exitDate >= startDate) || (entryDate && entryDate >= startDate)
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
  if (!holdings.value) return '当前策略还没有可展示的按日持仓历史表。'
  if (!holdingHistoryRows.value.length) return '暂无按日持仓历史记录'
  if (holdingHistoryFilteredRows.value.length === holdingHistoryRows.value.length) {
    return `${holdingHistoryRows.value.length} 条按日持仓记录`
  }
  return `${holdingHistoryFilteredRows.value.length}/${holdingHistoryRows.value.length} 条按日持仓记录`
})
const holdingHistoryEmptyText = computed(() => {
  if (!holdings.value || !holdingHistoryRows.value.length) return '当前策略还没有可展示的按日持仓历史表。'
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
const canExportExecutionCsv = computed(() => executionRows.value.length > 0)
const orderColumns = computed<TableColumn[]>(() => {
  const rawColumns = Array.isArray(trades.value?.order_columns) ? trades.value.order_columns : []
  if (rawColumns.length) return rawColumns.map(column => ({ key: column, label: column }))
  const sample = Array.isArray(trades.value?.order_records) ? trades.value?.order_records?.[0] : null
  return sample ? Object.keys(sample).map(column => ({ key: column, label: column })) : []
})
const orderRows = computed<TableRow[]>(() => Array.isArray(trades.value?.order_records) ? trades.value.order_records : [])
const holdingHistoryPanelSummary = computed(() => {
  if (!holdingHistoryRows.value.length) return '按日持仓历史：暂无数据'
  if (holdingHistoryFilteredRows.value.length === holdingHistoryRows.value.length) {
    return `按日持仓历史：${holdingHistoryRows.value.length} 条`
  }
  return `按日持仓历史：${holdingHistoryFilteredRows.value.length}/${holdingHistoryRows.value.length} 条`
})
const executionPanelSummary = computed(() => `逐笔成交：${executionRows.value.length} 条`)
const orderPanelSummary = computed(() => `订单流水：${orderRows.value.length} 条`)
const showLegacyDetailLink = computed(() => hasSeparateLegacyOrigin())
const legacyDetailUrl = computed(() => buildLegacyDetailUrl(props.name))
const pageTitle = computed(() => entry.value.title || props.name)
const detailStatusClass = computed(() => statusClass(entry.value.status))
const strategyMetaItems = computed(() => {
  return [
    { label: '创建时间', value: detailCreatedDate.value || '-' },
    { label: '回测区间', value: visibleDateRangeText.value },
    { label: '初始资金', value: initialCapitalText.value },
    { label: '基准', value: benchmarkLabel.value },
    { label: '交易频率', value: '日级' },
    { label: '当前状态', value: entry.value.status_label || '-' },
  ]
})
const strategyTagItems = computed(() => {
  const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
  const rawTags = catalogEntry.tags ?? catalogEntry.tag_list ?? catalogEntry.labels
  const explicitTags = Array.isArray(rawTags)
    ? rawTags.map(readString)
    : readString(rawTags).split(/[,\s/|]+/)
  const inferredTags = [
    catalogEntry.style_label,
    catalogEntry.portfolio_label,
    catalogEntry.family_label,
    catalogEntry.strategy_type,
    catalogEntry.holding_period,
    catalogEntry.market,
    catalogEntry.timeframe,
  ].map(readString)

  const tags = [...explicitTags, ...inferredTags]
    .map(tag => tag.trim())
    .filter((tag, index, list) => tag && list.indexOf(tag) === index)
    .slice(0, 3)

  return tags.length ? tags : ['策略研究', '日级回测']
})
const rerunButtonText = computed(() => backtestActionPending.value ? '提交中...' : '重新回测')

function isDetailSectionId(value: string): value is DetailSectionId {
  return DETAIL_SECTIONS.some(section => section.id === value)
}

function setPanelExpanded(panelId: DetailPanelId, isExpanded: boolean) {
  expandedPanels.value = {
    ...expandedPanels.value,
    [panelId]: isExpanded,
  }
}

function setDetailViewMode(mode: DetailViewMode) {
  detailViewMode.value = mode
  holdingsDisplayMode.value = normalizeHoldingsDisplayMode(mode === 'advanced' ? 'pro' : 'simple')
}

function setActiveRange(range: DetailRangeId) {
  activeRange.value = range
  const dates = visibleNetValueDates.value
  if (dates.length && (!focusDate.value || !dates.includes(focusDate.value))) {
    focusDate.value = dates[dates.length - 1]
  }
}

async function rerunCurrentStrategy() {
  if (backtestActionPending.value) return
  backtestActionPending.value = true
  backtestActionMessage.value = ''
  try {
    const response = await startBacktestRun({ names: [props.name] })
    if (response.ok) {
      backtestActionMessage.value = '回测任务已提交，完成后刷新详情查看最新结果。'
      return
    }
    if (response.status === 409) {
      backtestActionMessage.value = '已有回测任务在运行，请稍后再试。'
      return
    }
    backtestActionMessage.value = response.data?.error ? `启动失败：${response.data.error}` : '启动回测失败，请稍后重试。'
  } catch (err) {
    backtestActionMessage.value = err instanceof Error ? `启动失败：${err.message}` : '启动回测失败，请稍后重试。'
  } finally {
    backtestActionPending.value = false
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

function sliceNumberArray(values: number[] | undefined, startIndex: number): number[] | undefined {
  if (!Array.isArray(values)) return values
  return values.slice(startIndex)
}

function computeCurveMetrics(payload: NetValuePayload | null): CurveMetricSnapshot {
  const values = Array.isArray(payload?.net_value)
    ? payload.net_value.map(Number).filter(Number.isFinite)
    : []
  if (values.length < 2) {
    return {
      cum_return: null,
      max_drawdown: null,
      ann_return: null,
      sharpe: null,
    }
  }

  const first = values[0]
  const last = values[values.length - 1]
  const cumReturn = first > 0 ? (last / first) - 1 : null
  let peak = values[0]
  let maxDrawdown = 0
  const dailyReturns: number[] = []

  for (let index = 1; index < values.length; index += 1) {
    const current = values[index]
    const previous = values[index - 1]
    if (current > peak) peak = current
    if (peak > 0) {
      maxDrawdown = Math.min(maxDrawdown, (current / peak) - 1)
    }
    if (previous > 0) {
      const dailyReturn = (current / previous) - 1
      if (Number.isFinite(dailyReturn)) dailyReturns.push(dailyReturn)
    }
  }

  const annualReturn = first > 0 && last > 0
    ? Math.pow(last / first, 252 / Math.max(1, values.length - 1)) - 1
    : null
  const sharpe = computeAnnualizedSharpe(dailyReturns)

  return {
    cum_return: cumReturn,
    max_drawdown: maxDrawdown,
    ann_return: Number.isFinite(annualReturn) ? annualReturn : null,
    sharpe,
  }
}

function computeAnnualizedSharpe(values: number[]): number | null {
  if (values.length < 2) return null
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  const variance = values.reduce((sum, value) => sum + ((value - mean) ** 2), 0) / (values.length - 1)
  const std = Math.sqrt(variance)
  if (!Number.isFinite(std) || std <= 0) return null
  return (mean / std) * Math.sqrt(252)
}

function buildDecisionCoreView(): string {
  const scoreValue = readNumber(researchScore.value?.value)
  const cumReturn = readNumber(entry.value.cum_return)
  const maxDrawdown = Math.abs(readNumber(metrics.value?.max_drawdown ?? entry.value.max_drawdown) ?? 0)
  const sharpe = readNumber(metrics.value?.sharpe)
  const winRate = readNumber(metrics.value?.win_rate ?? entry.value.win_rate)
  const clauses: string[] = []

  if (scoreValue != null && scoreValue >= 80) {
    clauses.push('策略综合评分较高')
  } else if (scoreValue != null && scoreValue >= 65) {
    clauses.push('策略综合评分处于可跟踪区间')
  } else if (scoreValue != null) {
    clauses.push('策略综合评分偏谨慎')
  }

  if (cumReturn != null && cumReturn > 0) {
    clauses.push('收益曲线保持正贡献')
  } else if (cumReturn != null) {
    clauses.push('收益曲线仍需修复')
  }

  if (sharpe != null && sharpe >= 1.5) {
    clauses.push('风险调整后收益表现较好')
  } else if (sharpe != null) {
    clauses.push('风险调整后收益仍需观察')
  }

  if (winRate != null && winRate >= 0.5) {
    clauses.push('交易胜率可用')
  }

  const prefix = clauses.length ? clauses.join('，') : '当前数据已完成缓存，可继续跟踪收益、回撤与交易质量'
  const riskSuffix = maxDrawdown >= 0.25
    ? '但最大回撤已经进入高关注区间，需要重点观察回撤扩散和恢复速度。'
    : '当前回撤水平仍需结合市场状态持续观察。'
  return `${prefix}，${riskSuffix}`
}

function buildDecisionRiskItems(): DecisionRiskItem[] {
  const items: DecisionRiskItem[] = []
  const maxDrawdown = Math.abs(readNumber(metrics.value?.max_drawdown ?? entry.value.max_drawdown) ?? 0)
  const recoveryDays = readNumber(metrics.value?.max_dd_recovery_days)
  const sharpe = readNumber(metrics.value?.sharpe)
  const tradeCount = readNumber(metrics.value?.total_trades ?? entry.value.trade_count)

  for (const diagnostic of researchDiagnostics.value.slice(0, 3)) {
    items.push({
      key: `diagnostic-${diagnostic.code}`,
      tone: diagnostic.severity === 'error' ? 'danger' : diagnostic.severity === 'warning' ? 'warning' : 'info',
      text: diagnostic.detail || diagnostic.label,
    })
  }

  for (const warning of researchWarnings.value.slice(0, 2)) {
    items.push({
      key: `warning-${warning.code}`,
      tone: 'warning',
      text: warning.label,
    })
  }

  if (maxDrawdown >= 0.25) {
    items.push({
      key: 'max-drawdown',
      tone: 'danger',
      text: `最大回撤达到 ${formatDrawdown(maxDrawdown)}，需关注仓位控制与止损纪律。`,
    })
  }

  if (recoveryDays != null && recoveryDays > 60) {
    items.push({
      key: 'recovery-days',
      tone: 'warning',
      text: `最大回撤修复期为 ${formatInteger(recoveryDays)} 天，资金占用时间偏长。`,
    })
  }

  if (sharpe != null && sharpe < 1) {
    items.push({
      key: 'low-sharpe',
      tone: 'warning',
      text: '夏普比率低于 1，收益波动效率偏弱。',
    })
  }

  if (tradeCount != null && tradeCount < 30) {
    items.push({
      key: 'sample-size',
      tone: 'info',
      text: '交易样本数量偏少，建议结合更多区间继续验证。',
    })
  }

  if (!items.length) {
    items.push({
      key: 'no-risk',
      tone: 'ok',
      text: '暂无显著风险标签，继续关注后续样本稳定性。',
    })
  }

  return uniqueRiskItems(items).slice(0, 4)
}

function uniqueRiskItems(items: DecisionRiskItem[]): DecisionRiskItem[] {
  const seen = new Set<string>()
  return items.filter(item => {
    const text = item.text.trim()
    if (!text || seen.has(text)) return false
    seen.add(text)
    return true
  })
}

function buildSignalHistoryChips(): SignalHistoryChip[] {
  const chips: SignalHistoryChip[] = []
  const buy = latestSignalData.value.buy
  const sell = latestSignalData.value.sell
  if (buy.date) {
    chips.push({
      key: `buy-${buy.date}`,
      label: `买入 ${buy.items.length} 只`,
      tone: 'buy',
    })
  }
  if (sell.date) {
    chips.push({
      key: `sell-${sell.date}`,
      label: `卖出 ${sell.items.length} 只`,
      tone: 'sell',
    })
  }
  if (currentHoldingRawRows.value.length) {
    chips.push({
      key: `hold-${focusDate.value}`,
      label: `持有 ${currentHoldingRawRows.value.length} 只`,
      tone: 'hold',
    })
  }
  return chips.slice(0, 5)
}

function handleHoldingHistoryPanelToggle(isExpanded: boolean) {
  if (isExpanded) setDetailViewMode('advanced')
  setPanelExpanded('holdingHistory', isExpanded)
}

function readHashSection(): DetailSectionId | null {
  const rawHash = window.location.hash.replace(/^#/, '')
  if (!rawHash) return null
  let decodedHash = rawHash
  try {
    decodedHash = decodeURIComponent(rawHash)
  } catch {
    decodedHash = rawHash
  }
  return isDetailSectionId(decodedHash) ? decodedHash : null
}

function updateActiveSectionFromScroll() {
  const activationOffset = 160
  let nextSection: DetailSectionId = 'overview'
  for (const section of DETAIL_SECTIONS) {
    const element = document.getElementById(section.id)
    if (!element) continue
    if (element.getBoundingClientRect().top <= activationOffset) {
      nextSection = section.id
    }
  }
  activeSection.value = nextSection
}

async function syncSectionFromHash(shouldScroll: boolean) {
  const hashSection = readHashSection()
  if (!hashSection) {
    updateActiveSectionFromScroll()
    return
  }
  activeSection.value = hashSection
  await nextTick()
  const element = document.getElementById(hashSection)
  if (shouldScroll && element) {
    element.scrollIntoView({ behavior: 'auto', block: 'start' })
  }
}

function scrollToSection(sectionId: string) {
  if (!isDetailSectionId(sectionId)) return
  activeSection.value = sectionId
  const nextUrl = `${window.location.pathname}${window.location.search}#${sectionId}`
  window.history.replaceState(null, '', nextUrl)
  void nextTick(() => {
    const element = document.getElementById(sectionId)
    if (element) {
      element.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  })
}

function handleHashChange() {
  void syncSectionFromHash(true)
}

watchEffect(() => {
  document.title = `${pageTitle.value} - 策略详情`
})

onMounted(() => {
  window.addEventListener('scroll', updateActiveSectionFromScroll, { passive: true })
  window.addEventListener('hashchange', handleHashChange)
  void syncSectionFromHash(false)
})

onBeforeUnmount(() => {
  window.removeEventListener('scroll', updateActiveSectionFromScroll)
  window.removeEventListener('hashchange', handleHashChange)
})

watch(
  () => props.name,
  () => {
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
  focusDate.value = resolveInitialFocusDate(holdings.value)
})

watch(holdingsSlotOptions, () => {
  holdingsSlotFilter.value = normalizeHoldingsSlotFilterValue(holdingsSlotFilter.value, holdings.value)
})

watch([loading, error], ([isLoading, currentError]) => {
  if (isLoading || currentError) return
  void syncSectionFromHash(true)
})

async function loadPage() {
  loadToken += 1
  const currentToken = loadToken
  loading.value = true
  error.value = ''
  detail.value = null
  trades.value = null
  holdings.value = null
  metrics.value = null
  analysis.value = null
  review.value = null
  netValue.value = null

  const [detailResult, netValueResult, tradesResult, holdingsResult, metricsResult, analysisResult, reviewResult] = await Promise.allSettled([
    fetchLibraryDetail(props.name),
    fetchLibraryNetValue(props.name),
    fetchLibraryTrades(props.name),
    fetchLibraryHoldings(props.name),
    fetchLibraryMetrics(props.name),
    fetchLibraryAnalysis(props.name),
    fetchLibraryReview(props.name),
  ])

  if (currentToken !== loadToken) return

  if (detailResult.status === 'fulfilled') {
    detail.value = detailResult.value
  }

  if (tradesResult.status === 'fulfilled') {
    trades.value = tradesResult.value
  }

  if (netValueResult.status === 'fulfilled') {
    netValue.value = netValueResult.value
  }

  if (holdingsResult.status === 'fulfilled') {
    holdings.value = holdingsResult.value
  }

  if (metricsResult.status === 'fulfilled') {
    metrics.value = metricsResult.value
  }

  if (analysisResult.status === 'fulfilled') {
    analysis.value = analysisResult.value
  }

  if (reviewResult.status === 'fulfilled') {
    review.value = reviewResult.value
  }

  if (!detail.value) {
    error.value = '未找到该策略的缓存详情，请先确认策略名称有效并已完成回测。'
  }

  focusDate.value = resolveInitialFocusDate(holdings.value)
  loading.value = false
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
    const rows = payload?.holdings_by_date?.[dateKey] ?? []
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
  const rows = executionRows.value
  if (!rows.length) return
  const strategyName = safeDownloadName(props.name || 'strategy')
  const columns = executionColumns.value.map(column => column.key)
  downloadTextFile(
    `${strategyName}_executions.csv`,
    buildTableCsv(rows, columns),
    'text/csv;charset=utf-8',
  )
}

function resetHoldingsHistoryFilters() {
  holdingsHistorySearch.value = ''
  holdingsSlotFilter.value = 'all'
  holdingsDirectionFilter.value = 'all'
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
  return `累计 ${formatPercent(entry.value.cum_return)}`
}

function buildDrawdownMetricNote(): string {
  const endDate = readString(metrics.value?.max_drawdown_end_date)
  const recoveryDays = readNumber(metrics.value?.max_dd_recovery_days)
  const recoveryText = recoveryDays == null ? '未恢复' : `${formatInteger(recoveryDays)} 天恢复`
  return endDate ? `${endDate} · ${recoveryText}` : recoveryText
}

function buildSharpeMetricNote(): string {
  const sharpe = readNumber(metrics.value?.sharpe)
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

function formatSignedNumber(value: unknown, digits: number): string {
  const num = readNumber(value)
  if (num == null) return '-'
  return num > 0 ? `+${num.toFixed(digits)}` : num.toFixed(digits)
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

function formatTimestamp(value: string | null): string {
  if (!value) return '尚无回测时间'
  return value.replace('T', ' ').slice(0, 19)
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
  <section class="detail-layout research-detail-page strategy-demo-page">
    <section v-if="loading" class="panel demo-feedback-panel">
      <div class="loading-state detail-page-feedback">正在加载详情、净值、持仓与账单数据...</div>
    </section>

    <section v-else-if="error" class="panel demo-feedback-panel">
      <div class="error-state detail-page-feedback">{{ error }}</div>
    </section>

    <template v-else>
      <Teleport to="#detail-topbar-breadcrumb">
        <div class="detail-breadcrumb topbar-detail-breadcrumb">
          <a href="/">策略库</a>
          <span>/</span>
          <span>{{ pageTitle }}</span>
        </div>
      </Teleport>

      <header class="research-topbar">
        <div class="research-topbar-main">
          <div class="detail-breadcrumb">
            <a href="/">策略库</a>
            <span>/</span>
            <span>{{ pageTitle }}</span>
          </div>
          <h2 class="research-page-title">{{ pageTitle }}</h2>
        </div>
        <div class="research-topbar-actions">
          <div class="research-date-range" aria-label="回测区间">
            <button type="button">回测区间</button>
            <strong>{{ visibleNetValueDates[0] || '-' }}</strong>
            <span>~</span>
            <strong>{{ visibleNetValueDates[visibleNetValueDates.length - 1] || '-' }}</strong>
          </div>
          <div class="range-chip-group research-range-group" aria-label="指标区间">
            <button
              v-for="option in DETAIL_RANGE_OPTIONS"
              :key="option.value"
              class="toolbar-btn"
              type="button"
              :class="{ active: activeRange === option.value }"
              @click="setActiveRange(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
        </div>
      </header>

      <div class="research-workbench">
        <aside class="research-sidebar">
          <section class="research-card research-identity-card">
            <span class="status-pill" :class="detailStatusClass">{{ entry.status_label }}</span>
            <h1 class="research-strategy-title">{{ pageTitle }}</h1>
            <p class="research-strategy-code">{{ entry.name }}</p>
            <div class="strategy-tag-row">
              <span v-for="tag in strategyTagItems" :key="tag">{{ tag }}</span>
            </div>
            <div class="research-meta-list">
              <span v-for="item in strategyMetaItems" :key="item.label" class="research-meta-row">
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}</strong>
              </span>
            </div>
            <div class="strategy-side-actions">
              <a class="secondary-btn" :href="strategyReportUrl" target="_blank" rel="noreferrer">策略说明</a>
              <button class="secondary-btn" type="button" disabled>编辑策略</button>
            </div>
          </section>

          <nav class="side-nav research-side-nav" aria-label="研究导航">
            <a href="#overview" :class="{ active: activeSection === 'overview' }" @click.prevent="scrollToSection('overview')"><span>⌘</span>总览</a>
            <a href="#performance" :class="{ active: activeSection === 'performance' }" @click.prevent="scrollToSection('performance')"><span>▧</span>表现分析</a>
            <a href="#holdings" :class="{ active: activeSection === 'holdings' }" @click.prevent="scrollToSection('holdings')"><span>⇄</span>交易分析</a>
            <a href="#details" :class="{ active: activeSection === 'details' }" @click.prevent="scrollToSection('details')"><span>▥</span>持仓分析</a>
            <span class="side-nav-disabled"><span>◎</span>因子分析</span>
            <span class="side-nav-disabled"><span>⊙</span>风险分析</span>
            <span class="side-nav-disabled"><span>▣</span>日志记录</span>
            <span class="side-nav-disabled"><span>⚙</span>版本管理</span>
          </nav>
        </aside>

        <main class="research-main-column main-content">
          <section class="panel key-panel metric-dashboard-panel research-metric-panel">
            <header class="panel-head metric-dashboard-head">
              <div>
                <h2 class="panel-title">关键指标</h2>
                <p class="panel-note">{{ activeRangeOption.label }} · {{ visibleDateRangeText }}</p>
              </div>
            </header>
            <div class="metric-grid metric-dashboard-grid research-headline-metrics">
              <article
                v-for="card in headlineMetricCards"
                :key="card.key"
                class="metric-card metric-dashboard-card"
                :class="`metric-dashboard-card-${card.accent}`"
              >
                <div class="metric-dashboard-card-head">
                  <span class="metric-dashboard-label">{{ card.label }}</span>
                  <span class="metric-dashboard-tone">{{ card.tone }}</span>
                </div>
                <strong class="metric-dashboard-value" :class="card.valueClass">{{ card.value }}</strong>
                <div class="metric-dashboard-meter" aria-hidden="true">
                  <span :style="{ width: `${card.progress}%` }"></span>
                </div>
                <span class="metric-dashboard-note">{{ card.note }}</span>
              </article>
            </div>
          </section>

          <nav class="tabs research-main-tabs" aria-label="详情分区">
            <button
              v-for="section in DETAIL_SECTIONS"
              :key="section.id"
              class="research-main-tab"
              type="button"
              :class="{ active: activeSection === section.id }"
              @click="scrollToSection(section.id)"
            >
              {{ section.label }}
            </button>
          </nav>

          <div id="detail-workspace" class="detail-content-shell research-content-shell">
            <main class="detail-section-stack">
          <section id="overview" class="detail-section analysis-panel">
            <header class="detail-section-head">
              <div>
                <h2>总览</h2>
                <p class="panel-note">研究评分、风险标签与净值曲线。</p>
              </div>
            </header>

            <div class="analysis-grid research-overview-grid">
              <section class="panel chart-card risk-card insight-panel">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title">评分摘要与风险标签</h2>
                  <p class="panel-note">把研究分析压缩成可快速判断的结论；评分拆解放入诊断详情。</p>
                </div>
              </header>

              <div v-if="analysis" class="research-panel-body">
                <div class="score-row detail-metrics research-metrics">
                  <PanelSummaryCard
                    v-for="card in researchMetricCards"
                    :key="card.label"
                    :label="card.label"
                    :value="card.value"
                    :value-class="card.valueClass"
                  />
                </div>

                <div class="risk-tags research-diagnostics insight-tags">
                  <span
                    v-for="item in researchDiagnostics"
                    :key="item.code"
                    class="diagnostic-pill"
                    :class="`diagnostic-${item.severity || 'info'}`"
                  >
                    {{ item.label }}
                  </span>
                  <span
                    v-for="item in researchWarnings"
                    :key="item.code"
                    class="diagnostic-pill diagnostic-info"
                  >
                    {{ item.label }}
                  </span>
                  <span v-if="!researchDiagnostics.length && !researchWarnings.length" class="diagnostic-pill diagnostic-ok">
                    暂无显著风险标签
                  </span>
                </div>

                <CollapsiblePanel
                  title="诊断详情：策略评分拆解"
                  :summary="scoreDetailsSummary"
                  variant="subsection"
                  :model-value="expandedPanels.scoreDetails"
                  @update:model-value="setPanelExpanded('scoreDetails', $event)"
                >
                  <div class="detail-subsection-head compact-head">
                    <h3>策略评分拆解</h3>
                    <span class="panel-note">评分由收益、回撤、稳定性、交易质量、样本质量与市场状态稳健性加权生成。</span>
                  </div>
                  <DataTable
                    :columns="SCORE_COMPONENT_COLUMNS"
                    :rows="scoreComponentRows"
                    empty-text="暂无评分拆解。"
                    compact
                  />
                </CollapsiblePanel>
              </div>
              <div v-else class="empty-state detail-page-feedback">
                暂无研究分析缓存，请确认策略已完成回测并生成有效净值曲线。
              </div>
              </section>

              <section class="panel chart-card wide-chart research-chart-preview">
                <header class="panel-head">
                  <div>
                    <h2 class="panel-title">策略净值（累计）</h2>
                    <p class="panel-note">策略净值与基准净值对比，跟随顶部区间切换。</p>
                  </div>
                </header>
                <NetValueChartPanel
                  :data="visibleNetValue"
                  :focus-date="focusDate"
                  title="策略净值（累计）"
                  note=""
                  :show-controls="false"
                  :show-data-zoom="false"
                  @focus-date="focusDate = $event"
                />
              </section>
            </div>

            <div class="analysis-grid demo-overview-extended-grid">
              <NetValueChartPanel
                class="chart-card demo-return-card"
                :data="visibleNetValue"
                :focus-date="focusDate"
                title="收益表现"
                note=""
                :show-controls="false"
                :show-data-zoom="false"
                @focus-date="focusDate = $event"
              />

              <TradeDistributionPanel
                class="chart-card demo-trade-card"
                :trades="visibleTradeRecordsForDistribution"
                title="交易分布"
                note=""
                :show-controls="false"
              />

              <section class="panel chart-card stats-card performance-stat-panel demo-stats-card">
                <header class="panel-head">
                  <div>
                    <h2 class="panel-title">绩效统计</h2>
                    <p class="panel-note">指标来自策略缓存和研究分析结果，缺失项保留为空值。</p>
                  </div>
                </header>
                <div class="stats-table performance-stat-grid">
                  <article v-for="item in performanceMetricCells" :key="item.label" class="performance-stat-cell">
                    <span>{{ item.label }}</span>
                    <strong :class="item.valueClass">{{ item.value }}</strong>
                    <small>{{ item.note }}</small>
                  </article>
                </div>
              </section>
            </div>
          </section>

          <section id="performance" class="detail-section">
            <header class="detail-section-head">
              <div>
                <h2>表现分析</h2>
                <p class="panel-note">净值走势、交易分布与绩效统计。</p>
              </div>
            </header>

            <div class="research-performance-grid">
              <NetValueChartPanel
                :data="visibleNetValue"
                :focus-date="focusDate"
                title="收益表现"
                @focus-date="focusDate = $event"
              />

              <TradeDistributionPanel
                :trades="visibleTradeRecordsForDistribution"
                title="交易分布分析"
              />
            </div>

            <section class="panel performance-stat-panel">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title">绩效统计</h2>
                  <p class="panel-note">指标来自策略缓存和研究分析结果，缺失项保留为空值。</p>
                </div>
              </header>
              <div class="performance-stat-grid">
                <article v-for="item in performanceMetricCells" :key="item.label" class="performance-stat-cell">
                  <span>{{ item.label }}</span>
                  <strong :class="item.valueClass">{{ item.value }}</strong>
                  <small>{{ item.note }}</small>
                </article>
              </div>
            </section>

            <CollapsiblePanel
              title="收益热力图"
              :summary="returnHeatmapSummary"
              :model-value="expandedPanels.returnHeatmap"
              @update:model-value="setPanelExpanded('returnHeatmap', $event)"
            >
              <ReturnHeatmapPanel :data="visibleNetValue" />
            </CollapsiblePanel>

            <CollapsiblePanel
              title="市场状态切片"
              :summary="marketStateSummary"
              :model-value="expandedPanels.marketState"
              @update:model-value="setPanelExpanded('marketState', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <h3>市场状态切片</h3>
                  <span class="panel-note">按基准 20 日趋势切分上涨市、震荡市、下跌市；基准缺失时使用策略净值代用。</span>
                </div>
                <DataTable
                  :columns="MARKET_STATE_COLUMNS"
                  :rows="marketStateRows"
                  empty-text="暂无市场状态切片。"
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
                  <h3>年度表现</h3>
                  <span class="panel-note">按净值点所在年度汇总收益、回撤和涨跌日数。</span>
                </div>
                <DataTable
                  :columns="RESEARCH_YEARLY_COLUMNS"
                  :rows="researchYearlyRows"
                  empty-text="暂无可展示的年度表现。"
                  compact
                />
              </div>
            </CollapsiblePanel>
          </section>

          <section id="holdings" class="detail-section">
            <header class="detail-section-head">
              <div>
                <h2>持仓与交易</h2>
                <p class="panel-note">最近信号、持仓复盘、每日持仓回看。</p>
              </div>
            </header>

            <section class="panel">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title">最近信号</h2>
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

            <section class="panel review-panel">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title">持仓交易复盘</h2>
                  <p class="panel-note">默认只看聚合摘要；股票级 Top 30 明细按需展开。</p>
                </div>
              </header>
              <div v-if="review" class="research-panel-body">
                <div class="detail-metrics research-metrics">
                  <PanelSummaryCard
                    v-for="card in reviewMetricCards"
                    :key="card.label"
                    :label="card.label"
                    :value="card.value"
                    :value-class="card.valueClass"
                  />
                </div>
                <CollapsiblePanel
                  title="股票复盘 Top 30"
                  :summary="reviewStocksSummary"
                  variant="subsection"
                  :model-value="expandedPanels.reviewStocks"
                  @update:model-value="setPanelExpanded('reviewStocks', $event)"
                >
                  <div class="detail-subsection-head compact-head">
                    <h3>股票复盘 Top 30</h3>
                    <span class="panel-note">按总盈亏绝对值排序，便于快速定位主要贡献与拖累。</span>
                  </div>
                  <DataTable
                    :columns="REVIEW_STOCK_COLUMNS"
                    :rows="reviewStockRows"
                    empty-text="暂无可复盘的持仓股票。"
                    compact
                  />
                </CollapsiblePanel>
              </div>
              <div v-else class="empty-state detail-page-feedback">
                暂无持仓交易复盘数据，请确认交易与每日持仓缓存已生成。
              </div>
            </section>

            <section class="panel daily-holdings-panel">
              <header class="panel-head holdings-panel-head">
                <div>
                  <h2 class="panel-title">每日持仓回看</h2>
                  <p class="panel-note">{{ holdingsStatusText }}</p>
                </div>
                <div class="detail-toolbar holdings-toolbar">
                  <div class="range-chip-group">
                    <button
                      v-for="option in detailViewModeOptions"
                      :key="option.value"
                      class="toolbar-btn"
                      type="button"
                      :class="{ active: detailViewMode === option.value }"
                      @click="setDetailViewMode(option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                  <div v-if="showHoldingsViewToggle" class="range-chip-group">
                    <button
                      v-for="option in holdingsViewOptions"
                      :key="option.value"
                      class="toolbar-btn"
                      type="button"
                      :class="{ active: holdingsCurrentView === option.value }"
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
                    @change="focusDate = ($event.target as HTMLSelectElement).value"
                  >
                    <option v-for="dateValue in holdingsDates" :key="dateValue" :value="dateValue">
                      {{ dateValue }}
                    </option>
                  </select>
                  <button class="secondary-btn" type="button" :disabled="!canShiftBackward" @click="shiftFocus(-1)">上一日</button>
                  <button class="secondary-btn" type="button" :disabled="!canShiftForward" @click="shiftFocus(1)">下一日</button>
                </div>
              </header>

              <div class="detail-subsection">
                <div class="detail-subsection-head">
                  <h3>当日账户摘要</h3>
                  <span class="panel-note">
                    {{ holdingsDisplayMode === 'simple' ? '普通视图聚焦总资产、今日盈亏、持仓盈亏与今日交易。' : '高级核对展示完整账户净值、资产、现金、持仓与盈亏口径。' }}
                  </span>
                </div>
                <div class="summary-grid detail-summary-grid-secondary holdings-summary-grid">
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
                />
              </div>

              <div class="detail-subsection">
                <div class="detail-subsection-head">
                  <h3>当日交易记录</h3>
                  <span class="panel-note">默认使用逐笔成交账单，已包含风控减仓、加仓与恢复记录。</span>
                </div>
                <div class="summary-grid detail-summary-grid-secondary">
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
                />
              </div>

              <CollapsiblePanel
                title="按日持仓历史表"
                :summary="holdingHistoryPanelSummary"
                variant="subsection"
                :model-value="expandedPanels.holdingHistory"
                @update:model-value="handleHoldingHistoryPanelToggle"
              >
                <template v-if="showHoldingsHistory">
                  <div class="detail-subsection-head compact-head">
                    <h3>按日持仓历史表</h3>
                    <span class="panel-note">{{ holdingsHistoryNote }}</span>
                  </div>
                  <div class="detail-toolbar detail-toolbar-inline detail-toolbar-subsection">
                    <input
                      v-model="holdingsHistorySearch"
                      class="backtest-input holdings-filter-input"
                      type="text"
                      placeholder="搜索日期 / 槽位 / 股票 / 方向"
                    />
                    <select
                      v-model="holdingsSlotFilter"
                      class="backtest-input holdings-filter-select"
                      :disabled="!holdingsSlotOptions.length"
                    >
                      <option value="all">全部槽位</option>
                      <option v-for="slot in holdingsSlotOptions" :key="slot" :value="slot">{{ slot }}</option>
                    </select>
                    <select v-model="holdingsDirectionFilter" class="backtest-input holdings-filter-select">
                      <option value="all">全部方向</option>
                      <option value="buy">买入</option>
                      <option value="sell">卖出</option>
                      <option value="hold">持有中</option>
                    </select>
                    <button class="secondary-btn" type="button" @click="resetHoldingsHistoryFilters">清空筛选</button>
                  </div>
                  <DataTable
                    :columns="HOLDING_HISTORY_COLUMNS"
                    :rows="holdingHistoryDisplayRows"
                    :empty-text="holdingHistoryEmptyText"
                    compact
                  />
                </template>
                <div v-else class="empty-state detail-page-feedback">
                  切换到高级核对后可查看按日持仓历史表。
                </div>
              </CollapsiblePanel>
            </section>

            <CollapsiblePanel
              title="持仓热力图"
              :summary="holdingsHeatmapSummary"
              :model-value="expandedPanels.holdingsHeatmap"
              @update:model-value="setPanelExpanded('holdingsHeatmap', $event)"
            >
              <HoldingsHeatmapPanel :holdings="flattenedHoldings" />
            </CollapsiblePanel>
          </section>

          <section id="details" class="detail-section">
            <header class="detail-section-head">
              <div>
                <h2>持仓分析</h2>
                <p class="panel-note">逐笔成交、订单流水与核对入口。</p>
              </div>
            </header>

            <section class="panel detail-links-panel">
              <header class="panel-head">
                <div>
                  <h2 class="panel-title">核对入口</h2>
                  <p class="panel-note">报告和旧版页面保留为次级入口，便于复核与分享。</p>
                </div>
              </header>
              <div class="detail-link-grid">
                <a
                  class="detail-link-card"
                  :href="strategyReportUrl"
                  target="_blank"
                  rel="noreferrer"
                >
                  <strong>打开 Markdown 报告</strong>
                  <span>查看完整研究报告与可复制文本。</span>
                </a>
                <a
                  v-if="showLegacyDetailLink"
                  class="detail-link-card"
                  :href="legacyDetailUrl"
                  target="_blank"
                  rel="noreferrer"
                >
                  <strong>打开旧版详情页</strong>
                  <span>回滚核对旧版 Flask 详情页的数据呈现。</span>
                </a>
              </div>
            </section>

            <CollapsiblePanel
              title="逐笔成交"
              :summary="executionPanelSummary"
              :model-value="expandedPanels.executionRecords"
              @update:model-value="setPanelExpanded('executionRecords', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <h3>逐笔成交</h3>
                  <div class="detail-toolbar detail-toolbar-inline">
                    <span class="panel-note">共 {{ executionRows.length }} 条记录。</span>
                    <button class="secondary-btn" type="button" :disabled="!canExportExecutionCsv" @click="exportExecutionRecordsCsv">导出 CSV</button>
                  </div>
                </div>
                <DataTable
                  :columns="executionColumns"
                  :rows="executionRows"
                  empty-text="暂无逐笔成交记录。"
                  compact
                />
              </div>
            </CollapsiblePanel>

            <CollapsiblePanel
              title="订单流水"
              :summary="orderPanelSummary"
              :model-value="expandedPanels.orderRecords"
              @update:model-value="setPanelExpanded('orderRecords', $event)"
            >
              <div class="detail-subsection single-subsection">
                <div class="detail-subsection-head">
                  <h3>订单流水</h3>
                  <span class="panel-note">共 {{ orderRows.length }} 条记录。</span>
                </div>
                <DataTable
                  :columns="orderColumns"
                  :rows="orderRows"
                  empty-text="当前策略没有订单流水数据。"
                  compact
                />
              </div>
            </CollapsiblePanel>
          </section>
            </main>
          </div>
        </main>

        <aside class="right-rail research-decision-panel">
          <div class="rail-actions">
            <button type="button" disabled>☆ 收藏</button>
            <a :href="strategyReportUrl" target="_blank" rel="noreferrer">↗ 分享</a>
            <button type="button" :disabled="loading" @click="loadPage">⋯ 更多⌄</button>
          </div>

          <section class="panel research-card conclusion-panel decision-card decision-conclusion-card">
            <div class="decision-card-head">
              <div>
                <h2>研究结论</h2>
              </div>
              <span class="decision-updated">更新时间：{{ decisionUpdatedText }}</span>
            </div>
            <div class="decision-score-grid">
              <div class="decision-score">
                <span>研究评分</span>
                <strong>{{ researchMetricCards[0]?.value || '-' }}</strong>
              </div>
              <div class="decision-score decision-grade">
                <span>评级</span>
                <strong>{{ researchScore?.grade || '-' }}</strong>
              </div>
            </div>
            <div class="decision-text-block decision-core-block">
              <h3>核心观点</h3>
              <p>{{ decisionCoreView }}</p>
            </div>
            <div class="decision-text-block decision-risk-block">
              <h3>风险提示</h3>
              <ul class="decision-risk-list">
                <li v-for="item in decisionRiskItems" :key="item.key" :class="`risk-${item.tone}`">
                  {{ item.text }}
                </li>
              </ul>
            </div>
          </section>

          <section class="panel research-card conclusion-panel decision-card decision-signal-card">
            <div class="decision-card-head">
              <div>
                <h2 :data-date="focusDate || visibleNetValueDates[visibleNetValueDates.length - 1] || '-'">最新信号</h2>
                <p class="panel-note">{{ focusDate || visibleNetValueDates[visibleNetValueDates.length - 1] || '-' }}</p>
              </div>
            </div>
            <div v-if="latestSignalData.missingCode" class="decision-empty">交易记录缺少股票代码列。</div>
            <div v-else class="decision-signal-list">
              <article v-for="card in latestSignalCards" :key="card.label" class="decision-signal" :class="card.kind">
                <div>
                  <strong>{{ card.kind === 'buy' ? '买入信号' : '卖出信号' }}</strong>
                  <span>{{ card.signal.date || '暂无信号记录' }}</span>
                </div>
                <em>{{ card.signal.items.length }} 只</em>
              </article>
            </div>
            <div v-if="signalHistoryChips.length" class="signal-history-strip">
              <span>信号历史</span>
              <div>
                <button
                  v-for="chip in signalHistoryChips"
                  :key="chip.key"
                  class="signal-history-chip"
                  :class="`signal-history-${chip.tone}`"
                  type="button"
                >
                  {{ chip.label }}
                </button>
              </div>
            </div>
          </section>

          <section class="panel research-card operation-panel decision-action-card">
            <button class="primary-btn" type="button" :disabled="backtestActionPending" @click="rerunCurrentStrategy">
              {{ rerunButtonText }}
            </button>
            <p v-if="backtestActionMessage" class="backtest-action-note">{{ backtestActionMessage }}</p>
            <a class="secondary-btn" :href="strategyReportUrl" target="_blank" rel="noreferrer">导出报告</a>
            <div class="more-action-list">
              <span class="more-action-title">更多操作</span>
              <button type="button" disabled>对比基准</button>
              <button type="button" disabled>克隆策略</button>
              <button type="button" disabled>设置预警</button>
              <button type="button" disabled class="danger">停止运行</button>
            </div>
          </section>

        </aside>
      </div>
    </template>
  </section>
</template>
