<script setup lang="ts">
import UserFacingMessage from '../../components/UserFacingMessage.vue'
import ResearchDossierHeader from '../../components/ResearchDossierHeader.vue'
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  provide,
  reactive,
  ref,
  watch,
  watchEffect,
  type Component,
} from 'vue'
import {
  ArrowLeft,
  ArrowUp,
  BookOpen,
  ChartLine,
  FolderOpen,
  ListChecks,
  ScrollText,
  Fingerprint,
  GitCompareArrows,
  ChartNoAxesCombined,
  CircleCheck,
  Info,
  MoreHorizontal,
  MessageCircle,
  Play,
  RefreshCw,
  ReceiptText,
  TriangleAlert,
  WalletCards,
} from '@lucide/vue'

import DetailHoldingsSection from './components/DetailHoldingsSection.vue'
import DetailLedgerSection from './components/DetailLedgerSection.vue'
import DetailMetricsDashboard from './components/DetailMetricsDashboard.vue'
import DetailOverviewSection from './components/DetailOverviewSection.vue'
import CollapsiblePanel from './components/CollapsiblePanel.vue'
import DetailPerformanceSection from './components/DetailPerformanceSection.vue'
import DetailReviewSection from './components/DetailReviewSection.vue'
import DetailRulesSection from './components/DetailRulesSection.vue'
import BacktestPeriodDialog from '../../components/BacktestPeriodDialog.vue'
import { useCompareSelection } from '../catalog/useCompareSelection'
import { buildDailyReturns } from '../../utils/chartDayDetails'

import {
  formatDateText,
  formatPercent,
  formatPlainNumber,
  metricTrendClass,
  normalizeDateKey,
  readNumber,
} from './detailFormatters'
import { useDetailBacktest } from './useDetailBacktest'
import { safeWorkspaceReturnTarget } from '../../app/researchRoutes'
import { DETAIL_PAGE_CONTEXT_KEY, type DetailPageContext } from './detailPageContext'

import { useStrategyData } from './composables/useStrategyData'
import { useStrategyHoldings } from './composables/useStrategyHoldings'
import { useStrategyLedger } from './composables/useStrategyLedger'
import {
  DETAIL_RANGE_OPTIONS,
  MARKET_STATE_COLUMNS,
  RESEARCH_YEARLY_COLUMNS,
  REVIEW_STOCK_COLUMNS,
  SCORE_COMPONENT_COLUMNS,
  useStrategyPerformance,
  type DetailRangeId,
} from './composables/useStrategyPerformance'
import { useStrategyRulesAndSignals } from './composables/useStrategyRulesAndSignals'
import { STOCK_DRILLDOWN, type StockSelection } from './stockDrilldown'

const NetValueChartPanel = defineAsyncComponent(() => import('../../components/NetValueChartPanel.vue'))
const BacktestHistoryPanel = defineAsyncComponent(() => import('./components/BacktestHistoryPanel.vue'))
const StockDrilldownDrawer = defineAsyncComponent(() => import('./components/StockDrilldownDrawer.vue'))
const StrategyAssistantPanel = defineAsyncComponent(() => import('./components/StrategyAssistantPanel.vue'))
const assistantConversationId = new URLSearchParams(window.location.search).get('assistant') || ''
const assistantOpen = ref(Boolean(assistantConversationId))
const assistantInterval = ref<{ start: string; end: string } | null>(null)
const assistantTradeContext = ref('')
const stockSelection = ref<StockSelection | null>(null)

const props = defineProps<{
  name: string
  returnTo?: string | null
}>()
const assistantContext = computed(
  () =>
    assistantTradeContext.value ||
    (assistantInterval.value
      ? `净值区间 ${assistantInterval.value.start} 至 ${assistantInterval.value.end}`
      : holdingsState.showcaseFocusDate.value
        ? `净值日期 ${holdingsState.showcaseFocusDate.value}`
        : `净值区间 ${performanceState.visibleDateRangeText.value}`),
)
function focusAssistantDate(date: string) {
  handleChartFocusDate(date)
  assistantTradeContext.value = ''
}
function selectAssistantInterval(range: { start: string; end: string } | null) {
  assistantInterval.value = range
  assistantTradeContext.value = ''
}
function locateAssistantEvidence(target: { kind: 'date' | 'stock'; value: string }) {
  if (target.kind === 'date') {
    activeSection.value = 'overview'
    visitedSections.value.add('overview')
    handleChartFocusDate(target.value)
  } else
    stockSelection.value = {
      symbol: target.value,
      date: holdingsState.showcaseFocusDate.value || '',
      generation: dataState.pageGeneration.value,
    }
}
async function askAboutTrade() {
  stockSelection.value = null
  await nextTick()
  assistantOpen.value = true
}
const emit = defineEmits<{
  'page-title': [page: { name: string; title: string }]
}>()

const returnHref = computed(() => safeWorkspaceReturnTarget(props.returnTo ?? null, 'strategies') || '/strategies')
const returnLabel = computed(() =>
  returnHref.value === '/'
    ? '返回研究总览'
    : returnHref.value.startsWith('/strategies/compare')
      ? '返回策略对比'
      : '返回策略库',
)

interface DetailSectionNavItem {
  id: string
  label: string
  note: string
  icon: Component
}

interface DetailSubsectionNavItem {
  id: string
  sectionId: string
  label: string
  anchorId: string
  expandPanels?: readonly string[]
}

const DETAIL_SECTIONS: ReadonlyArray<DetailSectionNavItem> = [
  { id: 'overview', label: '绩效表现', note: '净值与最新账户', icon: ChartLine },
  { id: 'review', label: '交易复盘', note: '信号与个股贡献', icon: ListChecks },
  { id: 'holdings', label: '持仓与仓位', note: '当前账户与历史快照', icon: WalletCards },
  { id: 'details', label: '交易账本', note: '逐笔成交与订单', icon: ScrollText },
  { id: 'rules', label: '策略规则', note: '买入、卖出与指标', icon: BookOpen },
  { id: 'performance', label: '研究诊断', note: '风险、分布与归因', icon: ChartNoAxesCombined },
]

