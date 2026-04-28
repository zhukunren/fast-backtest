<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch, watchEffect } from 'vue'
import { buildLegacyDetailUrl, hasSeparateLegacyOrigin } from '../../utils/legacy'
import {
  fetchLibraryAnalysis,
  fetchLibraryDetail,
  fetchLibraryHoldings,
  fetchLibraryMetrics,
  fetchLibraryNetValue,
  fetchLibraryTrades,
  libraryReportUrl,
} from '../../api/library'
import PanelSummaryCard from '../../components/PanelSummaryCard.vue'
import DataTable from '../../components/DataTable.vue'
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
const netValue = ref<NetValuePayload | null>(null)
const focusDate = ref('')
const holdingsDisplayMode = ref<HoldingsDisplayMode>('simple')
const holdingsCurrentView = ref<HoldingsCurrentView>('detail')
const holdingsHistorySearch = ref('')
const holdingsSlotFilter = ref('all')
const holdingsDirectionFilter = ref<'all' | 'buy' | 'sell' | 'hold'>('all')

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
const summaryCards = computed(() => {
  return [
    { label: '累计收益', value: formatPercent(entry.value.cum_return), valueClass: metricTrendClass(entry.value.cum_return) },
    { label: '最大回撤', value: formatDrawdown(entry.value.max_drawdown), valueClass: '' },
    { label: '胜率', value: formatPercent(entry.value.win_rate), valueClass: '' },
    { label: '交易笔数', value: formatInteger(entry.value.trade_count), valueClass: '' },
  ]
})
const derivedMetricCards = computed(() => {
  if (!metrics.value) return []
  return [
    { label: '年化收益', value: formatPercent(metrics.value.ann_return), valueClass: metricTrendClass(metrics.value.ann_return) },
    { label: '夏普比率', value: formatPlainNumber(metrics.value.sharpe, 4), valueClass: '' },
    { label: 'Calmar', value: formatPlainNumber(metrics.value.calmar, 4), valueClass: '' },
    { label: '最大回撤天数', value: formatInteger(metrics.value.max_dd_days), valueClass: '' },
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
const holdingsModeOptions = computed(() => ([
  { value: 'simple' as HoldingsDisplayMode, label: '普通模式' },
  { value: 'pro' as HoldingsDisplayMode, label: '专业模式' },
]))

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
const orderColumns = computed<TableColumn[]>(() => {
  const rawColumns = Array.isArray(trades.value?.order_columns) ? trades.value.order_columns : []
  if (rawColumns.length) return rawColumns.map(column => ({ key: column, label: column }))
  const sample = Array.isArray(trades.value?.order_records) ? trades.value?.order_records?.[0] : null
  return sample ? Object.keys(sample).map(column => ({ key: column, label: column })) : []
})
const orderRows = computed<TableRow[]>(() => Array.isArray(trades.value?.order_records) ? trades.value.order_records : [])
const showLegacyDetailLink = computed(() => hasSeparateLegacyOrigin())
const legacyDetailUrl = computed(() => buildLegacyDetailUrl(props.name))
const pageTitle = computed(() => entry.value.title || props.name)
const detailStatusClass = computed(() => statusClass(entry.value.status))

watchEffect(() => {
  document.title = `${pageTitle.value} - 策略详情`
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
  netValue.value = null

  const [detailResult, netValueResult, tradesResult, holdingsResult, metricsResult, analysisResult] = await Promise.allSettled([
    fetchLibraryDetail(props.name),
    fetchLibraryNetValue(props.name),
    fetchLibraryTrades(props.name),
    fetchLibraryHoldings(props.name),
    fetchLibraryMetrics(props.name),
    fetchLibraryAnalysis(props.name),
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

function buildHoldingsCsv(rows: Array<Record<string, string | number | null>>): string {
  if (!rows.length) return ''
  const columns = Object.keys(rows[0])
  return `\uFEFF${[
    columns.map(csvEscapeCell).join(','),
    ...rows.map(row => columns.map(column => csvEscapeCell(row[column])).join(',')),
  ].join('\r\n')}`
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
  const strategyName = (props.name || 'strategy').replace(/[<>:"/\\|?*\x00-\x1F]+/g, '_')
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
  <section class="detail-layout">
    <div class="detail-page-nav">
      <a class="secondary-btn" href="/">返回策略列表</a>
      <button class="toolbar-btn" type="button" :disabled="loading" @click="loadPage">
        {{ loading ? '刷新中...' : '刷新详情' }}
      </button>
    </div>

    <section v-if="loading" class="panel">
      <div class="loading-state detail-page-feedback">正在加载详情、净值、持仓与账单数据...</div>
    </section>

    <section v-else-if="error" class="panel">
      <div class="error-state detail-page-feedback">{{ error }}</div>
    </section>

    <template v-else>
      <section class="detail-page-head">
        <div class="detail-page-main">
          <p class="eyebrow">Strategy Detail</p>
          <div class="detail-title-row">
            <h2 class="detail-page-title">{{ pageTitle }}</h2>
            <span class="status-pill" :class="detailStatusClass">{{ entry.status_label }}</span>
          </div>
          <p class="panel-note">最近更新：{{ formatTimestamp(entry.timestamp) }}</p>
        </div>
        <div class="detail-page-side">
          <div class="page-count">最终净值 {{ formatPlainNumber(entry.final_net_value, 4) }}</div>
          <span class="page-side-note">支持按焦点交易日查看账户摘要、当日持仓与当日成交。</span>
        </div>
      </section>

      <section class="panel">
        <div class="detail-metrics">
          <PanelSummaryCard
            v-for="card in summaryCards"
            :key="card.label"
            :label="card.label"
            :value="card.value"
            :value-class="card.valueClass"
          />
        </div>

        <div v-if="derivedMetricCards.length" class="detail-metrics detail-summary-grid-secondary">
          <PanelSummaryCard
            v-for="card in derivedMetricCards"
            :key="card.label"
            :label="card.label"
            :value="card.value"
            :value-class="card.valueClass"
          />
        </div>
      </section>

      <section class="panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title">研究分析与报告</h2>
            <p class="panel-note">基于本地净值、交易和每日持仓缓存生成样本质量、稳定性与风险诊断。</p>
          </div>
          <a
            class="secondary-btn"
            :href="strategyReportUrl"
            target="_blank"
            rel="noreferrer"
          >
            打开 Markdown 报告
          </a>
        </header>

        <div v-if="analysis" class="research-panel-body">
          <div class="detail-metrics research-metrics">
            <PanelSummaryCard
              v-for="card in researchMetricCards"
              :key="card.label"
              :label="card.label"
              :value="card.value"
              :value-class="card.valueClass"
            />
          </div>

          <div class="research-diagnostics">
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

          <div class="detail-subsection research-yearly-section">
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
        </div>
        <div v-else class="empty-state detail-page-feedback">
          暂无研究分析缓存，请确认策略已完成回测并生成有效净值曲线。
        </div>
      </section>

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

      <NetValueChartPanel
        :data="netValue"
        :focus-date="focusDate"
        @focus-date="focusDate = $event"
      />

      <ReturnHeatmapPanel :data="netValue" />

      <HoldingsHeatmapPanel :holdings="flattenedHoldings" />

      <TradeDistributionPanel :trades="tradeRecordsForDistribution" />

      <section v-if="showLegacyDetailLink" class="panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title">旧版入口</h2>
            <p class="panel-note">如需回滚核对，可直接打开旧版 Flask 详情页。</p>
          </div>
          <a
            class="secondary-btn"
            :href="legacyDetailUrl"
            target="_blank"
            rel="noreferrer"
          >
            打开旧版详情页
          </a>
        </header>
      </section>

      <section class="panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title">每日持仓回看</h2>
            <p class="panel-note">{{ holdingsStatusText }}</p>
          </div>
          <div class="detail-toolbar">
            <div class="range-chip-group">
              <button
                v-for="option in holdingsModeOptions"
                :key="option.value"
                class="toolbar-btn"
                type="button"
                :class="{ active: holdingsDisplayMode === option.value }"
                @click="holdingsDisplayMode = normalizeHoldingsDisplayMode(option.value)"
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
              {{ holdingsDisplayMode === 'simple' ? '普通模式聚焦总资产、今日盈亏、持仓盈亏与今日交易。' : '专业模式展示完整账户净值、资产、现金、持仓与盈亏口径。' }}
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

        <div v-if="showHoldingsHistory" class="detail-subsection">
          <div class="detail-subsection-head">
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
        </div>
      </section>

      <section class="panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title">账单记录</h2>
            <p class="panel-note">提供逐笔成交与订单流水，方便核对策略执行过程。</p>
          </div>
        </header>

        <div class="detail-subsection">
          <div class="detail-subsection-head">
            <h3>逐笔成交</h3>
            <span class="panel-note">共 {{ executionRows.length }} 条记录。</span>
          </div>
          <DataTable
            :columns="executionColumns"
            :rows="executionRows"
            empty-text="暂无逐笔成交记录。"
            compact
          />
        </div>

        <div class="detail-subsection">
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
      </section>
    </template>
  </section>
</template>
