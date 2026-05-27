<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import DataTable from '../../components/DataTable.vue'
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
import {
  buildHoldingsRowsByStock,
  getDailyHoldingsRowsForDate,
  holdingDirectionLabel,
} from './holdingsAggregation'
import type {
  DailyHoldingRow,
  DailyHoldingsPayload,
  DailyHoldingsSummary,
  LibraryAnalysisDiagnostic,
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  LibraryReviewResponse,
  NetValuePayload,
  StockAggregatedHoldingRow,
  TableRow,
  TradesPayload,
} from '../../types/library'

const NetValueChartPanel = defineAsyncComponent(() => import('../../components/NetValueChartPanel.vue'))
const ReturnHeatmapPanel = defineAsyncComponent(() => import('../../components/ReturnHeatmapPanel.vue'))
const HoldingsHeatmapPanel = defineAsyncComponent(() => import('../../components/HoldingsHeatmapPanel.vue'))
const TradeDistributionPanel = defineAsyncComponent(() => import('../../components/TradeDistributionPanel.vue'))

type WorkspaceView = 'overview' | 'positions' | 'trades' | 'diagnostics'
type LoadState = 'idle' | 'loading' | 'ready' | 'error'

interface TableColumn {
  key: string
  label: string
  align?: 'left' | 'center' | 'right'
}

interface NavigationItem {
  id: WorkspaceView
  label: string
  eyebrow: string
  count: string
}

interface DecisionMetric {
  key: string
  label: string
  value: string
  note: string
  tone: 'positive' | 'negative' | 'neutral' | 'warning'
}

interface InsightItem {
  label: string
  value: string
  note: string
}

interface RecentSignal {
  kind: 'buy' | 'sell'
  label: string
  date: string
  items: Array<{ code: string; name: string }>
}

interface DistributionTrade {
  stock_code: string
  stock_name: string
  entry_date: string
  exit_date: string
  holding_days: number
  return_rate: number
}

const HOLDING_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'slots_text', label: '槽位' },
  { key: 'shares', label: '股数', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'position_ratio', label: '仓位', align: 'right' },
]

const TRADE_COLUMNS: TableColumn[] = [
  { key: 'date', label: '日期' },
  { key: 'stock', label: '股票' },
  { key: 'direction', label: '方向', align: 'center' },
  { key: 'price', label: '价格', align: 'right' },
  { key: 'quantity', label: '数量', align: 'right' },
  { key: 'amount', label: '金额', align: 'right' },
  { key: 'pnl', label: '盈亏', align: 'right' },
]

const SCORE_COLUMNS: TableColumn[] = [
  { key: 'component', label: '维度' },
  { key: 'score', label: '得分', align: 'right' },
  { key: 'weight', label: '权重', align: 'right' },
]

const PERIOD_COLUMNS: TableColumn[] = [
  { key: 'period', label: '周期' },
  { key: 'return', label: '收益', align: 'right' },
  { key: 'max_drawdown', label: '最大回撤', align: 'right' },
  { key: 'day_count', label: '交易日', align: 'right' },
  { key: 'positive_days', label: '上涨日', align: 'right' },
  { key: 'negative_days', label: '下跌日', align: 'right' },
]

const REVIEW_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'holding_days', label: '持仓日', align: 'right' },
  { key: 'date_range', label: '区间' },
  { key: 'latest_holding_value', label: '最新市值', align: 'right' },
  { key: 'total_pnl', label: '总盈亏', align: 'right' },
  { key: 'trade_count', label: '交易数', align: 'right' },
]

const props = defineProps<{
  name: string
}>()

const activeView = ref<WorkspaceView>('overview')
const loadState = ref<LoadState>('loading')
const visualState = ref<LoadState>('idle')
const holdingsState = ref<LoadState>('idle')
const tradesState = ref<LoadState>('idle')
const error = ref('')
const focusDate = ref('')

const detail = ref<LibraryDetailResponse | null>(null)
const metrics = ref<LibraryMetricsResponse | null>(null)
const netValue = ref<NetValuePayload | null>(null)
const analysis = ref<LibraryAnalysisResponse | null>(null)
const holdings = ref<DailyHoldingsPayload | null>(null)
const trades = ref<TradesPayload | null>(null)
const review = ref<LibraryReviewResponse | null>(null)

let requestToken = 0

const entry = computed(() => ({
  name: String(detail.value?.name || props.name),
  title: String(detail.value?.title || detail.value?.name || props.name),
  status: String(detail.value?.status || 'idle'),
  statusLabel: String(detail.value?.status_label || '未知'),
  timestamp: typeof detail.value?.timestamp === 'string' ? detail.value.timestamp : '',
  cumReturn: readNumber(detail.value?.cum_return ?? metrics.value?.cum_return),
  maxDrawdown: readNumber(detail.value?.max_drawdown ?? metrics.value?.max_drawdown),
  winRate: readNumber(detail.value?.win_rate ?? metrics.value?.win_rate),
  tradeCount: readNumber(detail.value?.trade_count ?? metrics.value?.total_trades),
  finalNetValue: readNumber(detail.value?.final_net_value),
}))

const statusTone = computed(() => {
  const status = entry.value.status.toLowerCase()
  if (status === 'completed' || status === 'cached') return 'ok'
  if (status === 'failed' || status === 'error') return 'danger'
  return 'idle'
})