const DETAIL_SUBSECTIONS: ReadonlyArray<DetailSubsectionNavItem> = [
  {
    id: 'rules/conditions',
    sectionId: 'rules',
    label: '买卖条件',
    anchorId: 'rules-conditions',
    expandPanels: ['strategyRules'],
  },
  {
    id: 'performance/distribution',
    sectionId: 'performance',
    label: '回撤与分布',
    anchorId: 'performance-distribution',
    expandPanels: ['tradeDistribution'],
  },
  {
    id: 'performance/risk',
    sectionId: 'performance',
    label: '风险研究',
    anchorId: 'performance-risk',
    expandPanels: ['advancedMetrics'],
  },
  {
    id: 'performance/cycles',
    sectionId: 'performance',
    label: '周期与市场',
    anchorId: 'performance-cycles',
    expandPanels: ['returnHeatmap'],
  },
  { id: 'holdings/current', sectionId: 'holdings', label: '当前持仓', anchorId: 'holdings-current' },
  {
    id: 'holdings/history',
    sectionId: 'holdings',
    label: '历史持仓',
    anchorId: 'holdings-history',
    expandPanels: ['holdingHistory'],
  },
  {
    id: 'holdings/heatmap',
    sectionId: 'holdings',
    label: '持仓热力',
    anchorId: 'holdings-heatmap',
    expandPanels: ['holdingsHeatmap'],
  },
  { id: 'review/signals', sectionId: 'review', label: '最近信号', anchorId: 'review-signals' },
  { id: 'review/holdings', sectionId: 'review', label: '持仓贡献', anchorId: 'review-holdings' },
  {
    id: 'review/stocks',
    sectionId: 'review',
    label: '个股复盘',
    anchorId: 'review-stocks',
    expandPanels: ['reviewStocks'],
  },
  { id: 'details/summary', sectionId: 'details', label: '账单摘要', anchorId: 'details-summary' },
  {
    id: 'details/executions',
    sectionId: 'details',
    label: '逐笔成交',
    anchorId: 'details-executions',
    expandPanels: ['executionRecords'],
  },
  {
    id: 'details/orders',
    sectionId: 'details',
    label: '订单流水',
    anchorId: 'details-orders',
    expandPanels: ['orderRecords'],
  },
]

const indexMedia = window.matchMedia('(min-width:1001px)')
const verticalIndex = ref(indexMedia.matches)
function updateIndexOrientation(event: MediaQueryListEvent) {
  verticalIndex.value = event.matches
}
const activeSection = ref('overview')
const visitedSections = ref(new Set(['overview']))
const activeSubsection = ref<string | null>(null)
const detailViewMode = ref<'simple' | 'advanced'>('advanced')
const isResearchMode = computed(() => detailViewMode.value === 'advanced')

const initialExpandedPanels: Record<string, boolean> = {
  strategyRules: true,
  accountOverview: false,
  advancedMetrics: false,
  metricsDetails: false,
  scoreDetails: false,
  marketState: false,
  marketOverview: false,
  dailyTrades: false,
  yearlyPerformance: false,
  returnHeatmap: false,
  holdingsHeatmap: false,
  tradeDistribution: false,
  holdingHistory: false,
  executionRecords: false,
  orderRecords: false,
  reviewStocks: false,
}
const expandedPanels = ref({ ...initialExpandedPanels })

function setPanelExpanded(panelId: string, expanded: boolean) {
  expandedPanels.value = {
    ...expandedPanels.value,
    [panelId]: expanded,
  }
  if (expanded) {
    if (panelId === 'holdingHistory' || panelId === 'holdingsHeatmap') {
      void dataState.ensureFullDataForSection('holdings')
    } else if (panelId === 'executionRecords' || panelId === 'orderRecords' || panelId === 'tradeDistribution') {
      void dataState.ensureFullDataForSection('details')
    }
  }
}

function returnToSectionTop() {
  const navigation = document.getElementById('strategy-summary')
  navigation?.scrollIntoView({ behavior: 'auto', block: 'start' })
  const control = window.matchMedia('(max-width:690px)').matches
    ? document.querySelector<HTMLSelectElement>('.archive-mobile-picker select')
    : document.getElementById(`repository-tab-control-${activeSection.value}`)
  control?.focus({ preventScroll: true })
}

async function handleTabKeydown(event: KeyboardEvent, sectionId: string) {
  const index = DETAIL_SECTIONS.findIndex((section) => section.id === sectionId)
  let next = index
  if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % DETAIL_SECTIONS.length
  else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp')
    next = (index - 1 + DETAIL_SECTIONS.length) % DETAIL_SECTIONS.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = DETAIL_SECTIONS.length - 1
  else return
  event.preventDefault()
  await scrollToSection(DETAIL_SECTIONS[next]!.id)
  document.getElementById(`repository-tab-control-${DETAIL_SECTIONS[next]!.id}`)?.focus({ preventScroll: true })
}

function setDetailViewMode(mode: 'simple' | 'advanced') {
  detailViewMode.value = mode
  holdingsState.holdingsDisplayMode.value = mode === 'advanced' ? 'pro' : 'simple'
  if (typeof window !== 'undefined') {
    window.localStorage.setItem('strategy-detail-view-mode', mode)
  }
}

// 1. Data Composable
const dataState = useStrategyData(() => props.name)
watch(
  () => [dataState.detail.value?.name, dataState.pageTitle.value, props.name] as const,
  ([name, title, requestedName]) => {
    if (name && name === requestedName) emit('page-title', { name, title })
  },
)
const definitionOnly = computed(() => dataState.detail.value?.view === 'definition')
const { selectedNames: comparisonNames, toggle: toggleComparison } = useCompareSelection(
  computed(() => [{ name: props.name, title: dataState.pageTitle.value }]),
)
const inComparison = computed(() => comparisonNames.value.includes(props.name))
const resultInformation = computed(() => [
  ...dataState.strategyMetaItems.value,
  { label: '策略标识', value: dataState.entry.value.name },
  { label: '回测结果版本', value: dataState.pageGeneration.value || '—' },
  { label: '源码版本', value: String(dataState.detail.value?.catalog_entry?.strategy_version || '—') },
  { label: '结果更新时间', value: dataState.detailCreatedDate.value || '—' },
])

function closeMoreActions(event: KeyboardEvent) {
  const disclosure = event.currentTarget as HTMLDetailsElement
  disclosure.open = false
  disclosure.querySelector<HTMLElement>(':scope > summary')?.focus()
}

