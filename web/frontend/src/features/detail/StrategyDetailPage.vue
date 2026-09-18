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

import DetailHoldingsSection from './components/DetailHoldingsSection.vue'
import DetailLedgerSection from './components/DetailLedgerSection.vue'
import DetailMetricsDashboard from './components/DetailMetricsDashboard.vue'
import DetailOverviewSection from './components/DetailOverviewSection.vue'
import DetailPerformanceSection from './components/DetailPerformanceSection.vue'
import DetailReviewSection from './components/DetailReviewSection.vue'
import DetailRulesSection from './components/DetailRulesSection.vue'

import {
  formatPercent,
  formatPlainNumber,
  metricTrendClass,
  normalizeDateKey,
  readNumber,
} from './detailFormatters'
import { useDetailBacktestPolling } from './useDetailBacktestPolling'
import { safeWorkspaceReturnTarget } from '../../app/researchRoutes'
import {
  DETAIL_PAGE_CONTEXT_KEY,
  type DetailPageContext,
} from './detailPageContext'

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

const NetValueChartPanel = defineAsyncComponent(() => import('../../components/NetValueChartPanel.vue'))

const props = defineProps<{
  name: string
  returnTo?: string | null
}>()

const returnHref = computed(() => safeWorkspaceReturnTarget(props.returnTo ?? null, 'strategies') || '/strategies')
const returnLabel = computed(() => returnHref.value.startsWith('/strategies/compare') ? '返回策略对比' : '返回策略库')

interface DetailSectionNavItem {
  id: string
  label: string
  note: string
  groupLabel?: string
}

interface DetailSubsectionNavItem {
  id: string
  sectionId: string
  label: string
  anchorId: string
  expandPanels?: readonly string[]
}

const DETAIL_SECTIONS: ReadonlyArray<DetailSectionNavItem> = [
  { id: 'overview', label: '执行概览', note: '最新账户与动作', groupLabel: '核心判断' },
  { id: 'rules', label: '策略规则', note: '买入与卖出条件' },
  { id: 'holdings', label: '历史持仓', note: '账户与仓位快照', groupLabel: '执行核对' },
  { id: 'details', label: '成交账单', note: '逐笔成交与订单' },
  { id: 'review', label: '交易复盘', note: '信号与个股贡献' },
  { id: 'performance', label: '研究分析', note: '风险、分布与归因', groupLabel: '研究验证' },
]

const DETAIL_SUBSECTIONS: ReadonlyArray<DetailSubsectionNavItem> = [
  { id: 'rules/conditions', sectionId: 'rules', label: '买卖条件', anchorId: 'rules-conditions', expandPanels: ['strategyRules'] },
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

const activeSection = ref('overview')
const activeSubsection = ref<string | null>(null)
const compactNavigation = ref(false)
const detailViewMode = ref<'simple' | 'advanced'>('simple')
const isResearchMode = computed(() => detailViewMode.value === 'advanced')

const detailViewModeOptions: Array<{ value: 'simple' | 'advanced'; label: string }> = [
  { value: 'simple', label: '展示' },
  { value: 'advanced', label: '研究' },
]

const expandedPanels = ref<Record<string, boolean>>({
  strategyRules: false,
  advancedMetrics: false,
  metricsDetails: false,
  scoreDetails: false,
  marketState: false,
  yearlyPerformance: false,
  returnHeatmap: false,
  holdingsHeatmap: false,
  tradeDistribution: false,
  holdingHistory: false,
  executionRecords: false,
  orderRecords: false,
  reviewStocks: false,
})

function setPanelExpanded(panelId: string, expanded: boolean) {
  expandedPanels.value = {
    ...expandedPanels.value,
    [panelId]: expanded,
  }
  if (expanded) {
    if (panelId === 'holdingHistory' || panelId === 'holdingsHeatmap') {
      void dataState.ensureFullDataForSection('holdings')
    } else if (panelId === 'executionRecords' || panelId === 'orderRecords') {
      void dataState.ensureFullDataForSection('details')
    }
  }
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
} = useDetailBacktestPolling({
  name: () => props.name,
  loadPage: handlePageLoad,
  hasError: () => Boolean(dataState.error.value),
})

watchEffect(() => {
  document.title = `${dataState.pageTitle.value} - 策略详情`
})

const rerunButtonText = computed(() => backtestActionPending.value ? '提交中...' : '重新回测')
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
    .map(date => ({ date, normalized: normalizeDateKey(date) }))
    .filter(item => item.normalized)
  return [...datedHoldings].reverse().find(item => item.normalized <= target)?.date
    || datedHoldings[0]?.date
    || ''
})
const canOpenShowcaseHolding = computed(() => Boolean(showcaseHoldingTargetDate.value))