const scoreValue = computed(() => readNumber(analysis.value?.score?.value))
const latestDate = computed(() => {
  const dates = Array.isArray(netValue.value?.dates) ? netValue.value.dates : []
  return dates.length ? String(dates[dates.length - 1]) : focusDate.value || '-'
})
const holdingsDates = computed(() => holdings.value?.dates ?? [])
const latestHoldingDate = computed(() => holdingsDates.value.at(-1) || '')
const activeHoldingDate = computed(() => focusDate.value || latestHoldingDate.value)
const currentHoldingRows = computed<DailyHoldingRow[]>(() => getDailyHoldingsRowsForDate(holdings.value, activeHoldingDate.value))
const currentHoldingSummary = computed<DailyHoldingsSummary | null>(() => {
  if (!holdings.value || !activeHoldingDate.value) return null
  return holdings.value.summary_by_date?.[activeHoldingDate.value] ?? null
})

const navigationItems = computed<NavigationItem[]>(() => [
  { id: 'overview', label: '总览', eyebrow: 'Decision', count: scoreValue.value == null ? '-' : scoreValue.value.toFixed(0) },
  { id: 'positions', label: '持仓', eyebrow: 'Exposure', count: formatInteger(currentHoldingRows.value.length) },
  { id: 'trades', label: '交易', eyebrow: 'Flow', count: formatInteger(allTradeRows.value.length) },
  { id: 'diagnostics', label: '诊断', eyebrow: 'Quality', count: formatInteger(diagnostics.value.length) },
])

const decisionMetrics = computed<DecisionMetric[]>(() => [
  {
    key: 'cum_return',
    label: '累计收益',
    value: formatPercent(entry.value.cumReturn),
    note: `净值终点 ${formatNumber(entry.value.finalNetValue, 4)}`,
    tone: metricTone(entry.value.cumReturn, 0, -0.05),
  },
  {
    key: 'drawdown',
    label: '最大回撤',
    value: formatDrawdown(entry.value.maxDrawdown),
    note: `持续 ${formatDayCount(metrics.value?.max_dd_days)}`,
    tone: metricTone(readNumber(entry.value.maxDrawdown) == null ? null : -Math.abs(entry.value.maxDrawdown || 0), -0.08, -0.2),
  },
  {
    key: 'sharpe',
    label: '夏普',
    value: formatNumber(metrics.value?.sharpe, 2),
    note: `Calmar ${formatNumber(metrics.value?.calmar, 2)}`,
    tone: metricTone(metrics.value?.sharpe, 1, 0.3),
  },
  {
    key: 'win_rate',
    label: '胜率',
    value: formatPercent(entry.value.winRate),
    note: `${formatInteger(entry.value.tradeCount)} 笔样本`,
    tone: metricTone(entry.value.winRate, 0.55, 0.45),
  },
])

const researchInsights = computed<InsightItem[]>(() => [
  {
    label: '研究评分',
    value: scoreValue.value == null ? '-' : `${scoreValue.value.toFixed(1)} / 100`,
    note: analysis.value?.score?.grade ? `评级 ${analysis.value.score.grade}` : '等待分析缓存',
  },
  {
    label: '样本覆盖',
    value: formatPercent(analysis.value?.sample_quality?.holding_coverage),
    note: `${formatInteger(analysis.value?.sample_quality?.date_count)} 个交易日`,
  },
  {
    label: '正收益日',
    value: formatPercent(analysis.value?.return_profile?.positive_day_ratio),
    note: `正收益月 ${formatPercent(analysis.value?.return_profile?.positive_month_ratio)}`,
  },
  {
    label: '平均持仓',
    value: formatDayCount(metrics.value?.avg_holding_days),
    note: `中位数 ${formatDayCount(metrics.value?.median_holding_days)}`,
  },
])

const holdingsSummaryCards = computed<InsightItem[]>(() => {
  const summary = currentHoldingSummary.value
  return [
    { label: '总资产', value: formatMoney(summary?.asset), note: `净值 ${formatNumber(summary?.net_value, 4)}` },
    { label: '现金', value: formatMoney(summary?.cash), note: `持仓市值 ${formatMoney(summary?.position_value)}` },
    { label: '今日盈亏', value: formatSignedMoney(summary?.daily_pnl), note: `日收益 ${formatPercent(summary?.daily_return)}` },
    { label: '浮动盈亏', value: formatSignedMoney(summary?.unrealized_pnl), note: `${formatInteger(summary?.holding_count)} 只持仓` },
  ]
})

const currentHoldingTableRows = computed<TableRow[]>(() => {
  return buildHoldingsRowsByStock(currentHoldingRows.value)
    .slice(0, 40)
    .map(row => formatHoldingRow(row))
})

const holdingsHeatmapData = computed(() => {
  if (!holdings.value) return null
  return holdings.value.dates
    .map(date => {
      const summary = holdings.value?.summary_by_date?.[date]
      const ratio = readNumber(summary?.position_value) != null && readNumber(summary?.asset)
        ? Number(summary?.position_value) / Number(summary?.asset)
        : averagePositionRatio(getDailyHoldingsRowsForDate(holdings.value, date))
      return ratio == null ? null : { trade_date: date, position_ratio: ratio }
    })
    .filter((item): item is { trade_date: string; position_ratio: number } => item != null)
})