// 2. Holdings Composable
const holdingsState = useStrategyHoldings({
  name: () => props.name,
  detail: dataState.detail,
  holdings: dataState.holdings,
  holdingsSummaryPayload: dataState.holdingsSummaryPayload,
  trades: dataState.trades,
  cacheActualEndDate: dataState.cacheActualEndDate,
  fullHoldingsLoaded: dataState.fullHoldingsLoaded,
  fullHoldingsLoading: dataState.fullHoldingsLoading,
  loading: dataState.loading,
  supportingDataLoading: dataState.supportingDataLoading,
  ensureFullDataForSection: dataState.ensureFullDataForSection,
  getLoadToken: dataState.getLoadToken,
  setDetailViewMode,
  setPanelExpanded,
})

// 3. Ledger Composable
const ledgerState = useStrategyLedger({
  name: () => props.name,
  trades: dataState.trades,
  tradeSummary: dataState.tradeSummary,
  fullTradesLoaded: dataState.fullTradesLoaded,
  getLoadToken: dataState.getLoadToken,
  ensureFullDataForSection: dataState.ensureFullDataForSection,
  setDetailViewMode,
  scrollToSubsection,
})

// 4. Performance Composable
const performanceState = useStrategyPerformance({
  entry: dataState.entry,
  detail: dataState.detail,
  metrics: dataState.metrics,
  analysis: dataState.analysis,
  review: dataState.review,
  netValue: dataState.netValue,
  benchmarkLabel: dataState.benchmarkLabel,
  cacheActualEndDate: dataState.cacheActualEndDate,
  trades: dataState.trades,
})

// 5. Rules and Signals Composable
const rulesState = useStrategyRulesAndSignals({
  name: () => props.name,
  strategyDescriptionManifest: dataState.strategyDescriptionManifest,
  analysis: dataState.analysis,
  tradeSummary: dataState.tradeSummary,
  trades: dataState.trades,
  fullCurveMetrics: performanceState.fullCurveMetrics,
  totalTrades: computed(() => performanceState.fullMetricSnapshot.value.total_trades),
  avgHoldingDays: computed(() => performanceState.fullMetricSnapshot.value.avg_holding_days),
})

// Backtest Polling
const {
  backtestActionPending,
  backtestActionMessage,
  rerunCurrentStrategy,
  reset: resetBacktestTracking,
} = useDetailBacktest(() => props.name)

watchEffect(() => {
  document.title = `${dataState.pageTitle.value} - 策略详情`
})

const rerunButtonText = computed(() => (backtestActionPending.value ? '提交中...' : '重新回测'))
const runDialogOpen = ref(false)
const runDialogError = ref('')
const configuredStart = computed(() => String(dataState.detail.value?.catalog_entry?.start_time || ''))
const dossierFacts = computed(() => {
  const dates = performanceState.netValueDates.value
  const facts = []
  if (definitionOnly.value) {
    if (configuredStart.value && configuredEnd.value)
      facts.push({
        label: '配置区间',
        value: formatDateText(configuredStart.value) + ' — ' + formatDateText(configuredEnd.value),
      })
  } else {
    if (dates.length && dataState.detailStatusClass.value !== 'status-failed') {
      facts.push({ label: '净值区间', value: formatDateText(dates[0]) + ' — ' + formatDateText(dates.at(-1)) })
      facts.push({ label: '净值样本', value: dates.length.toLocaleString('zh-CN') + ' 个' })
    }
    if (dataState.entry.value.timestamp)
      facts.push({ label: '最近回测', value: formatDateText(dataState.entry.value.timestamp) })
  }
  return facts
})
const configuredEnd = computed(() => String(dataState.detail.value?.catalog_entry?.end_time || ''))
function openRunDialog() {
  runDialogError.value = ''
  runDialogOpen.value = true
}
async function submitDetailRun(dates: { start_time?: string; end_time?: string }) {
  const accepted = await rerunCurrentStrategy(dates)
  if (accepted) runDialogOpen.value = false
  else runDialogError.value = backtestActionMessage.value
}
const backtestActionTone = computed(() => {
  const message = backtestActionMessage.value
  if (/失败|错误|未返回|不包含/.test(message)) return 'is-error'
  if (/取消|重试|运行/.test(message)) return 'is-warning'
  if (/完成|已加载/.test(message)) return 'is-success'
  return 'is-info'
})

const showcaseHoldingTargetDate = computed(() => {
  const target = normalizeDateKey(holdingsState.showcaseFocusDate.value)
  if (!target || !holdingsState.holdingsDates.value.length) return ''
  const datedHoldings = holdingsState.holdingsDates.value
    .map((date) => ({ date, normalized: normalizeDateKey(date) }))
    .filter((item) => item.normalized)
  return [...datedHoldings].reverse().find((item) => item.normalized <= target)?.date || datedHoldings[0]?.date || ''
})
const canOpenShowcaseHolding = computed(() => Boolean(showcaseHoldingTargetDate.value))
const chartDailyReturns = computed(() => buildDailyReturns(dataState.netValue.value, 1))
function loadChartHoldings(retry = false) {
  if (dataState.fullHoldingsLoaded.value || dataState.fullHoldingsLoading.value) return
  if (dataState.fullHoldingsError.value && !retry) return
  void dataState.ensureFullDataForSection('chart')
}

async function openShowcaseHolding() {
  if (!showcaseHoldingTargetDate.value) return
  holdingsState.focusDate.value = showcaseHoldingTargetDate.value
  await scrollToSection('holdings')
}

function handleChartFocusDate(date: string) {
  holdingsState.showcaseFocusDate.value = date
  const target = normalizeDateKey(date)
  if (target && holdingsState.holdingsDates.value.length) {
    const datedHoldings = holdingsState.holdingsDates.value
      .map((d) => ({ date: d, normalized: normalizeDateKey(d) }))
      .filter((item) => item.normalized)
    const match = [...datedHoldings].reverse().find((item) => item.normalized <= target)?.date || datedHoldings[0]?.date
    if (match) {
      holdingsState.focusDate.value = match
    }
  }
}

async function openStrategyRules() {
  setPanelExpanded('strategyRules', true)
  await scrollToSection('rules')
}