async function openShowcaseHolding() {
  if (!showcaseHoldingTargetDate.value) return
  holdingsState.focusDate.value = showcaseHoldingTargetDate.value
  await scrollToSection('holdings')
}

async function openStrategyRules() {
  setPanelExpanded('strategyRules', true)
  await scrollToSection('rules')
}

function detailSubsectionsForSection(sectionId: string): ReadonlyArray<DetailSubsectionNavItem> {
  return DETAIL_SUBSECTIONS.filter(subsection => subsection.sectionId === sectionId)
}

function detailSubsectionById(subsectionId: string): DetailSubsectionNavItem | undefined {
  return DETAIL_SUBSECTIONS.find(subsection => subsection.id === subsectionId)
}

async function scrollToSection(sectionId: string) {
  activeSection.value = sectionId
  activeSubsection.value = null
  if (typeof window !== 'undefined') {
    const url = new URL(window.location.href)
    url.searchParams.set('tab', sectionId)
    window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}#${sectionId}`)
  }
  await nextTick()
  const el = document.getElementById(sectionId)
  if (el) {
    el.scrollIntoView({ behavior: 'auto', block: 'start' })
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
      void scrollToSubsection(subsection.id)
      return
    }
    const matchingSection = DETAIL_SECTIONS.find(s => s.id === rawHash)
    if (matchingSection) {
      void scrollToSection(matchingSection.id)
      return
    }
  }
  if (tabParam && DETAIL_SECTIONS.some(s => s.id === tabParam)) {
    void scrollToSection(tabParam)
  }
}

function retrySupportingData() {
  void dataState.loadSupportingData(dataState.getLoadToken(), activeSection.value)
  if (activeSection.value === 'review') void dataState.loadReviewData(dataState.getLoadToken())
}

async function handlePageLoad() {
  await dataState.loadPage(payload => {
    if (!holdingsState.focusDate.value) {
      holdingsState.focusDate.value = payload?.dates?.[payload.dates.length - 1] || ''
    }
    syncNavigationFromUrl()
  })
}

watch(
  () => props.name,
  () => {
    resetBacktestTracking()
    ledgerState.executionSearch.value = ''
    ledgerState.orderSearch.value = ''
    void handlePageLoad()
  },
  { immediate: true },
)

onMounted(() => {
  if (typeof window !== 'undefined') {
    const savedMode = window.localStorage.getItem('strategy-detail-view-mode')
    if (savedMode === 'advanced' || savedMode === 'simple') {
      detailViewMode.value = savedMode
      holdingsState.holdingsDisplayMode.value = savedMode === 'advanced' ? 'pro' : 'simple'
    }
    window.addEventListener('popstate', syncNavigationFromUrl)
    window.addEventListener('hashchange', syncNavigationFromUrl)
  }
})