const allTradeRows = computed<TableRow[]>(() => {
  const records = [
    ...(Array.isArray(trades.value?.execution_records) ? trades.value.execution_records : []),
    ...(Array.isArray(trades.value?.records) ? trades.value.records : []),
  ]
  return records
})

const recentTradeRows = computed<TableRow[]>(() => {
  return allTradeRows.value.slice(0, 30).map(formatTradeRow)
})

const distributionTrades = computed<DistributionTrade[] | null>(() => {
  const source = review.value?.top_trades?.length ? review.value.top_trades : allTradeRows.value
  const rows = source
    .map(row => buildDistributionTrade(row))
    .filter((row): row is DistributionTrade => row != null)
  return rows.length ? rows : null
})

const latestSignals = computed<RecentSignal[]>(() => {
  const buy = resolveLatestSignal('buy')
  const sell = resolveLatestSignal('sell')
  return [
    { kind: 'buy', label: '最近买入', date: buy.date, items: buy.items },
    { kind: 'sell', label: '最近卖出', date: sell.date, items: sell.items },
  ]
})

const diagnostics = computed<LibraryAnalysisDiagnostic[]>(() => [
  ...(analysis.value?.diagnostics ?? []),
  ...(analysis.value?.sample_quality?.warnings ?? []).map(warning => ({
    code: warning.code,
    label: warning.label,
    severity: 'warning',
  })),
])

const scoreRows = computed<TableRow[]>(() => {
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
    score: formatNumber(components[key as keyof typeof components], 1),
    weight: formatPercent(weights[key as keyof typeof weights]),
  }))
})