function detailSubsectionById(subsectionId: string): DetailSubsectionNavItem | undefined {
  return DETAIL_SUBSECTIONS.find((subsection) => subsection.id === subsectionId)
}

async function scrollToSection(sectionId: string) {
  if (!DETAIL_SECTIONS.some((section) => section.id === sectionId)) return
  visitedSections.value.add(sectionId)
  activeSection.value = sectionId
  activeSubsection.value = null
  if (typeof window !== 'undefined') {
    const url = new URL(window.location.href)
    url.searchParams.set('tab', sectionId)
    window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}#${sectionId}`)
  }
  await nextTick()
  const el = document.getElementById('repository-tab-' + sectionId)
  if (el) {
    document.getElementById('archive-reading')?.scrollIntoView({ behavior: 'auto', block: 'start' })
    el.focus({ preventScroll: true })
  }
  if (sectionId === 'review') {
    void dataState.loadReviewData(dataState.getLoadToken())
  }
  void dataState.ensureFullDataForSection(sectionId)
}

async function scrollToSubsection(subsectionId: string) {
  const subsection = detailSubsectionById(subsectionId)
  if (!subsection) return
  if (!isResearchMode.value) setDetailViewMode('advanced')
  if (subsection.expandPanels?.length) {
    for (const panel of subsection.expandPanels) {
      setPanelExpanded(panel, true)
    }
  }
  visitedSections.value.add(subsection.sectionId)
  activeSection.value = subsection.sectionId
  activeSubsection.value = subsectionId
  if (typeof window !== 'undefined') {
    const url = new URL(window.location.href)
    url.searchParams.set('tab', subsection.sectionId)
    window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}#${subsectionId}`)
  }
  await nextTick()
  const target = document.getElementById(subsection.anchorId)
  if (target) {
    target.scrollIntoView({ behavior: 'auto', block: 'start' })
    target.focus({ preventScroll: true })
  }
}