onBeforeUnmount(() => {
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
</script>

<template>
  <section
    class="detail-layout research-detail-page strategy-demo-page result-detail strategy-workbench-v2"
    :class="{
      'has-backtest-note': Boolean(backtestActionMessage),
      'is-research-mode': isResearchMode,
    }"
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
        <button class="primary-btn" type="button" @click="handlePageLoad"><RefreshCw :size="16" aria-hidden="true" />重新加载</button>
      </div>
    </section>

    <template v-else>
      <header class="research-topbar result-detail-header">
        <div class="detail-breadcrumb" aria-label="面包屑">
          <a class="breadcrumb-home" :href="returnHref">
            <Zap class="breadcrumb-brand-icon" :size="16" fill="currentColor" aria-hidden="true" />
            <span class="breadcrumb-label-desktop">策略库</span>
            <span class="breadcrumb-label-mobile">策略研究</span>
          </a>
          <span class="breadcrumb-separator">/</span>
          <strong>{{ dataState.pageTitle.value }}</strong>
        </div>

        <div class="research-topbar-actions">
          <a class="strategy-switcher" :href="returnHref" title="切换策略" aria-label="切换策略">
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
              <strong>收益观察区间 · {{ performanceState.activeRangeOption.value.label }}</strong>
              <small>{{ performanceState.visibleDateRangeText.value }}</small>
            </span>
            <select
              :value="performanceState.activeRange.value"
              aria-label="收益观察区间"
              @change="performanceState.setActiveRange(($event.target as HTMLSelectElement).value as DetailRangeId)"
            >
              <option v-for="option in DETAIL_RANGE_OPTIONS" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
          </label>
          <button class="secondary-btn icon-btn command-icon command-refresh" type="button" title="刷新数据" aria-label="刷新数据" @click="handlePageLoad">
            <RefreshCw :size="18" aria-hidden="true" />
          </button>
          <a class="secondary-btn icon-btn command-icon command-download" :href="dataState.strategyReportUrl.value" target="_blank" rel="noreferrer" title="查看报告（新窗口）" aria-label="查看报告（新窗口）">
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

      <aside class="workbench-sidebar" aria-label="策略详情导航">
        <a class="workbench-library-link" :href="returnHref">
          <ArrowLeft :size="18" aria-hidden="true" />
          <span>{{ returnLabel }}</span>
        </a>

        <div class="workbench-nav-intro">
          <span>页面目录</span>
          <strong :title="dataState.pageTitle.value">{{ dataState.pageTitle.value }}</strong>
        </div>
        <nav class="research-main-tabs" aria-label="详情分区">
          <div
            v-for="section in DETAIL_SECTIONS"
            :key="section.id"
            class="research-nav-group"
          >
            <span v-if="section.groupLabel" class="research-nav-divider">{{ section.groupLabel }}</span>
            <a
              class="research-main-tab"
              :href="`#${section.id}`"
              :class="{ active: activeSection === section.id }"
              :aria-current="activeSection === section.id && (!activeSubsection || compactNavigation) ? 'location' : undefined"
              :aria-expanded="isResearchMode && !compactNavigation && detailSubsectionsForSection(section.id).length ? activeSection === section.id : undefined"
              :aria-controls="isResearchMode && !compactNavigation && detailSubsectionsForSection(section.id).length ? `detail-subnav-${section.id}` : undefined"
              @click.prevent="scrollToSection(section.id)"
            >
              <Activity v-if="section.id === 'overview'" :size="18" aria-hidden="true" />
              <ListChecks v-else-if="section.id === 'rules'" :size="18" aria-hidden="true" />
              <ChartNoAxesCombined v-else-if="section.id === 'performance'" :size="18" aria-hidden="true" />
              <WalletCards v-else-if="section.id === 'holdings'" :size="18" aria-hidden="true" />
              <ListChecks v-else-if="section.id === 'review'" :size="18" aria-hidden="true" />
              <ReceiptText v-else :size="18" aria-hidden="true" />
              <span>
                <strong>{{ section.label }}</strong>
                <small>{{ section.note }}</small>
              </span>
            </a>
            <nav
              v-if="isResearchMode && !compactNavigation && detailSubsectionsForSection(section.id).length"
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
          <span><i></i>{{ dataState.strategyCacheLabel.value }}</span>
          <small>更新于 {{ dataState.detailCreatedDate.value || '-' }}</small>
        </footer>
      </aside>

      <div class="result-report">
        <div class="research-main-column main-content result-report-main">
          <section id="strategy-summary" class="strategy-identity-band" tabindex="-1" aria-labelledby="strategy-detail-title">
            <div class="strategy-identity-summary-row">
              <div class="strategy-identity-copy">
                <div class="strategy-identity-overline">
                  <span>策略详情</span>
                  <code :title="dataState.entry.value.name">{{ dataState.entry.value.name }}</code>
                </div>
                <div class="strategy-identity-title-row">
                  <h1 id="strategy-detail-title">{{ dataState.pageTitle.value }}</h1>
                  <span class="status-pill" :class="dataState.detailStatusClass.value">
                    <TriangleAlert v-if="dataState.detailStatusClass.value === 'status-failed'" :size="14" aria-hidden="true" />
                    <Info v-else-if="dataState.detailStatusClass.value === 'status-no-signal' || dataState.detailStatusClass.value === 'status-idle'" :size="14" aria-hidden="true" />
                    <CircleCheck v-else :size="14" aria-hidden="true" />
                    {{ dataState.entry.value.status_label }}
                  </span>
                </div>
                <p class="strategy-identity-description">{{ dataState.strategyDescription.value }}</p>
                <div v-if="dataState.entry.value.error && dataState.detailStatusClass.value === 'status-failed'" class="strategy-failure-alert" role="alert">
                  <strong>回测失败</strong>
                  <span>{{ dataState.entry.value.error }}</span>
                </div>
              </div>
              <button class="secondary-btn strategy-rule-jump" type="button" @click="openStrategyRules">
                <ListChecks :size="15" aria-hidden="true" />查看完整规则
              </button>
            </div>
            <div class="strategy-identity-meta">
              <span v-for="(item, index) in dataState.strategyMetaItems.value" :key="item.label">
                <CircleDollarSign v-if="index === 0" :size="17" aria-hidden="true" />
                <Bookmark v-else-if="index === 1" :size="17" aria-hidden="true" />
                <Layers v-else-if="index === 2" :size="17" aria-hidden="true" />
                <CalendarDays v-else :size="17" aria-hidden="true" />
                <em>{{ item.label }}</em><strong :title="item.value">{{ item.value }}</strong>
              </span>
            </div>
          </section>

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

          <section class="strategy-showcase-grid" aria-label="全周期净值与核心表现">
            <NetValueChartPanel
              v-if="dataState.netValue.value"
              class="showcase-chart-panel"
              :data="performanceState.visibleNetValue.value"
              :baseline-value="performanceState.activeRange.value === 'all' ? 1 : null"
              :focus-date="holdingsState.showcaseFocusDate.value"
              title="策略净值走势"
              :note="`${performanceState.activeRangeOption.value.label} · ${performanceState.visibleDateRangeText.value}`"
              :show-controls="true"
              :show-data-zoom="true"
              variant="workbench"
              @focus-date="holdingsState.showcaseFocusDate.value = $event"
            />
            <section v-else class="panel showcase-chart-panel overview-holdings-loading" aria-live="polite">
              <span class="strategy-data-spinner" aria-hidden="true"></span>正在载入净值曲线...
            </section>

            <aside class="showcase-summary-panel" :class="performanceState.researchConclusionTone.value">
              <header class="panel-head showcase-summary-head">
                <div>
                  <span class="showcase-eyebrow">全周期表现</span>
                  <h2>{{ performanceState.researchConclusion.value }}</h2>
                  <p class="panel-note">{{ performanceState.researchConclusionNote.value }}</p>
                </div>
                <BadgeCheck v-if="performanceState.researchConclusionTone.value === 'is-positive'" :size="20" aria-hidden="true" />
                <TriangleAlert v-else-if="performanceState.researchConclusionTone.value === 'is-caution' || performanceState.researchConclusionTone.value === 'is-negative'" :size="20" aria-hidden="true" />
                <Info v-else :size="20" aria-hidden="true" />
              </header>
              <div class="showcase-metric-grid">
                <article v-for="card in performanceState.decisionMetricCards.value" :key="card.key">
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
            </aside>
          </section>

          <div id="detail-workspace" class="detail-content-shell research-content-shell">
            <div v-if="dataState.coreDataWarning.value" class="strategy-data-notice warning" role="alert">
              <span>{{ dataState.coreDataWarning.value }}</span>
              <button class="secondary-btn" type="button" @click="handlePageLoad">
                <RefreshCw :size="14" aria-hidden="true" />重试核心数据
              </button>
            </div>
            <div
              v-if="dataState.supportingDataLoading.value"
              class="strategy-data-notice"
              aria-live="polite"
            >
              <span class="strategy-data-spinner" aria-hidden="true"></span>
              正在载入持仓与交易摘要...
            </div>
            <div v-else-if="dataState.supportingDataError.value" class="strategy-data-notice danger" role="alert">
              <span>{{ dataState.supportingDataError.value }}</span>
              <button class="secondary-btn" type="button" @click="retrySupportingData">
                <RefreshCw :size="14" aria-hidden="true" />重试明细
              </button>
            </div>
            <div v-else-if="dataState.fullTradesError.value || dataState.fullHoldingsError.value" class="strategy-data-notice danger" role="alert">
              <span>{{ dataState.fullTradesError.value || dataState.fullHoldingsError.value }}</span>
              <button class="secondary-btn" type="button" @click="dataState.ensureFullDataForSection(activeSection)">
                <RefreshCw :size="14" aria-hidden="true" />重试完整数据
              </button>
            </div>

            <!-- Tab 栏快速切换 -->
            <div class="detail-workspace-tabs" role="tablist" aria-label="工作台分区快速切换">
              <button
                v-for="section in DETAIL_SECTIONS"
                :key="section.id"
                class="detail-workspace-tab-btn"
                :class="{ active: activeSection === section.id }"
                role="tab"
                :aria-selected="activeSection === section.id"
                type="button"
                @click="scrollToSection(section.id)"
              >
                {{ section.label }}
              </button>
            </div>

            <div class="detail-section-stack">
              <DetailOverviewSection />
              <DetailRulesSection />
              <DetailHoldingsSection />
              <DetailLedgerSection />
              <DetailReviewSection />
              <DetailPerformanceSection />
            </div>
          </div>
        </div>
      </div>
    </template>
  </section>
</template>

<style src="./strategy-detail-workbench.css"></style>
<style scoped>
.detail-workspace-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
  padding: 6px;
  background: var(--ui-surface-subtle);
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-md);
  overflow-x: auto;
}

.detail-workspace-tab-btn {
  padding: 6px 14px;
  font-size: 13px;
  font-weight: 500;
  border-radius: var(--ui-radius-sm);
  border: none;
  background: transparent;
  color: var(--ui-text-muted);
  cursor: pointer;
  white-space: nowrap;
  transition: all var(--ui-transition);
}

.detail-workspace-tab-btn:hover {
  color: var(--ui-text);
  background: var(--ui-surface-hover);
}

.detail-workspace-tab-btn.active {
  background: var(--ui-surface);
  color: var(--ui-primary);
  box-shadow: var(--ui-shadow-panel);
  font-weight: 600;
}
</style>