const periodRows = computed<TableRow[]>(() => {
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

const reviewRows = computed<TableRow[]>(() => {
  const rows = review.value?.stocks ?? []
  return rows.slice(0, 30).map(row => ({
    stock: [row.code, row.name].filter(Boolean).join(' ') || '-',
    holding_days: formatInteger(row.holding_days),
    date_range: [row.first_date, row.last_date].filter(Boolean).join(' ~ ') || '-',
    latest_holding_value: formatMoney(row.latest_holding_value),
    total_pnl: formatSignedMoney(row.total_pnl),
    trade_count: formatInteger(row.trade_count),
  }))
})

const riskPosture = computed(() => {
  const score = scoreValue.value
  const drawdown = Math.abs(readNumber(entry.value.maxDrawdown) ?? 0)
  const sharpe = readNumber(metrics.value?.sharpe)
  if (score != null && score >= 70 && drawdown <= 0.12 && (sharpe == null || sharpe >= 1)) return '可进入候选池'
  if (drawdown >= 0.25 || (score != null && score < 45)) return '需要人工复核'
  return '观察名单'
})

const reportUrl = computed(() => libraryReportUrl(props.name))

watch(() => props.name, () => {
  loadAllData()
})

watch(activeView, view => {
  if (view === 'positions') loadHoldingsData()
  if (view === 'trades') loadTradesData()
})

watch(holdingsDates, dates => {
  if (!focusDate.value && dates.length) focusDate.value = dates[dates.length - 1]
})

onMounted(() => {
  loadAllData()
})

async function loadAllData() {
  const token = ++requestToken
  loadState.value = 'loading'
  visualState.value = 'idle'
  holdingsState.value = 'idle'
  tradesState.value = 'idle'
  error.value = ''
  detail.value = null
  metrics.value = null
  netValue.value = null
  analysis.value = null
  holdings.value = null
  trades.value = null
  review.value = null
  focusDate.value = ''

  try {
    const [detailRes, metricsRes] = await Promise.all([
      fetchLibraryDetail(props.name),
      fetchLibraryMetrics(props.name),
    ])
    if (token !== requestToken) return
    detail.value = detailRes
    metrics.value = metricsRes
    loadState.value = 'ready'
    await loadVisualData(token)
  } catch (err) {
    if (token !== requestToken) return
    console.error(err)
    error.value = err instanceof Error ? err.message : '加载策略详情失败'
    loadState.value = 'error'
  }
}

async function loadVisualData(token = requestToken) {
  visualState.value = 'loading'
  try {
    const [netValueRes, analysisRes] = await Promise.all([
      fetchLibraryNetValue(props.name),
      fetchLibraryAnalysis(props.name),
    ])
    if (token !== requestToken) return
    netValue.value = netValueRes
    analysis.value = analysisRes
    focusDate.value = netValueRes.dates?.at(-1) || ''
    visualState.value = 'ready'
  } catch (err) {
    if (token !== requestToken) return
    console.error(err)
    visualState.value = 'error'
  }
}

async function loadHoldingsData() {
  if (holdings.value || holdingsState.value === 'loading') return
  holdingsState.value = 'loading'
  try {
    holdings.value = await fetchLibraryHoldings(props.name)
    focusDate.value = holdings.value.dates?.at(-1) || focusDate.value
    holdingsState.value = 'ready'
  } catch (err) {
    console.error(err)
    holdingsState.value = 'error'
  }
}

async function loadTradesData() {
  if ((trades.value && review.value) || tradesState.value === 'loading') return
  tradesState.value = 'loading'
  try {
    const [tradesRes, reviewRes] = await Promise.all([
      fetchLibraryTrades(props.name),
      fetchLibraryReview(props.name),
    ])
    trades.value = tradesRes
    review.value = reviewRes
    tradesState.value = 'ready'
  } catch (err) {
    console.error(err)
    tradesState.value = 'error'
  }
}

function switchView(view: WorkspaceView) {
  activeView.value = view
}

function shiftFocus(delta: number) {
  const dates = holdingsDates.value.length ? holdingsDates.value : (netValue.value?.dates ?? [])
  if (!dates.length) return
  const current = focusDate.value || dates.at(-1) || ''
  const index = Math.max(0, dates.indexOf(current))
  const next = Math.max(0, Math.min(dates.length - 1, index + delta))
  focusDate.value = dates[next] || current
}

function resolveLatestSignal(kind: 'buy' | 'sell') {
  const rows = allTradeRows.value
  const candidates = rows
    .filter(row => inferDirection(row) === kind)
    .map(row => ({
      date: readDate(row),
      code: readText(row, ['code', 'stock_code', 'symbol', '证券代码']),
      name: readText(row, ['name', 'stock_name', 'stock', '证券名称']),
    }))
    .filter(row => row.date && row.code)
    .sort((left, right) => right.date.localeCompare(left.date))
  const date = candidates[0]?.date || ''
  return {
    date,
    items: candidates
      .filter(row => row.date === date)
      .slice(0, 8)
      .map(row => ({ code: row.code, name: row.name })),
  }
}

function inferDirection(row: TableRow): 'buy' | 'sell' | 'hold' {
  const raw = readText(row, ['direction', 'side', 'action', 'dir', 'type', '方向', '操作']).toLowerCase()
  if (raw.includes('buy') || raw.includes('买')) return 'buy'
  if (raw.includes('sell') || raw.includes('卖')) return 'sell'
  return 'hold'
}

function readDate(row: TableRow): string {
  return readText(row, ['trade_date', 'date', 'entry_date', 'exit_date', '成交日期', '日期']).slice(0, 10)
}

function readText(row: TableRow, keys: string[]): string {
  for (const key of keys) {
    const value = row[key]
    if (value != null && value !== '') return String(value)
  }
  return ''
}

function readNumber(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value.replaceAll(',', '').replace('%', ''))
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function averagePositionRatio(rows: DailyHoldingRow[]): number | null {
  const values = rows
    .map(row => readNumber(row.effective_position_ratio ?? row.utilization_rate))
    .filter((value): value is number => value != null)
  if (!values.length) return null
  return values.reduce((sum, value) => sum + value, 0)
}

function metricTone(value: unknown, good: number, weak: number): DecisionMetric['tone'] {
  const numeric = readNumber(value)
  if (numeric == null) return 'neutral'
  if (numeric >= good) return 'positive'
  if (numeric <= weak) return 'negative'
  return 'warning'
}

function buildDistributionTrade(row: TableRow): DistributionTrade | null {
  const entryDate = readText(row, ['entry_date', 'buy_date', 'open_date', 'trade_date', 'date'])
  const exitDate = readText(row, ['exit_date', 'sell_date', 'close_date', 'trade_date', 'date'])
  const code = readText(row, ['stock_code', 'code', 'symbol'])
  if (!entryDate || !exitDate) return null
  return {
    stock_code: code,
    stock_name: readText(row, ['stock_name', 'name', 'stock']),
    entry_date: entryDate,
    exit_date: exitDate,
    holding_days: readNumber(row.holding_days ?? row.days) ?? 0,
    return_rate: normalizeReturnRate(readNumber(row.return_rate ?? row.return ?? row.pnl_rate ?? row.profit_rate)),
  }
}

function normalizeReturnRate(value: number | null): number {
  if (value == null) return 0
  return Math.abs(value) > 1 ? value / 100 : value
}

function formatHoldingRow(row: StockAggregatedHoldingRow): TableRow {
  return {
    stock: [row.code, row.name].filter(Boolean).join(' ') || '-',
    slots_text: String(row.slots_text || '-'),
    shares: formatInteger(row.shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    position_ratio: formatPercent(row.position_ratio),
  }
}

function formatTradeRow(row: TableRow): TableRow {
  const direction = inferDirection(row)
  return {
    date: readDate(row) || '-',
    stock: [readText(row, ['code', 'stock_code', 'symbol']), readText(row, ['name', 'stock_name', 'stock'])].filter(Boolean).join(' ') || '-',
    direction: direction === 'buy' || direction === 'sell' ? holdingDirectionLabel(direction) : '-',
    price: formatNumber(row.price ?? row.fill_price ?? row.close, 2),
    quantity: formatInteger(row.quantity ?? row.shares ?? row.volume),
    amount: formatMoney(row.amount ?? row.value ?? row.trade_value),
    pnl: formatSignedMoney(row.pnl ?? row.realized_pnl ?? row.profit),
  }
}

function formatPercent(value: unknown): string {
  const numeric = readNumber(value)
  if (numeric == null) return '-'
  return `${(numeric * 100).toFixed(2)}%`
}

function formatDrawdown(value: unknown): string {
  const numeric = readNumber(value)
  if (numeric == null) return '-'
  return `-${(Math.abs(numeric) * 100).toFixed(2)}%`
}

function formatNumber(value: unknown, digits: number): string {
  const numeric = readNumber(value)
  if (numeric == null) return '-'
  return numeric.toFixed(digits)
}

function formatInteger(value: unknown): string {
  const numeric = readNumber(value)
  if (numeric == null) return '0'
  return Math.round(numeric).toLocaleString('zh-CN')
}

function formatDayCount(value: unknown): string {
  const numeric = readNumber(value)
  if (numeric == null) return '-'
  return `${Math.round(numeric)} 天`
}

function formatMoney(value: unknown): string {
  const numeric = readNumber(value)
  if (numeric == null) return '-'
  return numeric.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

function formatSignedMoney(value: unknown): string {
  const numeric = readNumber(value)
  if (numeric == null) return '-'
  const prefix = numeric > 0 ? '+' : ''
  return `${prefix}${numeric.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`
}
</script>

<template>
  <section class="modern-detail-page">
    <div v-if="loadState === 'loading'" class="modern-loading" role="status">
      <div class="modern-loading-mark"></div>
      <div>
        <p class="modern-loading-title">正在装载研究工作台</p>
        <p class="modern-loading-note">{{ props.name }}</p>
      </div>
    </div>

    <div v-else-if="loadState === 'error'" class="modern-error" role="alert">
      <p class="modern-kicker">Load Failed</p>
      <h1>策略详情加载失败</h1>
      <p>{{ error }}</p>
      <button class="modern-primary-btn" type="button" @click="loadAllData">重试</button>
    </div>

    <template v-else>
      <header class="modern-hero">
        <div class="modern-hero-main">
          <div class="modern-breadcrumb">
            <a href="/">策略库</a>
            <span>/</span>
            <span>现代详情页</span>
          </div>
          <div class="modern-title-row">
            <div class="modern-avatar" aria-hidden="true">{{ entry.title.slice(0, 1).toUpperCase() }}</div>
            <div>
              <p class="modern-kicker">Strategy Research Workspace</p>
              <h1>{{ entry.title }}</h1>
              <div class="modern-meta-line">
                <code>{{ entry.name }}</code>
                <span class="modern-status" :class="statusTone">{{ entry.statusLabel }}</span>
                <span>最后更新 {{ entry.timestamp || '-' }}</span>
              </div>
            </div>
          </div>
        </div>
        <aside class="modern-decision-strip" aria-label="策略决策摘要">
          <div>
            <span class="modern-strip-label">结论</span>
            <strong>{{ riskPosture }}</strong>
          </div>
          <div>
            <span class="modern-strip-label">评分</span>
            <strong>{{ scoreValue == null ? '-' : scoreValue.toFixed(1) }}</strong>
          </div>
          <a class="modern-report-link" :href="`/strategy/${encodeURIComponent(props.name)}/codex`">Codex 开发</a>
          <a class="modern-report-link" :href="reportUrl" target="_blank" rel="noreferrer">报告</a>
        </aside>
      </header>

      <section class="modern-metric-rail" aria-label="核心指标">
        <article
          v-for="metric in decisionMetrics"
          :key="metric.key"
          class="modern-metric"
          :class="metric.tone"
        >
          <span>{{ metric.label }}</span>
          <strong>{{ metric.value }}</strong>
          <small>{{ metric.note }}</small>
        </article>
      </section>

      <div class="modern-workspace">
        <aside class="modern-sidebar" aria-label="详情页导航">
          <nav class="modern-view-nav">
            <button
              v-for="item in navigationItems"
              :key="item.id"
              class="modern-nav-button"
              type="button"
              :class="{ active: activeView === item.id }"
              @click="switchView(item.id)"
            >
              <span>{{ item.eyebrow }}</span>
              <strong>{{ item.label }}</strong>
              <em>{{ item.count }}</em>
            </button>
          </nav>
          <div class="modern-side-section">
            <span class="modern-side-label">焦点日期</span>
            <strong>{{ focusDate || latestDate }}</strong>
            <div class="modern-stepper">
              <button type="button" :disabled="!(holdingsDates.length || netValue?.dates?.length)" @click="shiftFocus(-1)">上一日</button>
              <button type="button" :disabled="!(holdingsDates.length || netValue?.dates?.length)" @click="shiftFocus(1)">下一日</button>
            </div>
          </div>
          <div class="modern-side-section">
            <span class="modern-side-label">数据状态</span>
            <ul class="modern-health-list">
              <li><span>指标</span><strong>ready</strong></li>
              <li><span>图表</span><strong>{{ visualState }}</strong></li>
              <li><span>持仓</span><strong>{{ holdingsState }}</strong></li>
              <li><span>交易</span><strong>{{ tradesState }}</strong></li>
            </ul>
          </div>
        </aside>

        <main class="modern-canvas">
          <section v-if="activeView === 'overview'" class="modern-section-stack">
            <div class="modern-section-head">
              <div>
                <p class="modern-kicker">Overview</p>
                <h2>绩效、风险和样本质量</h2>
              </div>
              <p>默认聚焦可直接用于决策的指标；明细表和核对入口后置。</p>
            </div>

            <div class="modern-insight-grid">
              <article v-for="item in researchInsights" :key="item.label" class="modern-insight">
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}</strong>
                <small>{{ item.note }}</small>
              </article>
            </div>

            <NetValueChartPanel :data="netValue" :focus-date="focusDate" @focus-date="focusDate = $event" />

            <div class="modern-chart-grid">
              <ReturnHeatmapPanel :data="netValue" />
              <section class="modern-panel">
                <header class="modern-panel-head">
                  <div>
                    <h3>年度切片</h3>
                    <p>快速检查收益是否集中在少数年份。</p>
                  </div>
                </header>
                <DataTable :columns="PERIOD_COLUMNS" :rows="periodRows" empty-text="暂无年度表现。" compact />
              </section>
            </div>
          </section>

          <section v-else-if="activeView === 'positions'" class="modern-section-stack">
            <div class="modern-section-head">
              <div>
                <p class="modern-kicker">Positions</p>
                <h2>当前暴露与持仓结构</h2>
              </div>
              <button class="modern-secondary-btn" type="button" @click="loadHoldingsData">刷新持仓</button>
            </div>

            <div v-if="holdingsState === 'loading'" class="modern-inline-state">正在加载每日持仓...</div>
            <div v-else-if="holdingsState === 'error'" class="modern-inline-state danger">持仓数据加载失败。</div>
            <template v-else>
              <div class="modern-insight-grid">
                <article v-for="item in holdingsSummaryCards" :key="item.label" class="modern-insight">
                  <span>{{ item.label }}</span>
                  <strong>{{ item.value }}</strong>
                  <small>{{ item.note }}</small>
                </article>
              </div>
              <HoldingsHeatmapPanel :holdings="holdingsHeatmapData" />
              <section class="modern-panel">
                <header class="modern-panel-head">
                  <div>
                    <h3>{{ activeHoldingDate || '当前日期' }} 持仓 Top 40</h3>
                    <p>按股票聚合多个槽位，减少重复行干扰。</p>
                  </div>
                </header>
                <DataTable :columns="HOLDING_COLUMNS" :rows="currentHoldingTableRows" empty-text="当前日期没有持仓。" compact />
              </section>
            </template>
          </section>

          <section v-else-if="activeView === 'trades'" class="modern-section-stack">
            <div class="modern-section-head">
              <div>
                <p class="modern-kicker">Trades</p>
                <h2>交易流、最近信号和股票复盘</h2>
              </div>
              <button class="modern-secondary-btn" type="button" @click="loadTradesData">刷新交易</button>
            </div>

            <div v-if="tradesState === 'loading'" class="modern-inline-state">正在加载交易和复盘数据...</div>
            <div v-else-if="tradesState === 'error'" class="modern-inline-state danger">交易数据加载失败。</div>
            <template v-else>
              <div class="modern-signal-grid">
                <article v-for="signal in latestSignals" :key="signal.kind" class="modern-signal" :class="signal.kind">
                  <div>
                    <span>{{ signal.label }}</span>
                    <strong>{{ signal.date || '-' }}</strong>
                  </div>
                  <div v-if="signal.items.length" class="modern-stock-pills">
                    <span v-for="item in signal.items" :key="`${signal.kind}-${item.code}`">
                      {{ [item.code, item.name].filter(Boolean).join(' ') }}
                    </span>
                  </div>
                  <p v-else>暂无{{ signal.label.replace('最近', '') }}记录。</p>
                </article>
              </div>

              <TradeDistributionPanel :trades="distributionTrades" />

              <section class="modern-panel">
                <header class="modern-panel-head">
                  <div>
                    <h3>最近交易</h3>
                    <p>优先展示逐笔成交记录，缺失时回退到基础交易记录。</p>
                  </div>
                </header>
                <DataTable :columns="TRADE_COLUMNS" :rows="recentTradeRows" empty-text="暂无交易记录。" compact />
              </section>

              <section class="modern-panel">
                <header class="modern-panel-head">
                  <div>
                    <h3>股票复盘 Top 30</h3>
                    <p>定位主要贡献和拖累来源。</p>
                  </div>
                </header>
                <DataTable :columns="REVIEW_COLUMNS" :rows="reviewRows" empty-text="暂无股票复盘数据。" compact />
              </section>
            </template>
          </section>

          <section v-else class="modern-section-stack">
            <div class="modern-section-head">
              <div>
                <p class="modern-kicker">Diagnostics</p>
                <h2>评分拆解与质量诊断</h2>
              </div>
              <p>用于判断策略是否具备进入组合候选池的基础条件。</p>
            </div>

            <div class="modern-diagnostic-grid">
              <article
                v-for="item in diagnostics"
                :key="item.code"
                class="modern-diagnostic"
                :class="item.severity || 'info'"
              >
                <span>{{ item.severity || 'info' }}</span>
                <strong>{{ item.label }}</strong>
                <p>{{ item.detail || item.code }}</p>
              </article>
              <article v-if="!diagnostics.length" class="modern-diagnostic info">
                <span>ok</span>
                <strong>暂无显著诊断问题</strong>
                <p>当前分析缓存没有返回 warning 或 danger 项。</p>
              </article>
            </div>

            <section class="modern-panel">
              <header class="modern-panel-head">
                <div>
                  <h3>评分拆解</h3>
                  <p>收益、风险、稳定性、交易质量和样本质量的加权结果。</p>
                </div>
              </header>
              <DataTable :columns="SCORE_COLUMNS" :rows="scoreRows" empty-text="暂无评分拆解。" compact />
            </section>
          </section>
        </main>
      </div>
    </template>
  </section>
</template>

<style scoped>
.modern-detail-page {
  --modern-bg: #f4f7fb;
  --modern-surface: #ffffff;
  --modern-surface-soft: #f8fafc;
  --modern-border: #dbe4ee;
  --modern-text: #102033;
  --modern-muted: #64748b;
  --modern-faint: #8a9aab;
  --modern-blue: #1f4f8d;
  --modern-cyan: #0f766e;
  --modern-gold: #b45309;
  --modern-red: #b91c1c;
  --modern-green: #15803d;
  min-height: 100vh;
  color: var(--modern-text);
}

.modern-loading,
.modern-error {
  min-height: 560px;
  display: grid;
  place-items: center;
  gap: 18px;
  padding: 48px;
  border: 1px solid var(--modern-border);
  border-radius: 24px;
  background: linear-gradient(180deg, #ffffff, #f8fafc);
  text-align: center;
}

.modern-loading-mark {
  width: 42px;
  height: 42px;
  border: 3px solid #dbe4ee;
  border-top-color: var(--modern-blue);
  border-radius: 50%;
  animation: modern-spin 0.9s linear infinite;
}

.modern-loading-title,
.modern-error h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 800;
}

.modern-loading-note,
.modern-error p {
  margin: 8px 0 0;
  color: var(--modern-muted);
}

.modern-hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 360px);
  gap: 18px;
  align-items: stretch;
  margin-bottom: 16px;
}

.modern-hero-main,
.modern-decision-strip,
.modern-metric,
.modern-sidebar,
.modern-panel,
.modern-insight,
.modern-signal,
.modern-diagnostic {
  border: 1px solid rgba(219, 228, 238, 0.95);
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.98), rgba(248, 250, 252, 0.96));
  box-shadow: 0 16px 34px rgba(15, 23, 42, 0.06);
}