function syncNavigationFromUrl() {
  if (typeof window === 'undefined') return
  const url = new URL(window.location.href)
  const tabParam = url.searchParams.get('tab')
  const rawHash = window.location.hash.replace(/^#/, '')
  if (rawHash) {
    const subsection = detailSubsectionById(rawHash)
    if (subsection) {
      if (activeSubsection.value === subsection.id && activeSection.value === subsection.sectionId) return
      void scrollToSubsection(subsection.id)
      return
    }
    const matchingSection = DETAIL_SECTIONS.find((s) => s.id === rawHash)
    if (matchingSection) {
      if (activeSection.value === matchingSection.id && activeSubsection.value === null) return
      void scrollToSection(matchingSection.id)
      return
    }
  }
  if (tabParam && DETAIL_SECTIONS.some((s) => s.id === tabParam)) {
    if (activeSection.value === tabParam && activeSubsection.value === null) return
    void scrollToSection(tabParam)
  }
}

function retrySupportingData() {
  void dataState.loadSupportingData(dataState.getLoadToken(), activeSection.value)
  if (activeSection.value === 'review') void dataState.loadReviewData(dataState.getLoadToken())
}

async function handlePageLoad() {
  stockSelection.value = null
  assistantInterval.value = null
  assistantTradeContext.value = ''
  holdingsState.focusDate.value = ''
  if (!backtestActionPending.value) backtestActionMessage.value = ''
  await dataState.loadPage((payload) => {
    if (!holdingsState.focusDate.value) {
      holdingsState.focusDate.value = payload?.dates?.[payload.dates.length - 1] || ''
    }
    if (
      !new URLSearchParams(window.location.search).has('tab') &&
      !window.location.hash &&
      !['completed', 'cached', 'no_signal'].includes(dataState.entry.value.status)
    ) {
      activeSection.value = 'rules'
      visitedSections.value.add('rules')
    }
    syncNavigationFromUrl()
    void dataState.ensureFullDataForSection(activeSection.value)
    if (activeSection.value === 'review') void dataState.loadReviewData(dataState.getLoadToken())
  })
}

watch(
  () => props.name,
  () => {
    resetBacktestTracking()
    activeSection.value = 'overview'
    expandedPanels.value = { ...initialExpandedPanels }
    visitedSections.value = new Set(['overview'])
    activeSubsection.value = null
    ledgerState.executionSearch.value = ''
    ledgerState.orderSearch.value = ''
    void handlePageLoad()
  },
  { immediate: true },
)

onMounted(() => {
  indexMedia.addEventListener('change', updateIndexOrientation)
  if (typeof window !== 'undefined') {
    setDetailViewMode('advanced')
    window.addEventListener('popstate', syncNavigationFromUrl)
    window.addEventListener('hashchange', syncNavigationFromUrl)
  }
})

onBeforeUnmount(() => {
  indexMedia.removeEventListener('change', updateIndexOrientation)
  if (typeof window !== 'undefined') {
    window.removeEventListener('popstate', syncNavigationFromUrl)
    window.removeEventListener('hashchange', syncNavigationFromUrl)
  }
})

// Assemble and provide DetailPageContext
const detailPageContext = reactive({
  analysis: dataState.analysis,
  review: dataState.review,
  reviewDataLoading: dataState.reviewDataLoading,
  reviewDataError: dataState.reviewDataError,
  supportingDataLoading: dataState.supportingDataLoading,
  fullTradesLoading: dataState.fullTradesLoading,
  fullHoldingsLoading: dataState.fullHoldingsLoading,
  fullTradesLoaded: dataState.fullTradesLoaded,
  fullHoldingsLoaded: dataState.fullHoldingsLoaded,
  fullDataError: computed(() => dataState.fullTradesError.value || dataState.fullHoldingsError.value),

  investorConditionSections: rulesState.investorConditionSections,
  investorIndicators: rulesState.investorIndicators,
  researchScore: rulesState.researchScore,
  researchScoreClass: rulesState.researchScoreClass,
  researchFactCards: rulesState.researchFactCards,
  displayResearchDiagnostics: rulesState.displayResearchDiagnostics,
  researchWarnings: rulesState.researchWarnings,
  marketStateBars: performanceState.marketStateBars,
  overviewExecutionState: holdingsState.overviewExecutionState,
  overviewExecutionFacts: holdingsState.overviewExecutionFacts,
  latestSignalData: rulesState.latestSignalData,
  latestSignalCards: rulesState.latestSignalCards,
  overviewExposureRows: holdingsState.overviewExposureRows,
  latestHoldingDate: holdingsState.latestHoldingDate,

  activeRange: performanceState.activeRange,
  activeRangeOption: performanceState.activeRangeOption,
  visibleDateRangeText: performanceState.visibleDateRangeText,
  visibleNetValue: performanceState.visibleNetValue,
  performanceIntervalMetrics: performanceState.performanceIntervalMetrics,
  performanceMetricCells: performanceState.performanceMetricCells,
  isResearchMode,
  expandedPanels,
  scoreDetailsSummary: performanceState.scoreDetailsSummary,
  scoreComponentRows: performanceState.scoreComponentRows,
  scoreComponentColumns: SCORE_COMPONENT_COLUMNS,
  returnHeatmapSummary: performanceState.returnHeatmapSummary,
  marketStateSummary: performanceState.marketStateSummary,
  marketStateRows: performanceState.marketStateRows,
  marketStateColumns: MARKET_STATE_COLUMNS,
  yearlyPerformanceSummary: performanceState.yearlyPerformanceSummary,
  researchYearlyRows: performanceState.researchYearlyRows,
  researchYearlyColumns: RESEARCH_YEARLY_COLUMNS,
  visibleTradeRecordsForDistribution: performanceState.visibleTradeRecordsForDistribution,
  performanceChartsActivated: ref(true),

  holdingsStatusText: holdingsState.holdingsStatusText,
  holdingsDisplayMode: holdingsState.holdingsDisplayMode,
  holdingsCurrentView: holdingsState.holdingsCurrentView,
  effectiveHoldingsView: holdingsState.effectiveHoldingsView,
  holdingsViewOptions: holdingsState.holdingsViewOptions,
  showHoldingsViewToggle: holdingsState.showHoldingsViewToggle,
  showHoldingsSlotFilter: holdingsState.showHoldingsSlotFilter,
  showHoldingsHistory: holdingsState.showHoldingsHistory,
  showHoldingsExport: holdingsState.showHoldingsExport,
  focusDate: holdingsState.focusDate,
  holdingsDates: holdingsState.holdingsDates,
  canShiftBackward: holdingsState.canShiftBackward,
  canShiftForward: holdingsState.canShiftForward,
  holdingsSummaryCards: holdingsState.holdingsSummaryCards,
  holdingsCurrentNote: holdingsState.holdingsCurrentNote,
  canExportFocusedHoldings: holdingsState.canExportFocusedHoldings,
  currentHoldingColumns: holdingsState.currentHoldingColumns,
  currentHoldingDisplayRows: holdingsState.currentHoldingDisplayRows,
  dailyTradeCards: holdingsState.dailyTradeCards,
  dailyTradeColumns: holdingsState.dailyTradeColumns,
  dailyTradeRows: holdingsState.dailyTradeRows,
  holdingsHistoryNote: holdingsState.holdingHistoryNote,
  holdingsHistorySearchInput: holdingsState.holdingsHistorySearchInput,
  holdingsSlotFilter: holdingsState.holdingsSlotFilter,
  holdingsSlotOptions: holdingsState.holdingsSlotOptions,
  holdingsDirectionFilter: holdingsState.holdingsDirectionFilter,
  holdingHistoryDisplayRows: holdingsState.holdingHistoryDisplayRows,
  holdingHistoryEmptyText: holdingsState.holdingHistoryEmptyText,
  holdingHistoryPanelSummary: holdingsState.holdingHistoryPanelSummary,
  holdingsHeatmapSummary: holdingsState.holdingsHeatmapSummary,
  flattenedHoldings: holdingsState.flattenedHoldings,
  holdingHistoryColumns: holdingsState.holdingHistoryColumns,
  isDynamicTargetWeight: holdingsState.isDynamicTargetWeight,
  dynamicPortfolioNote: holdingsState.dynamicPortfolioNote,
  dynamicPortfolioCashCards: holdingsState.dynamicPortfolioCashCards,
  dynamicPortfolioRows: holdingsState.dynamicPortfolioRows,
  dynamicPortfolioColumns: holdingsState.dynamicPortfolioColumns,
  dynamicPortfolioReasons: holdingsState.dynamicPortfolioReasons,

  reviewMetricCards: performanceState.reviewMetricCards,
  reviewStockRows: performanceState.reviewStockRows,
  reviewStocksSummary: performanceState.reviewStocksSummary,
  reviewStockColumns: REVIEW_STOCK_COLUMNS,

  ledgerDateRangeText: ledgerState.ledgerDateRangeText,
  ledgerSummaryCards: ledgerState.ledgerSummaryCards,
  executionPreviewSummary: ledgerState.executionPreviewSummary,
  executionPanelSummary: ledgerState.executionPanelSummary,
  executionColumns: ledgerState.executionColumns,
  latestExecutionRows: ledgerState.latestExecutionRows,
  executionRows: ledgerState.executionRows,
  filteredExecutionRows: ledgerState.filteredExecutionRows,
  executionSearch: ledgerState.executionSearch,
  canExportExecutionCsv: ledgerState.canExportExecutionCsv,
  orderPanelSummary: ledgerState.orderPanelSummary,
  orderColumns: ledgerState.orderColumns,
  orderRows: ledgerState.orderRows,
  filteredOrderRows: ledgerState.filteredOrderRows,
  orderSearch: ledgerState.orderSearch,
  canExportOrderCsv: ledgerState.canExportOrderCsv,
  ledgerPageSize: ledgerState.ledgerPageSize,
  getLoadToken: dataState.getLoadToken,

  setPanelExpanded: (panelId: string, expanded: boolean) => setPanelExpanded(panelId, expanded),
  handleHoldingHistoryPanelToggle: holdingsState.handleHoldingHistoryPanelToggle,
  shiftFocus: holdingsState.shiftFocus,
  normalizeHoldingsCurrentView: holdingsState.normalizeHoldingsCurrentView,
  scrollToSection,
  openAllExecutionRecords: ledgerState.openAllExecutionRecords,
  setDetailViewMode,
  loadReviewData: dataState.loadReviewData,
  ensureFullDataForSection: dataState.ensureFullDataForSection,
  exportFocusedHoldings: holdingsState.exportFocusedHoldings,
  exportExecutionRecordsCsv: ledgerState.exportExecutionRecordsCsv,
  exportOrderRecordsCsv: ledgerState.exportOrderRecordsCsv,
  exportConditionCsv: rulesState.exportConditionCsv,
  resetHoldingsHistoryFilters: holdingsState.resetHoldingsHistoryFilters,
  holdingHistoryRowKey: holdingsState.holdingHistoryRowKey,
  formatSignalItem: rulesState.formatSignalItem,
  formatPlainNumber,
  formatPercent,
  metricTrendClass,
})

provide(DETAIL_PAGE_CONTEXT_KEY, detailPageContext as unknown as DetailPageContext)
provide(STOCK_DRILLDOWN, (symbol, row, source) => {
  const rawDate = String(
    row['日期'] ||
      row.date ||
      row.trade_date ||
      (source === 'holdings' ? holdingsState.focusDate.value : dataState.cacheActualEndDate.value) ||
      '',
  )
  const key = rawDate.replaceAll('-', '').slice(0, 8)
  assistantTradeContext.value = `${symbol} · ${rawDate} · ${source === 'holdings' ? '持仓' : '成交记录'}：${Object.entries(
    row,
  )
    .slice(0, 16)
    .map(([key, value]) => `${key}=${String(value)}`)
    .join('，')}`
  stockSelection.value = {
    symbol,
    generation: dataState.pageGeneration.value,
    date: /^\d{8}$/.test(key) ? `${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6)}` : '',
  }
})
watch(
  () => props.name,
  () => {
    stockSelection.value = null
  },
)
</script>

<template>
  <section
    class="research-detail-page repository-detail"
    :class="{ 'has-backtest-note': Boolean(backtestActionMessage), 'is-research-mode': isResearchMode }"
  >
    <section v-if="dataState.loading.value" class="strategy-detail-state" aria-live="polite" aria-busy="true">
      <div class="strategy-loading-mark" aria-hidden="true"></div>
      <div>
        <strong>正在载入回测结果</strong>
        <span>正在汇总净值、指标与研究数据...</span>
      </div>
      <div class="strategy-loading-grid" aria-hidden="true">
        <i v-for="index in 6" :key="index"></i>
      </div>
    </section>

    <section v-else-if="dataState.error.value" class="strategy-detail-state strategy-detail-error" role="alert">
      <strong>策略详情加载失败</strong>
      <span>{{ dataState.error.value }}</span>
      <div class="strategy-state-actions">
        <a class="secondary-btn" :href="returnHref"><ArrowLeft :size="16" aria-hidden="true" />{{ returnLabel }}</a>
        <button class="primary-btn" type="button" @click="handlePageLoad">
          <RefreshCw :size="16" aria-hidden="true" />重新加载
        </button>
      </div>
    </section>

    <template v-else>
      <ResearchDossierHeader
        id="strategy-summary"
        class="strategy-identity-band"
        kind="策略档案"
        title-id="strategy-detail-title"
        :icon="FolderOpen"
        :title="dataState.pageTitle.value"
        :facts="dossierFacts"
      >
        <template #meta>
          <span class="dossier-status status-pill" :class="dataState.detailStatusClass.value">
            <TriangleAlert v-if="dataState.detailStatusClass.value === 'status-failed'" :size="12" aria-hidden="true" />
            <Info v-else-if="definitionOnly" :size="12" aria-hidden="true" />
            <CircleCheck v-else :size="12" aria-hidden="true" />{{ dataState.entry.value.status_label }}
          </span>
          <span v-if="dataState.detail.value?.catalog_entry?.style_label" class="dossier-tag">{{
            dataState.detail.value.catalog_entry.style_label
          }}</span>
          <span v-if="dataState.detail.value?.catalog_entry?.portfolio_label" class="dossier-tag">{{
            dataState.detail.value.catalog_entry.portfolio_label
          }}</span>
        </template>
        <template #back>
          <a class="workbench-library-link repository-back-link" :href="returnHref" :aria-label="returnLabel"
            ><ArrowLeft :size="15" aria-hidden="true" /><span>{{ returnLabel }}</span></a
          >
        </template>
        <template #actions>
          <button
            class="primary-btn rerun-command"
            type="button"
            aria-label="设置回测区间"
            :disabled="backtestActionPending"
            @click="openRunDialog"
          >
            <RefreshCw v-if="backtestActionPending" :size="14" class="is-spinning" /><Play v-else :size="13" />{{
              rerunButtonText
            }}
          </button>
          <a
            v-if="!definitionOnly && dataState.strategyReportUrl.value"
            class="secondary-btn command-download"
            :href="dataState.strategyReportUrl.value"
            target="_blank"
            rel="noreferrer"
            aria-label="查看报告（新窗口）"
            ><ReceiptText :size="14" /><span class="archive-command-label">策略报告</span></a
          >
          <button
            class="secondary-btn detail-compare-button"
            :aria-label="inComparison ? '移出对比' : '加入对比'"
            :aria-pressed="inComparison"
            :disabled="!inComparison && comparisonNames.length >= 4"
            @click="toggleComparison(props.name)"
          >
            <GitCompareArrows :size="14" /><span class="archive-command-label">{{
              inComparison ? '移出对比' : '加入对比'
            }}</span>
          </button>
          <details class="repository-more-actions" @keydown.esc.prevent.stop="closeMoreActions">
            <summary><MoreHorizontal :size="16" />更多</summary>
            <div class="repository-more-content">
              <details class="repository-result-information">
                <summary><Fingerprint :size="14" />结果信息</summary>
                <dl>
                  <div v-for="item in resultInformation" :key="item.label">
                    <dt>{{ item.label }}</dt>
                    <dd>{{ item.value }}</dd>
                  </div>
                </dl>
              </details>
              <button class="secondary-btn command-refresh" type="button" @click="handlePageLoad">
                <RefreshCw :size="14" />刷新数据
              </button>
            </div>
          </details>
        </template>
      </ResearchDossierHeader>
      <div
        v-if="dataState.entry.value.error && dataState.detailStatusClass.value === 'status-failed'"
        class="strategy-failure-alert"
        role="alert"
      >
        <strong>回测失败</strong
        ><UserFacingMessage
          :message="dataState.entry.value.error"
          fallback="这次回测未生成可用结果，请重新回测；若仍失败，请联系维护人员。"
        />
      </div>
      <p v-if="backtestActionMessage" class="backtest-action-note" :class="backtestActionTone" aria-live="polite">
        <UserFacingMessage
          :message="backtestActionMessage"
          fallback="回测未能完成，请重试；若仍失败，请联系维护人员。"
        />
      </p>
      <div id="archive-reading" class="dossier-reading-layout">
        <aside id="detail-navigation" class="repository-detail-navigation">
          <span class="dossier-index-label">档案目录</span>
          <label class="archive-mobile-picker"
            >档案目录<select
              aria-label="档案目录"
              :value="activeSection"
              @change="scrollToSection(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="part in DETAIL_SECTIONS" :key="part.id" :value="part.id">{{ part.label }}</option>
            </select></label
          >
          <nav
            class="repository-detail-tabs"
            aria-label="详情分区"
            role="tablist"
            :aria-orientation="verticalIndex ? 'vertical' : 'horizontal'"
          >
            <a
              v-for="section in DETAIL_SECTIONS"
              :key="section.id"
              :id="'repository-tab-control-' + section.id"
              class="research-main-tab"
              :class="{ active: activeSection === section.id }"
              :href="'#' + section.id"
              role="tab"
              :tabindex="activeSection === section.id ? 0 : -1"
              @keydown="handleTabKeydown($event, section.id)"
              :aria-selected="activeSection === section.id"
              :aria-current="activeSection === section.id ? 'location' : undefined"
              :aria-controls="'repository-tab-' + section.id"
              :title="section.note"
              @click.prevent="scrollToSection(section.id)"
              ><component :is="section.icon" :size="16" aria-hidden="true" />{{ section.label }}</a
            >
          </nav>
          <button class="detail-return-top" type="button" aria-label="回到本页顶部" @click="returnToSectionTop">
            <ArrowUp :size="14" aria-hidden="true" /><span>页首</span>
          </button>
        </aside>
        <div class="dossier-reading-pane">
          <div v-if="dataState.coreDataWarning.value" class="strategy-data-notice warning" role="alert">
            <span>{{ dataState.coreDataWarning.value }}</span>
            <button class="secondary-btn" type="button" @click="handlePageLoad">
              <RefreshCw :size="14" aria-hidden="true" />刷新详情
            </button>
          </div>
          <div v-if="dataState.supportingDataLoading.value" class="strategy-data-notice" aria-live="polite">
            <span class="strategy-data-spinner" aria-hidden="true"></span>
            正在载入持仓与交易摘要...
          </div>
          <div v-else-if="dataState.supportingDataError.value" class="strategy-data-notice danger" role="alert">
            <span>{{ dataState.supportingDataError.value }}</span>
            <button class="secondary-btn" type="button" @click="retrySupportingData">
              <RefreshCw :size="14" aria-hidden="true" />重试明细
            </button>
          </div>
          <div
            v-else-if="dataState.fullTradesError.value || dataState.fullHoldingsError.value"
            class="strategy-data-notice danger"
            role="alert"
          >
            <span>{{ dataState.fullTradesError.value || dataState.fullHoldingsError.value }}</span>
            <button class="secondary-btn" type="button" @click="dataState.ensureFullDataForSection(activeSection)">
              <RefreshCw :size="14" aria-hidden="true" />重试完整数据
            </button>
          </div>

          <div id="detail-workspace" class="repository-detail-content">
            <div v-if="definitionOnly && activeSection !== 'rules'" class="repository-definition-empty">
              <strong>暂无可用回测结果</strong>
              <p>这份策略已收录研究规则，完成回测后可查看绩效、持仓和交易记录。</p>
              <button class="secondary-btn" @click="openStrategyRules">阅读策略规则</button>
            </div>
            <section
              v-if="visitedSections.has('overview')"
              v-show="activeSection === 'overview'"
              id="repository-tab-overview"
              class="repository-tab-panel"
              role="tabpanel"
              aria-labelledby="repository-tab-control-overview"
              tabindex="-1"
            >
              <div v-if="!definitionOnly" class="archive-overview-layout">
                <div class="archive-chart-card">
                  <NetValueChartPanel
                    v-if="dataState.netValue.value?.dates?.length"
                    class="showcase-chart-panel"
                    :data="performanceState.visibleNetValue.value"
                    :daily-returns="chartDailyReturns"
                    show-holdings
                    :holdings="dataState.holdings.value"
                    :holdings-loaded="dataState.fullHoldingsLoaded.value"
                    :holdings-loading="dataState.fullHoldingsLoading.value"
                    :holdings-error="dataState.fullHoldingsError.value"
                    :holdings-generation="dataState.pageGeneration.value"
                    :baseline-value="performanceState.activeRange.value === 'all' ? 1 : null"
                    :focus-date="holdingsState.showcaseFocusDate.value"
                    title="策略净值走势"
                    :note="`${performanceState.activeRangeOption.value.label} · ${performanceState.visibleDateRangeText.value}`"
                    :show-controls="true"
                    :show-data-zoom="true"
                    variant="workbench"
                    :show-summary="false"
                    presentation="editorial"
                    @focus-date="focusAssistantDate"
                    @analysis-range="selectAssistantInterval"
                    @full-range="performanceState.setActiveRange('all')"
                    @request-holdings="loadChartHoldings"
                  >
                    <template #range-controls
                      ><button
                        v-for="option in DETAIL_RANGE_OPTIONS"
                        :key="option.value"
                        class="toolbar-btn"
                        :class="{ active: performanceState.activeRange.value === option.value }"
                        :aria-pressed="performanceState.activeRange.value === option.value"
                        @click="performanceState.setActiveRange(option.value)"
                      >
                        {{ option.label }}
                      </button></template
                    >
                  </NetValueChartPanel>
                  <section v-else class="panel showcase-chart-panel repository-no-curve" aria-live="polite">
                    <strong>{{
                      dataState.coreDataWarning.value
                        ? '净值加载失败'
                        : dataState.netValue.value
                          ? '暂无可用回测结果'
                          : '正在载入净值曲线…'
                    }}</strong>
                    <p>
                      {{ dataState.coreDataWarning.value || '可先阅读策略规则，回测生成结果后这里会展示实际净值。' }}
                    </p>
                  </section>
                  <div class="repository-curve-actions">
                    <span
                      >{{ dataState.strategyCacheLabel.value }} · 更新于
                      {{ dataState.detailCreatedDate.value || '—' }}</span
                    ><button class="secondary-btn" :disabled="!canOpenShowcaseHolding" @click="openShowcaseHolding">
                      <WalletCards :size="14" />查看 {{ showcaseHoldingTargetDate || '该日' }} 持仓</button
                    ><button class="secondary-btn" @click="scrollToSection('performance')">
                      <ChartNoAxesCombined :size="14" />研究诊断
                    </button>
                  </div>
                </div>
                <DetailMetricsDashboard
                  :cumulative-return="performanceState.fullMetricSnapshot.value.cum_return"
                  :annual-return="performanceState.fullMetricSnapshot.value.ann_return"
                  :max-drawdown="performanceState.fullMetricSnapshot.value.max_drawdown"
                  :sharpe="performanceState.fullMetricSnapshot.value.sharpe"
                  :calmar="readNumber(dataState.metrics.value?.calmar)"
                  :win-rate="performanceState.fullMetricSnapshot.value.win_rate"
                  :trade-count="performanceState.fullMetricSnapshot.value.total_trades"
                  :volatility="performanceState.fullCurveMetrics.value.ann_volatility"
                  :loading="dataState.loading.value"
                />
              </div>
              <div class="archive-records">
                <BacktestHistoryPanel :name="props.name" :revision="dataState.pageGeneration.value" />
                <CollapsiblePanel
                  v-if="!definitionOnly"
                  title="最新账户与仓位"
                  :summary="dataState.detailCreatedDate.value || ''"
                  :model-value="expandedPanels.accountOverview"
                  @update:model-value="setPanelExpanded('accountOverview', $event)"
                  ><DetailOverviewSection
                /></CollapsiblePanel>
              </div>
            </section>
            <section
              v-if="visitedSections.has('review')"
              v-show="activeSection === 'review'"
              id="repository-tab-review"
              class="repository-tab-panel"
              role="tabpanel"
              aria-labelledby="repository-tab-control-review"
              tabindex="-1"
            >
              <DetailReviewSection v-if="!definitionOnly" />
            </section>
            <section
              v-if="visitedSections.has('holdings')"
              v-show="activeSection === 'holdings'"
              id="repository-tab-holdings"
              class="repository-tab-panel"
              role="tabpanel"
              aria-labelledby="repository-tab-control-holdings"
              tabindex="-1"
            >
              <DetailHoldingsSection v-if="!definitionOnly" />
            </section>
            <section
              v-if="visitedSections.has('details')"
              v-show="activeSection === 'details'"
              id="repository-tab-details"
              class="repository-tab-panel"
              role="tabpanel"
              aria-labelledby="repository-tab-control-details"
              tabindex="-1"
            >
              <DetailLedgerSection v-if="!definitionOnly" />
            </section>
            <section
              v-if="visitedSections.has('rules')"
              v-show="activeSection === 'rules'"
              id="repository-tab-rules"
              class="repository-tab-panel"
              role="tabpanel"
              aria-labelledby="repository-tab-control-rules"
              tabindex="-1"
            >
              <DetailRulesSection />
            </section>
            <section
              v-if="visitedSections.has('performance')"
              v-show="activeSection === 'performance'"
              id="repository-tab-performance"
              class="repository-tab-panel"
              role="tabpanel"
              aria-labelledby="repository-tab-control-performance"
              tabindex="-1"
            >
              <DetailPerformanceSection v-if="!definitionOnly">
                <template #range>
                  <label class="repository-observation-range"
                    >观察区间
                    <select
                      :value="performanceState.activeRange.value"
                      aria-label="收益观察区间"
                      @change="
                        performanceState.setActiveRange(($event.target as HTMLSelectElement).value as DetailRangeId)
                      "
                    >
                      <option v-for="option in DETAIL_RANGE_OPTIONS" :key="option.value" :value="option.value">
                        {{ option.label }}
                      </option>
                    </select>
                  </label>
                </template>
                <template #navigation>
                  <nav v-if="isResearchMode" class="archive-diagnostic-jumps" aria-label="诊断分区">
                    <a
                      v-for="part in DETAIL_SUBSECTIONS.filter((entry) => entry.sectionId === 'performance')"
                      :key="part.id"
                      :href="'#' + part.id"
                      @click.prevent="scrollToSubsection(part.id)"
                      >{{ part.label }}</a
                    >
                  </nav>
                </template>
              </DetailPerformanceSection>
            </section>
          </div>
        </div>
      </div>
      <Teleport to="body">
        <button
          class="strategy-ai-launcher"
          type="button"
          aria-label="打开 AI 助手"
          aria-haspopup="dialog"
          :aria-expanded="assistantOpen"
          :tabindex="assistantOpen ? -1 : 0"
          @click="assistantOpen = true"
        >
          <MessageCircle :size="20" aria-hidden="true" />
          <span>AI 助手</span>
        </button>
      </Teleport>
    </template>
    <BacktestPeriodDialog
      :open="runDialogOpen"
      :title="dataState.pageTitle.value"
      :start="configuredStart"
      :end="configuredEnd"
      :pending="backtestActionPending"
      :error="runDialogError"
      @close="runDialogOpen = false"
      @submit="submitDetailRun"
    />
    <StockDrilldownDrawer
      :name="props.name"
      :selection="stockSelection"
      @close="stockSelection = null"
      @ask="askAboutTrade"
    />
    <StrategyAssistantPanel
      v-if="assistantOpen && dataState.detail.value"
      :key="props.name"
      :name="props.name"
      :title="dataState.pageTitle.value"
      :generation="dataState.pageGeneration.value"
      :conversation-id="assistantConversationId"
      :context="assistantContext"
      @locate="locateAssistantEvidence"
      @close="assistantOpen = false"
    />
  </section>
</template>

<style src="./strategy-repository-detail.css"></style>
<style src="./strategy-dossier.css"></style>
<style src="./components/strategy-assistant-launcher.css"></style>