.modern-hero-main {
  padding: 24px;
  border-radius: 24px;
}

.modern-breadcrumb,
.modern-meta-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--modern-muted);
  font-size: 13px;
}

.modern-breadcrumb a {
  color: var(--modern-blue);
  font-weight: 700;
}

.modern-title-row {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 18px;
  min-width: 0;
}

.modern-avatar {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  border-radius: 18px;
  background: linear-gradient(135deg, #1f4f8d, #0f766e);
  color: #ffffff;
  font-size: 28px;
  font-weight: 900;
  flex: 0 0 auto;
}

.modern-kicker {
  margin: 0 0 7px;
  color: var(--modern-faint);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.modern-title-row h1,
.modern-section-head h2 {
  margin: 0;
  font-size: clamp(28px, 4vw, 46px);
  line-height: 1.04;
  letter-spacing: 0;
}

.modern-meta-line {
  margin-top: 12px;
}

.modern-meta-line code {
  padding: 4px 8px;
  border-radius: 8px;
  background: rgba(31, 79, 141, 0.08);
  color: var(--modern-blue);
  font-family: Consolas, 'SFMono-Regular', monospace;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.modern-status {
  padding: 4px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 800;
}

.modern-status.ok {
  background: rgba(21, 128, 61, 0.1);
  color: var(--modern-green);
}

.modern-status.danger {
  background: rgba(185, 28, 28, 0.1);
  color: var(--modern-red);
}

.modern-status.idle {
  background: rgba(100, 116, 139, 0.1);
  color: #475569;
}

.modern-decision-strip {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-content: center;
  padding: 20px;
  border-radius: 24px;
}

.modern-decision-strip div {
  display: grid;
  gap: 8px;
  padding: 14px;
  border-radius: 16px;
  background: var(--modern-surface-soft);
}

.modern-strip-label,
.modern-side-label,
.modern-insight span,
.modern-metric span,
.modern-signal span,
.modern-diagnostic span {
  color: var(--modern-faint);
  font-size: 12px;
  font-weight: 800;
}

.modern-decision-strip strong {
  font-size: 20px;
  line-height: 1.2;
}

.modern-report-link {
  grid-column: 1 / -1;
  display: inline-flex;
  justify-content: center;
  padding: 11px 14px;
  border-radius: 14px;
  background: var(--modern-blue);
  color: #ffffff;
  font-weight: 800;
}

.modern-metric-rail {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.modern-metric {
  display: grid;
  gap: 8px;
  min-height: 132px;
  padding: 18px;
  border-radius: 20px;
}

.modern-metric strong {
  font-family: Consolas, 'SFMono-Regular', monospace;
  font-size: clamp(24px, 3vw, 34px);
  line-height: 1;
}

.modern-metric small,
.modern-insight small,
.modern-panel-head p,
.modern-section-head p,
.modern-signal p,
.modern-diagnostic p {
  margin: 0;
  color: var(--modern-muted);
  font-size: 13px;
  line-height: 1.5;
}

.modern-metric.positive strong {
  color: var(--modern-green);
}

.modern-metric.negative strong {
  color: var(--modern-red);
}

.modern-metric.warning strong {
  color: var(--modern-gold);
}

.modern-workspace {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.modern-sidebar {
  position: sticky;
  top: 18px;
  display: grid;
  gap: 14px;
  padding: 14px;
  border-radius: 22px;
}

.modern-view-nav {
  display: grid;
  gap: 8px;
}

.modern-nav-button {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 10px;
  width: 100%;
  padding: 13px;
  border: 1px solid transparent;
  border-radius: 16px;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}

.modern-nav-button:hover,
.modern-nav-button.active {
  border-color: rgba(31, 79, 141, 0.18);
  background: rgba(31, 79, 141, 0.07);
}

.modern-nav-button span {
  grid-column: 1 / -1;
  color: var(--modern-faint);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.modern-nav-button strong {
  font-size: 15px;
}

.modern-nav-button em {
  color: var(--modern-blue);
  font-style: normal;
  font-weight: 900;
}

.modern-side-section {
  display: grid;
  gap: 10px;
  padding: 14px;
  border-radius: 16px;
  background: var(--modern-surface-soft);
}

.modern-stepper {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.modern-stepper button,
.modern-secondary-btn,
.modern-primary-btn {
  border: 1px solid rgba(31, 79, 141, 0.18);
  border-radius: 12px;
  background: #ffffff;
  color: var(--modern-blue);
  padding: 9px 12px;
  font-weight: 800;
  cursor: pointer;
}

.modern-stepper button:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.modern-primary-btn {
  background: var(--modern-blue);
  color: #ffffff;
}

.modern-health-list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.modern-health-list li {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  color: var(--modern-muted);
  font-size: 12px;
}

.modern-health-list strong {
  color: var(--modern-blue);
}

.modern-canvas,
.modern-section-stack {
  display: grid;
  gap: 16px;
  min-width: 0;
}

.modern-section-head {
  display: flex;
  justify-content: space-between;
  align-items: end;
  gap: 18px;
}

.modern-section-head h2 {
  font-size: clamp(24px, 3vw, 34px);
}

.modern-insight-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.modern-insight {
  display: grid;
  gap: 8px;
  min-height: 112px;
  padding: 16px;
  border-radius: 18px;
}

.modern-insight strong {
  font-family: Consolas, 'SFMono-Regular', monospace;
  font-size: 23px;
}

.modern-chart-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(340px, 0.82fr);
  gap: 16px;
}

.modern-panel {
  min-width: 0;
  border-radius: 22px;
  overflow: hidden;
}

.modern-panel-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 22px 14px;
}

.modern-panel-head h3 {
  margin: 0;
  font-size: 19px;
}

.modern-panel :deep(.data-table-wrap) {
  margin: 0 18px 18px;
}

.modern-inline-state {
  padding: 22px;
  border: 1px dashed var(--modern-border);
  border-radius: 18px;
  background: rgba(248, 250, 252, 0.86);
  color: var(--modern-muted);
}

.modern-inline-state.danger {
  color: var(--modern-red);
  background: rgba(254, 242, 242, 0.92);
}

.modern-signal-grid,
.modern-diagnostic-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.modern-signal,
.modern-diagnostic {
  display: grid;
  gap: 12px;
  padding: 18px;
  border-radius: 20px;
}

.modern-signal strong {
  display: block;
  margin-top: 6px;
  font-size: 19px;
}

.modern-signal.buy {
  box-shadow: inset 4px 0 0 rgba(185, 28, 28, 0.26), 0 16px 34px rgba(15, 23, 42, 0.06);
}

.modern-signal.sell {
  box-shadow: inset 4px 0 0 rgba(21, 128, 61, 0.26), 0 16px 34px rgba(15, 23, 42, 0.06);
}

.modern-stock-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.modern-stock-pills span {
  max-width: 100%;
  padding: 7px 10px;
  border-radius: 999px;
  background: rgba(31, 79, 141, 0.08);
  color: #24456f;
  font-size: 12px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.modern-diagnostic.warning {
  border-color: rgba(180, 83, 9, 0.22);
  background: rgba(255, 251, 235, 0.94);
}

.modern-diagnostic.danger,
.modern-diagnostic.error {
  border-color: rgba(185, 28, 28, 0.18);
  background: rgba(254, 242, 242, 0.94);
}

.modern-diagnostic.info {
  border-color: rgba(15, 118, 110, 0.18);
  background: rgba(240, 253, 250, 0.94);
}

.modern-diagnostic strong {
  font-size: 16px;
}

.modern-detail-page :deep(.panel) {
  border-radius: 22px;
  border-color: rgba(219, 228, 238, 0.95);
  box-shadow: 0 16px 34px rgba(15, 23, 42, 0.06);
}

.modern-detail-page :deep(.panel::before) {
  display: none;
}

@keyframes modern-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 1180px) {
  .modern-hero,
  .modern-workspace,
  .modern-chart-grid {
    grid-template-columns: 1fr;
  }

  .modern-sidebar {
    position: static;
  }

  .modern-view-nav {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 820px) {
  .modern-title-row,
  .modern-section-head {
    align-items: flex-start;
    flex-direction: column;
  }

  .modern-metric-rail,
  .modern-insight-grid,
  .modern-signal-grid,
  .modern-diagnostic-grid,
  .modern-view-nav {
    grid-template-columns: 1fr;
  }

  .modern-decision-strip {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 560px) {
  .modern-hero-main,
  .modern-decision-strip,
  .modern-metric,
  .modern-sidebar,
  .modern-panel-head,
  .modern-insight,
  .modern-signal,
  .modern-diagnostic {
    padding: 16px;
  }

  .modern-avatar {
    width: 52px;
    height: 52px;
    border-radius: 15px;
  }
}
</style>
