<script setup lang="ts">
import {
  ChartNoAxesCombined,
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  LocateFixed,
  Maximize2,
  Minimize2,
  MousePointer2,
  Pin,
  RotateCcw,
  ScanLine,
  Settings2,
  ZoomIn,
  ZoomOut,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init } from '../lib/echarts'
import type { ECharts, EChartsOption } from '../lib/echarts'
import type { DailyHoldingsPayload, NetValuePayload } from '../types/library'
import { buildDailyReturns, buildHoldingStocksByDate, chartDateKey, formatDailyReturn } from '../utils/chartDayDetails'
import {
  clamp,
  buildRangeSummary,
  createDrawdownTracker,
  normalizeIndexRange,
  type RangeIndices as IndexRange,
  formatDrawdown,
  formatPercent,
  normalizeRangeValue,
  resolveRangeIndices,
} from '../utils/chart'
import { isDarkMode } from '../stores/themeStore'
import ChartIntervalPanel from './ChartIntervalPanel.vue'
import HistoricalScenarioPanel from './HistoricalScenarioPanel.vue'
import ChartSelectionStats from './ChartSelectionStats.vue'
import { buildNavSelectionStats } from '../utils/navSelection'
import {
  buildChartYAxis,
  buildNetValueChartOption,
  buildPlotLayout,
  netValuePalette,
  type ChartVariant,
  type NetValuePlot,
} from './netValueChartOptions'
import { buildNetValueTooltip, formatNetValueTooltip } from './netValueChartTooltip'
import { useNetValueChartSelection, type ChartSelection as SelectionState } from './useNetValueChartSelection'

const props = withDefaults(
  defineProps<{
    data: NetValuePayload | null
    focusDate: string
    title?: string
    note?: string
    showControls?: boolean
    showDataZoom?: boolean
    showSummary?: boolean
    presentation?: 'default' | 'editorial'
    variant?: ChartVariant
    baselineValue?: number | null
    dailyReturns?: ReadonlyMap<string, number | null>
    showHoldings?: boolean
    holdings?: DailyHoldingsPayload | null
    holdingsLoaded?: boolean
    holdingsLoading?: boolean
    holdingsError?: string
    holdingsGeneration?: string
  }>(),
  {
    title: '净值走势图',
    showControls: true,
    showDataZoom: true,
    showSummary: true,
    presentation: 'default',
    variant: 'default',
    baselineValue: null,
    showHoldings: false,
    holdingsLoaded: false,
    holdingsLoading: false,
    holdingsError: '',
  },
)

const emit = defineEmits<{
  focusDate: [date: string]
  analysisRange: [range: { start: string; end: string } | null]
  fullRange: []
  requestHoldings: [retry: boolean]
}>()

const showScenarios = ref(false)
function toggleScenarios() {
  showScenarios.value = !showScenarios.value
  if (showScenarios.value) emit('fullRange')
}
function selectScenario(range: IndexRange) {
  selectAnalysisRange(range, false)
  showScenarios.value = false
  showIntervalEditor.value = true
  zoomToAnalysisRange()
}

const chartWrapRef = ref<HTMLDivElement | null>(null)
const chartRef = ref<HTMLDivElement | null>(null)
const selectionBandStyle = ref<Record<string, string>>({
  left: '0px',
  top: '0px',
  width: '0px',
  height: '0px',
})
const selectionBoxStyle = ref<Record<string, string>>({
  left: '0px',
  top: '0px',
})
const rangeValue = ref<'all' | 10 | 60>('all')
const visibleRange = ref<IndexRange | null>(null)
const isLogScale = ref(false)
const benchmarkVisible = ref(props.presentation !== 'editorial')
const excessVisible = ref(props.presentation !== 'editorial')
const interactionMode = ref<'inspect' | 'select'>('inspect')
const mobileToolsOpen = ref(false)
const showIntervalEditor = ref(false)
const selection = useNetValueChartSelection(
  () => chartData.value,
  () => chartBaselineValue.value,
)
const { analysisRange, selectionShape, pendingIntervalStart, intervalPreview, analysisStatus, selectionBoxPayload } =
  selection
watch(analysisRange, (range) => {
  const dates = props.data?.dates || []
  emit(
    'analysisRange',
    range && dates[range.startIndex] && dates[range.endIndex]
      ? { start: String(dates[range.startIndex]), end: String(dates[range.endIndex]) }
      : null,
  )
})
const plotArea = ref({ left: 56, top: 24, right: 36, bottom: 104, width: 0, height: 0 })
const statsDocked = computed(() => plotArea.value.width < 560)
const hoveredIndex = ref<number | null>(null)
const isFocusPinned = ref(false)
watch([benchmarkVisible, excessVisible], () => {
  renderChart(true)
})
watch(interactionMode, async () => {
  selection.resetPointer()
  releaseFocus()
  await nextTick()
  refreshChartLayout()
})
watch([analysisRange, statsDocked, showIntervalEditor], async () => {
  await nextTick()
  refreshChartLayout()
})
watch(showIntervalEditor, (open) => {
  if (open && !analysisRange.value) analyzeVisibleRange()
})
const isBandVisible = ref(false)
const isFullscreen = ref(false)
const isTooltipVisible = ref(false)
const isCrosshairVisible = ref(false)
const crosshairStyle = ref<Record<string, string>>({
  left: '0px',
  top: '0px',
})

let chart: ECharts | null = null
let resizeObserver: ResizeObserver | null = null
const lastFocusedIndex = ref(-1)

const chartData = computed(() => {
  const dates = Array.isArray(props.data?.dates) ? props.data?.dates?.map(String) : []
  const netValues = Array.isArray(props.data?.net_value) ? props.data.net_value.map(Number).filter(Number.isFinite) : []
  const benchmarkValues = Array.isArray(props.data?.benchmark_net_value)
    ? props.data.benchmark_net_value.map(Number)
    : []
  const excessValues = Array.isArray(props.data?.excess_net_value) ? props.data.excess_net_value.map(Number) : []
  const hasSameLength = dates.length > 0 && netValues.length === dates.length
  const safeDates = hasSameLength ? dates : []
  return {
    dates: safeDates,
    values: hasSameLength ? netValues : [],
    benchmarkValues: benchmarkValues.length === dates.length ? benchmarkValues : [],
    excessValues: excessValues.length === dates.length ? excessValues : [],
    benchmarkLabel: String(props.data?.benchmark_label || props.data?.benchmark_name || '创业板指 399006.SZ'),
  }
})

const hasChartData = computed(() => chartData.value.dates.length > 0)
const chartBaselineValue = computed(() => {
  const value = Number(props.baselineValue)
  return Number.isFinite(value) && value > 0 ? value : null
})
const selectionStats = computed(() =>
  buildNavSelectionStats(
    chartData.value.dates,
    chartData.value.values,
    !statsDocked.value && intervalPreview.value ? intervalPreview.value : analysisRange.value,
    chartBaselineValue.value,
  ),
)
const focusedPoint = computed(() => {
  if (!chartData.value.dates.length) return null
  const index = clamp(
    lastFocusedIndex.value >= 0 ? lastFocusedIndex.value : chartData.value.dates.length - 1,
    0,
    chartData.value.dates.length - 1,
  )
  const value = Number(chartData.value.values[index])
  return {
    index,
    date: chartData.value.dates[index],
    value: Number.isFinite(value) ? value : null,
  }
})
const drawdownValues = computed(() => chartData.value.values.map(createDrawdownTracker(chartBaselineValue.value)))
const dailyReturnByDate = computed(() => props.dailyReturns ?? buildDailyReturns(props.data, chartBaselineValue.value))
const holdingStocksByDate = computed(() => buildHoldingStocksByDate(props.holdings))
function dayHoldings(date: string) {
  if (props.holdingsLoading) return { stocks: [], message: '持仓加载中…' }
  if (props.holdingsError) return { stocks: [], message: '持仓加载失败，可重试' }
  if (!props.holdingsLoaded) return { stocks: [], message: '移动光标查看持仓' }
  if (props.holdingsGeneration && props.holdings?.generation_id !== props.holdingsGeneration) {
    return { stocks: [], message: '持仓版本与当前结果不一致，请刷新页面' }
  }
  const stocks = holdingStocksByDate.value.get(chartDateKey(date))
  if (!stocks) return { stocks: [], message: '当日持仓数据未提供' }
  return { stocks, message: stocks.length ? `${stocks.length} 只` : '空仓' }
}
const inspectedPoint = computed(() => {
  const index = hoveredIndex.value ?? focusedPoint.value?.index
  if (index == null || !chartData.value.dates[index]) return null
  const finite = (value: number | undefined) => (value != null && Number.isFinite(value) ? value.toFixed(4) : '—')
  return {
    date: chartData.value.dates[index],
    value: finite(chartData.value.values[index]),
    benchmark: finite(chartData.value.benchmarkValues[index]),
    excess: finite(chartData.value.excessValues[index]),
    drawdown: drawdownValues.value[index],
    dailyReturn: dailyReturnByDate.value.get(chartDateKey(chartData.value.dates[index]!)),
    holdings: dayHoldings(chartData.value.dates[index]!),
  }
})
watch([hoveredIndex, isFocusPinned], () => {
  if (props.showHoldings && (hoveredIndex.value !== null || isFocusPinned.value)) emit('requestHoldings', false)
})
watch(
  [() => props.holdings, () => props.holdingsLoaded, () => props.holdingsLoading, () => props.holdingsError],
  async () => {
    await nextTick()
    const index = hoveredIndex.value ?? (isFocusPinned.value ? lastFocusedIndex.value : null)
    if (index === null || !chart || props.variant !== 'workbench') return
    // ECharts caches axis content at the same index: clear it before showing refreshed holdings.
    chart.dispatchAction({ type: 'hideTip' })
    chart.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex: index })
  },
)
const chartPalette = computed(() => netValuePalette(props.variant, isDarkMode.value))
const plot = computed<NetValuePlot>(() => ({
  data: chartData.value,
  variant: props.variant,
  dark: isDarkMode.value,
  logScale: isLogScale.value,
  rangeValue: rangeValue.value,
  benchmarkVisible: benchmarkVisible.value,
  excessVisible: excessVisible.value,
  drawdownValues: drawdownValues.value,
  palette: chartPalette.value,
}))
const chartNote = computed(() => {
  if (!hasChartData.value) return '当前策略还没有可展示的净值曲线。'
  const parts = ['十字光标会同步每日持仓焦点。']
  if (chartData.value.benchmarkValues.length) {
    parts.push(`基准：${chartData.value.benchmarkLabel}`)
  }
  if (chartData.value.excessValues.length) {
    parts.push('包含超额曲线')
  }
  return parts.join(' · ')
})
const displayChartNote = computed(() => props.note ?? chartNote.value)
const rangeSummary = computed(() =>
  buildRangeSummary(
    chartData.value.dates,
    chartData.value.values,
    visibleRange.value ?? resolveRangeIndices(chartData.value.dates, rangeValue.value),
    chartBaselineValue.value,
  ),
)
const isWorkbenchZoomed = computed(() => {
  if (props.variant !== 'workbench' || !visibleRange.value) return false
  const fullRange = resolveRangeIndices(chartData.value.dates, 'all')
  return Boolean(
    fullRange &&
    (visibleRange.value.startIndex > fullRange.startIndex || visibleRange.value.endIndex < fullRange.endIndex),
  )
})
const chartAriaLabel = computed(() => {
  const { dates, values } = chartData.value
  if (!dates.length || !values.length) return `${props.title}，暂无可用净值数据。`
  const summary = rangeSummary.value
  const startDate = summary?.startDate ?? dates[0]
  const endDate = summary?.endDate ?? dates[dates.length - 1]
  const pointCount = summary?.pointCount ?? dates.length
  const latestValue = summary?.latestValue ?? Number(values[values.length - 1])
  const periodReturn = summary?.returnRate ?? null
  const maximumDrawdown = summary?.maxDrawdown ?? null
  return [
    props.title,
    `${startDate}至${endDate}，共${pointCount}个净值点`,
    `最新净值${Number.isFinite(latestValue) ? latestValue.toFixed(4) : '-'}`,
    `区间收益${periodReturn == null ? '-' : formatPercent(periodReturn)}`,
    `最大回撤${formatSummaryDrawdown(maximumDrawdown)}`,
  ].join('。')
})

watch(chartData, async () => {
  await nextTick()
  renderChart()
})

watch(chartBaselineValue, async () => {
  await nextTick()
  renderChart()
})

watch(isFullscreen, async () => {
  await nextTick()
  chart?.resize()
  refreshChartLayout()
  if (selectionShape.value) syncSelectionOverlay(selectionShape.value)
})

watch(
  () => props.variant,
  async () => {
    await nextTick()
    renderChart()
  },
)

watch(
  () => props.focusDate,
  (value) => {
    if (props.variant === 'workbench') return
    if (!value || !chartData.value.dates.length) return
    const index = chartData.value.dates.indexOf(value)
    if (index >= 0) {
      syncFocusToIndex(index)
    }
  },
)

watch(isDarkMode, () => {
  renderChart(true)
})

function toggleLogScale() {
  isLogScale.value = !isLogScale.value
  renderChart(true)
}

onMounted(() => {
  renderChart()
  window.addEventListener('resize', handleResize)
  document.addEventListener('fullscreenchange', handleFullscreenChange)
  if (chartWrapRef.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(handleResize)
    resizeObserver.observe(chartWrapRef.value)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  document.removeEventListener('fullscreenchange', handleFullscreenChange)
  resizeObserver?.disconnect()
  resizeObserver = null
  disposeChart()
})

function handleResize() {
  chart?.resize()
  refreshChartLayout()
  if (selectionShape.value) {
    syncSelectionOverlay(selectionShape.value)
  }
}

function handleFullscreenChange() {
  isFullscreen.value = document.fullscreenElement === chartWrapRef.value
  nextTick(() => chart?.resize())
}

async function toggleFullscreen() {
  const target = chartWrapRef.value
  if (!target) return

  try {
    if (isFullscreen.value) {
      if (document.fullscreenElement && typeof document.exitFullscreen === 'function') {
        await document.exitFullscreen()
      }
      isFullscreen.value = false
    } else if (typeof target.requestFullscreen === 'function') {
      await target.requestFullscreen()
      isFullscreen.value = true
    } else {
      isFullscreen.value = true
    }
  } catch {
    isFullscreen.value = false
  }
  nextTick(() => chart?.resize())
}

function disposeChart() {
  if (!chart) return
  chart.off('datazoom')
  const zr = chart.getZr()
  zr.off('mousedown')
  zr.off('mousemove')
  zr.off('mouseup')
  zr.off('click')
  zr.off('globalout')
  chartRef.value?.removeEventListener('contextmenu', handleContextMenu, true)
  chart.dispose()
  chart = null
  visibleRange.value = null
  isTooltipVisible.value = false
  isCrosshairVisible.value = false
}

function chartLayout() {
  const fullscreenPlotTop =
    props.presentation === 'editorial'
      ? Math.ceil(
          (chartWrapRef.value?.querySelector('.chart-interaction-toolbar')?.getBoundingClientRect().height || 90) + 36,
        )
      : 116
  const hasDockedPanel = showIntervalEditor.value || (statsDocked.value && analysisRange.value)
  const dockedPanelSelector = showIntervalEditor.value ? '.chart-analysis-panel' : '.plot-selection-stats'
  const analysisOffset =
    isFullscreen.value && props.presentation === 'editorial' && hasDockedPanel
      ? Math.ceil((chartWrapRef.value?.querySelector(dockedPanelSelector)?.getBoundingClientRect().height || 240) + 24)
      : 0
  return buildPlotLayout(plot.value, {
    editorial: props.presentation === 'editorial',
    fullscreen: isFullscreen.value,
    showControls: props.showControls,
    showDataZoom: props.showDataZoom,
    selecting: interactionMode.value === 'select',
    fullscreenPlotTop,
    analysisOffset,
    ariaLabel: chartAriaLabel.value,
  })
}

function buildOption(): EChartsOption {
  const tooltip = buildNetValueTooltip(
    isDarkMode.value,
    props.variant === 'workbench'
      ? (params) =>
          formatNetValueTooltip(
            params,
            plot.value,
            lastFocusedIndex.value,
            dailyReturnByDate.value,
            props.showHoldings ? dayHoldings : undefined,
          )
      : undefined,
    () => ({
      chartTop: chartRef.value?.getBoundingClientRect().top || 0,
      bottomReserve: props.showHoldings && window.innerWidth <= 740 ? 72 : 0,
    }),
  )
  return buildNetValueChartOption(plot.value, visibleRange.value, chartLayout(), tooltip)
}

function formatSummaryDrawdown(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return '-'
  if (Math.abs(value) < 0.0000001) return '0.00%'
  return formatDrawdown(value)
}

function metricTone(value: number | null): string {
  if (value == null || Math.abs(value) < 0.0000001) return 'is-neutral'
  return value > 0 ? 'is-positive' : 'is-negative'
}

function asEventRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : null
}

function resolveZoomIndex(rawValue: unknown, rawPercent: unknown, fallback: number): number {
  const dates = chartData.value.dates
  const lastIndex = Math.max(0, dates.length - 1)
  if (rawValue != null) {
    const dateIndex = dates.indexOf(String(rawValue))
    if (dateIndex >= 0) return dateIndex
    if (typeof rawValue === 'number' && Number.isFinite(rawValue)) {
      return clamp(Math.round(rawValue), 0, lastIndex)
    }
  }
  const percent = Number(rawPercent)
  if (Number.isFinite(percent)) {
    return clamp(Math.round((clamp(percent, 0, 100) / 100) * lastIndex), 0, lastIndex)
  }
  return clamp(fallback, 0, lastIndex)
}

function resolveDataZoomRange(rawEvent: unknown): IndexRange | null {
  const event = asEventRecord(rawEvent)
  if (!event || !chartData.value.dates.length) return null
  const batch = Array.isArray(event.batch) ? event.batch.map(asEventRecord).find(Boolean) : null
  const payload = batch ?? event
  const currentRange = normalizeIndexRange(visibleRange.value, chartData.value.dates.length)
  const startIndex = resolveZoomIndex(payload.startValue, payload.start, currentRange.startIndex)
  const endIndex = resolveZoomIndex(payload.endValue, payload.end, currentRange.endIndex)
  return {
    startIndex: Math.min(startIndex, endIndex),
    endIndex: Math.max(startIndex, endIndex),
  }
}

function handleDataZoom(rawEvent: unknown) {
  if (!chart || (props.variant !== 'workbench' && !props.showDataZoom)) return
  const nextRange = resolveDataZoomRange(rawEvent)
  if (!nextRange) return
  if (
    visibleRange.value &&
    visibleRange.value.startIndex === nextRange.startIndex &&
    visibleRange.value.endIndex === nextRange.endIndex
  )
    return
  visibleRange.value = nextRange
  if (props.presentation === 'editorial') {
    hoveredIndex.value = null
    updatePlotArea()
  }
  if (props.variant === 'workbench') chart.setOption({ yAxis: buildChartYAxis(plot.value, nextRange) })
}

function attachDataZoomHandler() {
  if (!chart) return
  chart.off('datazoom')
  if (props.variant === 'workbench' || props.showDataZoom) chart.on('datazoom', handleDataZoom)
}

function renderChart(preserveView = false) {
  if (!chartRef.value || !hasChartData.value) {
    disposeChart()
    clearSelection()
    return
  }

  const instance = chart ?? init(chartRef.value)
  chart = instance
  const savedRange = preserveView ? visibleRange.value : null
  const savedFocus = preserveView ? lastFocusedIndex.value : -1
  const savedSelection = preserveView ? selectionShape.value : null
  if (!preserveView) releaseFocus()
  const initialRange = savedRange ?? resolveRangeIndices(chartData.value.dates, rangeValue.value)
  visibleRange.value = initialRange
  instance.setOption(buildOption(), true)
  attachSelectionHandlers()
  if (savedRange) updateVisibleRange(savedRange, false)
  else applyRange(rangeValue.value, props.variant !== 'workbench')
  attachDataZoomHandler()

  chart.off('click')
  chart.on('click', (params: unknown) => {
    if (props.presentation === 'editorial') return
    const record = params as Record<string, unknown> | null
    const name = typeof record?.name === 'string' ? record.name : ''
    if (name) {
      emit('focusDate', name)
    }
  })

  const preferredIndex = props.focusDate ? chartData.value.dates.indexOf(props.focusDate) : -1
  const preferredFocusIndex = preferredIndex >= 0 ? preferredIndex : chartData.value.dates.length - 1
  lastFocusedIndex.value = savedFocus >= 0 ? savedFocus : preferredFocusIndex
  if (savedSelection) applySelection(savedSelection, false)
  else if (props.presentation === 'editorial' && showIntervalEditor.value) analyzeVisibleRange()
  if (isFocusPinned.value) showTooltipAtIndex(lastFocusedIndex.value)
  else hideTooltip()
  updatePlotArea()
}

function syncFocusToIndex(index: number) {
  if (!chart || !chartData.value.dates.length) return
  const safeIndex = clamp(index, 0, chartData.value.dates.length - 1)
  lastFocusedIndex.value = safeIndex
}

function showTooltipAtIndex(index: number) {
  if (!chart || !chartData.value.dates.length) return
  const safeIndex = clamp(index, 0, chartData.value.dates.length - 1)
  lastFocusedIndex.value = safeIndex
  isTooltipVisible.value = true
  chart.dispatchAction({
    type: 'showTip',
    seriesIndex: 0,
    dataIndex: safeIndex,
  })
}

function hideTooltip() {
  isTooltipVisible.value = false
  chart?.dispatchAction({ type: 'hideTip' })
}

function hideCrosshair() {
  isCrosshairVisible.value = false
}

function releaseFocus() {
  isFocusPinned.value = false
  hoveredIndex.value = null
  hideTooltip()
  hideCrosshair()
}

function previewPointAtPixel(x: number, y: number) {
  if (!chart || isFocusPinned.value || interactionMode.value !== 'inspect') return
  const index = resolveDataIndex(chart.convertFromPixel({ xAxisIndex: 0 }, x))
  if (index < 0 || index >= chartData.value.dates.length) return
  hoveredIndex.value = index
  chart.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex: index })
  showCrosshairAtPixel(x, y)
}

function showCrosshairAtPixel(x: number, y: number) {
  const wrap = chartWrapRef.value
  if (!wrap) return
  crosshairStyle.value = {
    left: `${clamp(x, 0, wrap.clientWidth)}px`,
    top: `${clamp(y, 0, wrap.clientHeight)}px`,
  }
  isCrosshairVisible.value = true
}

function toggleCrosshairAtPixel(x: number, y: number) {
  if (isCrosshairVisible.value) {
    hideCrosshair()
  } else {
    showCrosshairAtPixel(x, y)
  }
}

function focusIndex(index: number) {
  if (!chartData.value.dates.length) return
  const safeIndex = clamp(Math.round(index), 0, chartData.value.dates.length - 1)
  const currentRange = visibleRange.value
  if (
    props.showDataZoom &&
    currentRange &&
    (safeIndex < currentRange.startIndex || safeIndex > currentRange.endIndex)
  ) {
    const total = chartData.value.dates.length
    const span = Math.max(2, Math.min(total, currentRange.endIndex - currentRange.startIndex + 1))
    const maxStart = Math.max(0, total - span)
    const nextStart = clamp(safeIndex - Math.floor((span - 1) / 2), 0, maxStart)
    updateVisibleRange({ startIndex: nextStart, endIndex: nextStart + span - 1 }, false)
  } else if (selectionShape.value && props.presentation !== 'editorial') {
    clearSelection()
  }
  syncFocusToIndex(safeIndex)
  emitFocusDate(safeIndex)
  if (props.presentation === 'editorial') {
    hoveredIndex.value = null
    isFocusPinned.value = true
    showTooltipAtIndex(safeIndex)
  }
}

function moveFocus(step: number) {
  const currentIndex = focusedPoint.value?.index ?? chartData.value.dates.length - 1
  focusIndex(currentIndex + step)
}

function focusLatest() {
  focusIndex(chartData.value.dates.length - 1)
}

function updateVisibleRange(range: IndexRange, showTooltip = true) {
  const safeRange = normalizeIndexRange(range, chartData.value.dates.length)
  visibleRange.value = safeRange
  rangeValue.value = 'all'
  if (chart) {
    chart.setOption({
      yAxis: buildChartYAxis(plot.value, safeRange),
      dataZoom: props.showDataZoom
        ? [
            {
              id: 'detail-zoom-inside',
              startValue: chartData.value.dates[safeRange.startIndex],
              endValue: chartData.value.dates[safeRange.endIndex],
            },
            {
              id: 'detail-zoom-slider',
              startValue: chartData.value.dates[safeRange.startIndex],
              endValue: chartData.value.dates[safeRange.endIndex],
            },
          ]
        : [],
    })
  }
  if (props.presentation === 'editorial') {
    selection.resetPreview()
    hideTooltip()
    hideCrosshair()
    updatePlotArea()
  } else clearSelection()
  if (showTooltip) {
    syncFocusToIndex(focusedPoint.value?.index ?? safeRange.endIndex)
  }
}

function zoomChart(direction: 1 | -1, anchorIndex?: number) {
  if (!chart || !props.showDataZoom || chartData.value.dates.length < 2) return
  const total = chartData.value.dates.length
  const currentRange = visibleRange.value ?? { startIndex: 0, endIndex: total - 1 }
  const currentSpan = currentRange.endIndex - currentRange.startIndex + 1
  const nextSpan =
    direction > 0 ? Math.max(2, Math.floor(currentSpan * 0.7)) : Math.min(total, Math.ceil(currentSpan / 0.7))
  if (nextSpan === currentSpan) return
  const anchor = anchorIndex ?? focusedPoint.value?.index ?? currentRange.endIndex
  const maxStart = Math.max(0, total - nextSpan)
  const nextStart = clamp(anchor - Math.floor((nextSpan - 1) / 2), 0, maxStart)
  updateVisibleRange({ startIndex: nextStart, endIndex: nextStart + nextSpan - 1 })
}

function handleChartKeydown(event: KeyboardEvent) {
  if (!hasChartData.value) return
  const step = event.shiftKey ? 10 : 1
  switch (event.key) {
    case 'ArrowLeft':
      event.preventDefault()
      moveFocus(-step)
      break
    case 'ArrowRight':
      event.preventDefault()
      moveFocus(step)
      break
    case 'Home':
      event.preventDefault()
      focusIndex(0)
      break
    case 'End':
      event.preventDefault()
      focusLatest()
      break
    case '+':
    case '=':
      event.preventDefault()
      zoomChart(1)
      break
    case '-':
    case '_':
      event.preventDefault()
      zoomChart(-1)
      break
    case 'Escape':
      event.preventDefault()
      event.stopPropagation()
      clearSelection()
      if (props.presentation === 'editorial') {
        releaseFocus()
        interactionMode.value = 'inspect'
      }
      if (props.variant === 'workbench') chart?.dispatchAction({ type: 'hideTip' })
      break
    default:
      break
  }
}

function applyRange(value: 'all' | 10 | 60, showTooltip = true) {
  rangeValue.value = normalizeRangeValue(value)
  if (!chart || !chartData.value.dates.length) return

  const range = resolveRangeIndices(chartData.value.dates, rangeValue.value)
  if (!range) return
  visibleRange.value = range
  if (props.presentation === 'editorial') {
    releaseFocus()
    syncFocusToIndex(range.endIndex)
  }

  chart.setOption({
    yAxis: buildChartYAxis(plot.value, range),
    dataZoom: props.showDataZoom
      ? [
          {
            id: 'detail-zoom-inside',
            startValue: chartData.value.dates[range.startIndex],
            endValue: chartData.value.dates[range.endIndex],
          },
          {
            id: 'detail-zoom-slider',
            startValue: chartData.value.dates[range.startIndex],
            endValue: chartData.value.dates[range.endIndex],
          },
        ]
      : [],
  })
  clearSelection()
  void showTooltip
  hideTooltip()
}

function refreshChartLayout() {
  if (!chart) return
  const layout = chartLayout()
  chart.setOption(layout)
  updatePlotArea(layout.grid)
}

function updatePlotArea(measuredGrid?: EChartsOption['grid']) {
  const wrap = chartWrapRef.value
  const element = chartRef.value
  if (!wrap || !element) return
  const grids = measuredGrid ?? chartLayout().grid
  const grid = (Array.isArray(grids) ? grids[0] : grids) as {
    left?: number
    right?: number
    top?: number
    bottom?: number
  }
  const width = element.clientWidth || wrap.clientWidth
  const height = element.clientHeight || wrap.clientHeight
  const left = Number(grid.left) || 56
  const right = Number(grid.right) || 36
  plotArea.value = {
    left: element.offsetLeft + left,
    right: Math.max(0, wrap.clientWidth - element.offsetLeft - width + right),
    top: element.offsetTop + (Number(grid.top) || 24),
    bottom: Math.max(0, wrap.clientHeight - element.offsetTop - height + (Number(grid.bottom) || 0)),
    width: Math.max(0, width - left - right),
    height: Math.max(0, height - (Number(grid.top) || 24) - (Number(grid.bottom) || 0)),
  }
}

const intervalSurfaceStyle = computed(() => ({
  left: `${plotArea.value.left}px`,
  right: `${plotArea.value.right}px`,
  top: `${plotArea.value.top}px`,
  bottom: `${plotArea.value.bottom}px`,
}))
const intervalBandStyle = computed(() => {
  const frame = plotArea.value
  const range = intervalPreview.value ?? selectionShape.value
  const pending = pendingIntervalStart.value
  if (!chart || (!range && pending == null) || !frame.width) return null
  const startIndex = pending ?? range!.startIndex
  const endIndex = pending ?? range!.endIndex
  const offsetX = chartRef.value?.offsetLeft || 0
  const start =
    Number(chart.convertToPixel({ xAxisIndex: 0 }, chartData.value.dates[startIndex])) + offsetX - frame.left
  const end = Number(chart.convertToPixel({ xAxisIndex: 0 }, chartData.value.dates[endIndex])) + offsetX - frame.left
  if (![start, end].every(Number.isFinite) || end < 0 || start > frame.width) return null
  let top = 0,
    bottom = frame.height
  if (pending == null && range) {
    const offsetY = chartRef.value?.offsetTop || 0
    top = Number(chart.convertToPixel({ yAxisIndex: 0 }, range.yMax)) + offsetY - frame.top
    bottom = Number(chart.convertToPixel({ yAxisIndex: 0 }, range.yMin)) + offsetY - frame.top
    if (![top, bottom].every(Number.isFinite)) return null
    const minimumHeight = Math.min(20, frame.height)
    top = clamp(top, 0, Math.max(0, frame.height - minimumHeight))
    bottom = clamp(Math.max(top + minimumHeight, bottom), 0, frame.height)
  }
  const left = clamp(start, 0, frame.width)
  return {
    left: `${left}px`,
    width: `${Math.max(3, clamp(end, 0, frame.width) - left)}px`,
    top: `${top}px`,
    height: `${bottom - top}px`,
  }
})
const selectionStatsStyle = computed(() => {
  if (statsDocked.value || !chartWrapRef.value) return {}
  const frame = plotArea.value
  const band = intervalBandStyle.value
  const width = 286
  const cardHeight = chartWrapRef.value.querySelector('.plot-selection-stats')?.getBoundingClientRect().height || 280
  const chartWidth = chartWrapRef.value.clientWidth
  const chartHeight = chartWrapRef.value.clientHeight
  const boxLeft = frame.left + (band ? parseFloat(band.left) : 0)
  const boxRight = boxLeft + (band ? parseFloat(band.width) : frame.width)
  const left =
    boxRight + width + 20 <= chartWidth
      ? boxRight + 10
      : boxLeft - width - 10 >= 8
        ? boxLeft - width - 10
        : chartWidth - width - 12
  return {
    width: `${width}px`,
    left: `${Math.max(8, left)}px`,
    top: `${clamp(frame.top + (band ? parseFloat(band.top) : 0), 8, Math.max(8, chartHeight - cardHeight - 12))}px`,
  }
})

function selectAnalysisRange(range: IndexRange, notifyFocus = true) {
  const bounds = selection.dateSelection(range)
  if (bounds) applySelection(bounds, notifyFocus)
}

function analyzeVisibleRange() {
  const range = visibleRange.value ?? resolveRangeIndices(chartData.value.dates, 'all')
  if (range) selectAnalysisRange(range, false)
}

function analyzeRecentRange() {
  const endIndex = visibleRange.value?.endIndex ?? chartData.value.dates.length - 1
  selectAnalysisRange({ startIndex: Math.max(0, endIndex - 19), endIndex })
}

function zoomToAnalysisRange() {
  const range = analysisRange.value
  if (!range) return
  updateVisibleRange(range, false)
  selectAnalysisRange(range, false)
  updatePlotArea()
}

function intervalIndexAtPointer(event: PointerEvent | WheelEvent): number {
  if (!chart || !chartRef.value) return -1
  const rect = chartRef.value.getBoundingClientRect()
  const x = clamp(
    event.clientX - rect.left,
    plotArea.value.left - chartRef.value.offsetLeft,
    plotArea.value.left - chartRef.value.offsetLeft + plotArea.value.width,
  )
  const index = resolveDataIndex(chart.convertFromPixel({ xAxisIndex: 0 }, x))
  return index < 0 ? -1 : clamp(index, 0, chartData.value.dates.length - 1)
}

function intervalValueAtPointer(event: PointerEvent): number {
  if (!chart || !chartRef.value) return 0
  const y = clamp(
    event.clientY - chartRef.value.getBoundingClientRect().top,
    plotArea.value.top - chartRef.value.offsetTop,
    plotArea.value.top - chartRef.value.offsetTop + plotArea.value.height,
  )
  return Number(chart.convertFromPixel({ yAxisIndex: 0 }, y))
}

function startIntervalPointer(event: PointerEvent) {
  if (event.button !== 0 || selection.pointerId !== null) return
  if (
    !selection.startPointer(
      event.pointerId,
      event.clientX,
      event.clientY,
      intervalIndexAtPointer(event),
      intervalValueAtPointer(event),
    )
  )
    return
  event.preventDefault()
  hideTooltip()
  hoveredIndex.value = null
  const surface = event.currentTarget as HTMLElement
  surface.focus({ preventScroll: true })
  surface.setPointerCapture?.(event.pointerId)
}

function moveIntervalPointer(event: PointerEvent) {
  if (selection.pointerId === null) {
    if (chartRef.value) {
      const rect = chartRef.value.getBoundingClientRect()
      previewPointAtPixel(event.clientX - rect.left, event.clientY - rect.top)
    }
    return
  }
  if (
    selection.pointerId === event.pointerId &&
    selection.movePointer(
      event.pointerId,
      event.clientX,
      event.clientY,
      intervalIndexAtPointer(event),
      intervalValueAtPointer(event),
    )
  )
    releaseFocus()
}

function finishIntervalPointer(event: PointerEvent) {
  if (selection.pointerId !== event.pointerId) return
  const index = intervalIndexAtPointer(event)
  const result = selection.finishPointer(event.pointerId, index, intervalValueAtPointer(event), interactionMode.value)
  ;(event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId)
  if (result === 'inspect') {
    if (isFocusPinned.value && index === lastFocusedIndex.value) releaseFocus()
    else {
      focusIndex(index)
      const rect = chartRef.value!.getBoundingClientRect()
      showCrosshairAtPixel(event.clientX - rect.left, event.clientY - rect.top)
    }
  } else if (result) applySelection(result)
}

function leaveIntervalPointer() {
  if (selection.pointerId !== null) return
  hoveredIndex.value = null
  if (!isFocusPinned.value) {
    hideTooltip()
    hideCrosshair()
  }
}

function handlePlotWheel(event: WheelEvent) {
  if (!event.ctrlKey || !props.showDataZoom) return
  event.preventDefault()
  if (selection.pointerId !== null) return
  const index = intervalIndexAtPointer(event)
  zoomChart(event.deltaY < 0 ? 1 : -1, index >= 0 ? index : undefined)
}

function clearSelection() {
  selection.clear()
  isBandVisible.value = false
  if (chart) chart.setOption({ series: [{ id: 'net-value-series', markArea: { data: [] } }] })
}

function updateSelectionBand(startX: number, startY: number, currentX: number, currentY: number) {
  const wrap = chartWrapRef.value
  if (!wrap) return
  const left = clamp(Math.min(startX, currentX), 0, wrap.clientWidth)
  const top = clamp(Math.min(startY, currentY), 0, wrap.clientHeight)
  const right = clamp(Math.max(startX, currentX), 0, wrap.clientWidth)
  const bottom = clamp(Math.max(startY, currentY), 0, wrap.clientHeight)
  selectionBandStyle.value = {
    left: `${left}px`,
    top: `${top}px`,
    width: `${Math.max(0, right - left)}px`,
    height: `${Math.max(0, bottom - top)}px`,
  }
  isBandVisible.value = true
}

function selectionPixels(selection: SelectionState) {
  if (!chart) return null
  const startDate = chartData.value.dates[selection.startIndex]
  const endDate = chartData.value.dates[selection.endIndex]
  const leftRaw = Number(chart.convertToPixel({ xAxisIndex: 0 }, startDate))
  const rightRaw = Number(chart.convertToPixel({ xAxisIndex: 0 }, endDate))
  const topRaw = Number(chart.convertToPixel({ yAxisIndex: 0 }, selection.yMax))
  const bottomRaw = Number(chart.convertToPixel({ yAxisIndex: 0 }, selection.yMin))
  if (![leftRaw, rightRaw, topRaw, bottomRaw].every(Number.isFinite)) return null
  const step =
    selection.endIndex > selection.startIndex
      ? Math.abs(rightRaw - leftRaw) / Math.max(1, selection.endIndex - selection.startIndex)
      : 16
  const xPadding = Math.max(8, step / 2)
  return {
    left: leftRaw - xPadding,
    right: rightRaw + xPadding,
    top: topRaw,
    bottom: bottomRaw,
  }
}

function syncSelectionOverlay(selection: SelectionState) {
  const pixels = selectionPixels(selection)
  if (!pixels) {
    isBandVisible.value = false
    return
  }
  updateSelectionBand(pixels.left, pixels.top, pixels.right, pixels.bottom)
}

function applySelection(bounds: SelectionState, notifyFocus = true) {
  const pixels = selectionPixels(bounds)
  if (!pixels || !chartWrapRef.value || !selection.commit(bounds, props.presentation === 'editorial')) return
  chart?.setOption({
    series: [
      {
        id: 'net-value-series',
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(37, 99, 235, 0.10)' },
          data: [
            [
              { xAxis: chartData.value.dates[bounds.startIndex], yAxis: bounds.yMax },
              { xAxis: chartData.value.dates[bounds.endIndex], yAxis: bounds.yMin },
            ],
          ],
        },
      },
    ],
  })
  syncSelectionOverlay(bounds)
  const wrap = chartWrapRef.value
  const margin = 12
  const boxLeft = clamp(pixels.right + 16, margin, Math.max(margin, wrap.clientWidth - 260))
  const boxTop = clamp(pixels.top - 16, margin, Math.max(margin, wrap.clientHeight - 132))
  selectionBoxStyle.value = {
    left: `${boxLeft}px`,
    top: `${boxTop}px`,
  }
  syncFocusToIndex(bounds.endIndex)
  if (notifyFocus) emitFocusDate(bounds.endIndex)
  if (
    notifyFocus &&
    props.presentation === 'editorial' &&
    statsDocked.value &&
    !isFullscreen.value &&
    !showIntervalEditor.value
  ) {
    void nextTick(() => {
      const card = chartWrapRef.value?.parentElement?.querySelector<HTMLElement>('.plot-selection-stats')
      const bounds = card?.getBoundingClientRect()
      if (bounds && (bounds.bottom > window.innerHeight || bounds.top < 0)) card?.scrollIntoView({ block: 'nearest' })
    })
  }
}

function emitFocusDate(index: number) {
  const safeIndex = clamp(index, 0, chartData.value.dates.length - 1)
  const nextDate = chartData.value.dates[safeIndex]
  if (nextDate && nextDate !== props.focusDate) {
    emit('focusDate', nextDate)
  }
}

function resolveDataIndex(rawValue: unknown): number {
  if (typeof rawValue === 'string') return chartData.value.dates.indexOf(rawValue)
  const num = Number(rawValue)
  return Number.isFinite(num) ? Math.round(num) : -1
}

function syncFocusToPixel(x: number): number {
  if (!chart || !chartWrapRef.value || !chartData.value.dates.length) return -1
  const safeX = clamp(x, 0, chartWrapRef.value.clientWidth)
  const rawIndex = chart.convertFromPixel({ xAxisIndex: 0 }, safeX)
  const resolvedIndex = resolveDataIndex(rawIndex)
  const focusIndex =
    resolvedIndex >= 0
      ? resolvedIndex
      : lastFocusedIndex.value >= 0
        ? lastFocusedIndex.value
        : chartData.value.dates.length - 1
  lastFocusedIndex.value = focusIndex
  emitFocusDate(focusIndex)
  return focusIndex
}

function toggleTooltipAtIndex(index: number) {
  if (index < 0) return
  if (isTooltipVisible.value) {
    hideTooltip()
  } else {
    showTooltipAtIndex(index)
  }
}

function handleContextMenu(event: MouseEvent) {
  if (props.presentation === 'editorial') return
  event.preventDefault()
  const target = event.target
  if (target instanceof Element && target.closest('.net-value-chart-actions, .chart-inline-fullscreen-exit')) return
  if (!chart || !chartRef.value) return
  const rect = chartRef.value.getBoundingClientRect()
  const x = Number.isFinite(event.offsetX) ? event.offsetX : event.clientX - rect.left
  const y = Number.isFinite(event.offsetY) ? event.offsetY : event.clientY - rect.top
  if (!chart.containPixel({ gridIndex: 0 }, [x, y])) return
  toggleTooltipAtIndex(syncFocusToPixel(x))
}

function attachSelectionHandlers() {
  if (!chart) return
  const zr = chart.getZr()
  zr.off('mousedown')
  zr.off('mousemove')
  zr.off('mouseup')
  zr.off('click')
  zr.off('globalout')
  chartRef.value?.removeEventListener('contextmenu', handleContextMenu, true)
  chartRef.value?.addEventListener('contextmenu', handleContextMenu, true)

  zr.on('mousedown', (event) => {
    if (props.presentation === 'editorial') return
    const pointerEvent = event.event as MouseEvent | undefined
    if (pointerEvent && typeof pointerEvent.button === 'number' && pointerEvent.button !== 0) return
    if (!chart?.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) return
    if (selectionShape.value) {
      clearSelection()
      syncFocusToPixel(event.offsetX)
      return
    }
    selection.startCanvasDrag(event.offsetX, event.offsetY)
    syncFocusToPixel(event.offsetX)
    updateSelectionBand(event.offsetX, event.offsetY, event.offsetX, event.offsetY)
  })

  zr.on('mousemove', (event) => {
    if (chart?.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) {
      if (props.presentation === 'editorial') previewPointAtPixel(event.offsetX, event.offsetY)
      else syncFocusToPixel(event.offsetX)
    }
    const drag = selection.moveCanvasDrag(event.offsetX, event.offsetY)
    if (drag) updateSelectionBand(drag.startX, drag.startY, drag.currentX, drag.currentY)
  })

  zr.on('click', (event) => {
    const pointerEvent = event.event as MouseEvent | undefined
    if (pointerEvent && typeof pointerEvent.button === 'number' && pointerEvent.button !== 0) return
    if (!chart?.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) return
    if (props.presentation === 'editorial') {
      if (interactionMode.value !== 'inspect') return
      const index = resolveDataIndex(chart.convertFromPixel({ xAxisIndex: 0 }, event.offsetX))
      if (index < 0 || index >= chartData.value.dates.length) return
      if (isFocusPinned.value && index === lastFocusedIndex.value) releaseFocus()
      else {
        focusIndex(index)
        showCrosshairAtPixel(event.offsetX, event.offsetY)
      }
      return
    }
    syncFocusToPixel(event.offsetX)
    toggleCrosshairAtPixel(event.offsetX, event.offsetY)
  })

  zr.on('mouseup', () => {
    if (props.presentation === 'editorial') return
    if (!chart) return
    const instance = chart
    const bounds = selection.finishCanvasDrag(
      (x) => resolveDataIndex(instance.convertFromPixel({ xAxisIndex: 0 }, x)),
      (y) => Number(instance.convertFromPixel({ yAxisIndex: 0 }, y)),
    )
    if (bounds === 'hide-band') isBandVisible.value = false
    else if (bounds) applySelection(bounds)
  })

  zr.on('globalout', () => {
    if (props.presentation === 'editorial') {
      if (selection.cancelCanvasDrag()) isBandVisible.value = false
      hoveredIndex.value = null
      if (!isFocusPinned.value) {
        hideTooltip()
        hideCrosshair()
      }
      return
    }
    if (!chartData.value.dates.length) return
    const fallbackIndex = lastFocusedIndex.value >= 0 ? lastFocusedIndex.value : chartData.value.dates.length - 1
    syncFocusToIndex(fallbackIndex)
  })
}
</script>

<template>
  <section
    class="panel net-value-chart-panel"
    :class="{ 'chart-editorial': presentation === 'editorial' }"
    @keydown.esc="handleChartKeydown"
  >
    <header class="panel-head net-value-chart-head">
      <div class="net-value-chart-heading">
        <h2 class="panel-title"><ChartNoAxesCombined :size="17" aria-hidden="true" />{{ props.title }}</h2>
        <p v-if="displayChartNote" class="panel-note">{{ displayChartNote }}</p>
      </div>
    </header>

    <div
      v-if="props.showSummary && hasChartData && rangeSummary"
      class="net-value-chart-summary"
      role="group"
      aria-label="当前图表区间摘要"
    >
      <div class="net-value-summary-item">
        <span class="net-value-summary-label">最新净值</span>
        <strong class="net-value-summary-value">
          {{ rangeSummary.latestValue == null ? '-' : rangeSummary.latestValue.toFixed(4) }}
        </strong>
      </div>
      <div class="net-value-summary-item">
        <span class="net-value-summary-label">区间收益</span>
        <strong :class="['net-value-summary-value', metricTone(rangeSummary.returnRate)]">
          {{ rangeSummary.returnRate == null ? '-' : formatPercent(rangeSummary.returnRate) }}
        </strong>
      </div>
      <div class="net-value-summary-item">
        <span class="net-value-summary-label">最大回撤</span>
        <strong :class="['net-value-summary-value', metricTone(rangeSummary.maxDrawdown)]">
          {{ formatSummaryDrawdown(rangeSummary.maxDrawdown) }}
        </strong>
      </div>
      <div class="net-value-summary-item net-value-summary-dates">
        <span class="net-value-summary-label">起止日期</span>
        <strong class="net-value-summary-value">{{ rangeSummary.startDate }} ~ {{ rangeSummary.endDate }}</strong>
      </div>
    </div>

    <Teleport :to="chartWrapRef || 'body'" :disabled="!isFullscreen">
      <div
        v-if="presentation === 'editorial' && hasChartData && showControls"
        class="net-value-chart-actions chart-panel-actions chart-interaction-toolbar"
        :class="{ 'is-fullscreen-toolbar': isFullscreen, 'is-tools-open': mobileToolsOpen }"
      >
        <div class="chart-toolbar-primary">
          <div class="range-chip-group" role="group" aria-label="净值显示区间">
            <slot name="range-controls">
              <button
                class="toolbar-btn"
                type="button"
                :class="{ active: rangeValue === 10 }"
                :aria-pressed="rangeValue === 10"
                @click="applyRange(10)"
              >
                近10日
              </button>
              <button
                class="toolbar-btn"
                type="button"
                :class="{ active: rangeValue === 60 }"
                :aria-pressed="rangeValue === 60"
                @click="applyRange(60)"
              >
                近60日
              </button>
              <button
                class="toolbar-btn"
                type="button"
                :class="{ active: rangeValue === 'all' }"
                :aria-pressed="rangeValue === 'all'"
                @click="applyRange('all')"
              >
                全区间
              </button>
            </slot>
          </div>
          <div class="chart-series-controls" role="group" aria-label="显示的净值曲线">
            <span class="chart-series-label"><i :style="{ background: chartPalette.strategy }"></i>策略净值</span>
            <button
              v-if="chartData.benchmarkValues.length"
              type="button"
              class="chart-series-toggle"
              :aria-pressed="benchmarkVisible"
              :title="chartData.benchmarkLabel"
              @click="benchmarkVisible = !benchmarkVisible"
            >
              <i :style="{ background: chartPalette.benchmark }"></i>基准
            </button>
            <button
              v-if="chartData.excessValues.length"
              type="button"
              class="chart-series-toggle"
              :aria-pressed="excessVisible"
              @click="excessVisible = !excessVisible"
            >
              <i :style="{ background: chartPalette.excess }"></i>超额
            </button>
          </div>
        </div>
        <button
          class="chart-mobile-tools-toggle"
          type="button"
          :aria-expanded="mobileToolsOpen"
          @click="mobileToolsOpen = !mobileToolsOpen"
        >
          <Settings2 :size="14" aria-hidden="true" />{{ mobileToolsOpen ? '收起工具' : '图表工具' }}
        </button>
        <div class="chart-toolbar-secondary">
          <div class="chart-interaction-modes" role="group" aria-label="图表交互模式">
            <button type="button" :aria-pressed="interactionMode === 'inspect'" @click="interactionMode = 'inspect'">
              <MousePointer2 :size="14" aria-hidden="true" />十字光标
            </button>
            <button type="button" :aria-pressed="interactionMode === 'select'" @click="interactionMode = 'select'">
              <ScanLine :size="14" aria-hidden="true" />框选统计
            </button>
            <button type="button" :aria-pressed="showIntervalEditor" @click="showIntervalEditor = !showIntervalEditor">
              <CalendarRange :size="14" aria-hidden="true" />日期范围
            </button>
            <button type="button" :aria-expanded="showScenarios" @click="toggleScenarios">
              <CalendarRange :size="14" aria-hidden="true" />历史情景
            </button>
          </div>
          <div class="chart-view-tools" role="group" aria-label="净值图表视图">
            <button
              class="toolbar-btn log-scale-toggle"
              type="button"
              :aria-pressed="isLogScale"
              title="切换普通/对数坐标"
              @click="toggleLogScale"
            >
              {{ isLogScale ? '对数坐标' : '线性坐标' }}
            </button>
            <template v-if="showDataZoom">
              <button class="chart-icon-btn" type="button" aria-label="缩小显示区间" title="放大" @click="zoomChart(1)">
                <ZoomIn :size="16" aria-hidden="true" />
              </button>
              <button
                class="chart-icon-btn"
                type="button"
                aria-label="扩大显示区间"
                title="缩小"
                @click="zoomChart(-1)"
              >
                <ZoomOut :size="16" aria-hidden="true" />
              </button>
              <button
                class="chart-reset-view"
                type="button"
                aria-label="恢复全区间"
                :disabled="!isWorkbenchZoomed && !selectionBoxPayload"
                @click="applyRange('all', false)"
              >
                <RotateCcw :size="14" aria-hidden="true" />重置视图
              </button>
            </template>
            <button
              v-if="!isFullscreen"
              class="chart-icon-btn chart-fullscreen-btn"
              type="button"
              aria-label="全屏查看图表"
              title="全屏查看图表"
              @click="toggleFullscreen"
            >
              <Maximize2 :size="16" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
      <div
        v-else-if="hasChartData && (props.showControls || (props.variant === 'workbench' && props.showDataZoom))"
        class="net-value-chart-actions chart-overlay-actions chart-panel-actions"
        :class="{ 'is-fullscreen-toolbar': isFullscreen }"
      >
        <div v-if="props.showControls" class="detail-toolbar chart-control-row chart-range-row">
          <div class="range-chip-group" role="group" aria-label="净值显示区间">
            <slot name="range-controls">
              <button
                class="toolbar-btn"
                type="button"
                :class="{ active: rangeValue === 10 }"
                :aria-pressed="rangeValue === 10"
                @click="applyRange(10)"
              >
                近10日
              </button>
              <button
                class="toolbar-btn"
                type="button"
                :class="{ active: rangeValue === 60 }"
                :aria-pressed="rangeValue === 60"
                @click="applyRange(60)"
              >
                近60日
              </button>
              <button
                class="toolbar-btn"
                type="button"
                :class="{ active: rangeValue === 'all' }"
                :aria-pressed="rangeValue === 'all'"
                @click="applyRange('all')"
              >
                全区间
              </button>
            </slot>
            <button
              class="toolbar-btn log-scale-toggle"
              type="button"
              :class="{ active: isLogScale }"
              :aria-pressed="isLogScale"
              title="切换普通/对数坐标"
              @click="toggleLogScale"
            >
              {{ isLogScale ? '对数' : '线性' }}
            </button>
          </div>
        </div>
        <div v-if="props.showControls" class="detail-toolbar chart-control-row chart-focus-row">
          <div class="chart-navigation-controls" role="group" aria-label="净值点导航">
            <button
              class="chart-icon-btn"
              type="button"
              aria-label="上一个净值点"
              title="上一个净值点"
              :disabled="!focusedPoint || focusedPoint.index <= 0"
              @click="moveFocus(-1)"
            >
              <ChevronLeft :size="16" aria-hidden="true" />
            </button>
            <button
              class="chart-focus-readout"
              type="button"
              aria-label="定位到最新净值"
              title="定位到最新净值"
              :disabled="!focusedPoint"
              @click="focusLatest"
            >
              <LocateFixed :size="15" aria-hidden="true" />
              <span>{{ focusedPoint?.date || '-' }}</span>
            </button>
            <button
              class="chart-icon-btn"
              type="button"
              aria-label="下一个净值点"
              title="下一个净值点"
              :disabled="!focusedPoint || focusedPoint.index >= chartData.dates.length - 1"
              @click="moveFocus(1)"
            >
              <ChevronRight :size="16" aria-hidden="true" />
            </button>
          </div>
          <div v-if="props.showDataZoom" class="chart-zoom-controls" role="group" aria-label="净值图表缩放">
            <button
              class="chart-icon-btn"
              type="button"
              aria-label="缩小显示区间"
              title="缩小显示区间"
              @click="zoomChart(1)"
            >
              <ZoomIn :size="16" aria-hidden="true" />
            </button>
            <button
              class="chart-icon-btn"
              type="button"
              aria-label="扩大显示区间"
              title="扩大显示区间"
              @click="zoomChart(-1)"
            >
              <ZoomOut :size="16" aria-hidden="true" />
            </button>
          </div>
          <button
            class="secondary-btn chart-selection-cancel"
            type="button"
            :disabled="!selectionBoxPayload"
            @click="clearSelection"
          >
            取消框选
          </button>
          <button
            v-if="props.showControls && !isFullscreen"
            class="chart-icon-btn chart-fullscreen-btn"
            type="button"
            :aria-label="isFullscreen ? '退出全屏' : '全屏查看图表'"
            :title="isFullscreen ? '退出全屏' : '全屏查看图表'"
            :aria-pressed="isFullscreen"
            @click="toggleFullscreen"
          >
            <Minimize2 v-if="isFullscreen" :size="16" aria-hidden="true" />
            <Maximize2 v-else :size="16" aria-hidden="true" />
          </button>
          <button
            v-if="props.variant === 'workbench' && props.showDataZoom && props.showControls && isWorkbenchZoomed"
            class="secondary-btn chart-reset-btn"
            type="button"
            aria-label="恢复全区间"
            title="恢复全区间"
            @click="applyRange('all', false)"
          >
            <RotateCcw :size="16" aria-hidden="true" />
          </button>
        </div>
        <button
          v-if="props.variant === 'workbench' && props.showDataZoom && !props.showControls"
          class="secondary-btn chart-reset-btn"
          type="button"
          aria-label="恢复全区间"
          title="恢复全区间"
          :disabled="!isWorkbenchZoomed"
          @click="applyRange('all', false)"
        >
          <RotateCcw :size="16" aria-hidden="true" />
        </button>
      </div>
    </Teleport>

    <Teleport :to="chartWrapRef || 'body'" :disabled="!isFullscreen">
      <HistoricalScenarioPanel
        v-if="presentation === 'editorial' && showScenarios && hasChartData"
        :class="{ 'is-fullscreen-scenarios': isFullscreen }"
        :dates="chartData.dates"
        @select="selectScenario"
        @close="showScenarios = false"
      />
      <ChartIntervalPanel
        v-if="presentation === 'editorial' && showIntervalEditor && hasChartData"
        :class="{ 'is-fullscreen-analysis': isFullscreen }"
        :dates="chartData.dates"
        :values="chartData.values"
        :baseline-value="chartBaselineValue"
        :range="analysisRange"
        :status="analysisStatus"
        @select="selectAnalysisRange"
        @current="analyzeVisibleRange"
        @recent="analyzeRecentRange"
        @zoom="zoomToAnalysisRange"
        @clear="clearSelection"
        @close="showIntervalEditor = false"
      />
    </Teleport>

    <div
      v-if="presentation === 'editorial' && inspectedPoint"
      class="chart-point-inspector"
      :class="{ 'is-pinned': isFocusPinned }"
    >
      <div class="chart-inspector-date">
        <span>{{ isFocusPinned ? '已固定日期' : hoveredIndex !== null ? '悬停预览' : '当前日期' }}</span
        ><strong>{{ inspectedPoint.date }}</strong>
      </div>
      <div>
        <span>策略净值</span><strong>{{ inspectedPoint.value }}</strong>
      </div>
      <div class="chart-inspector-daily-return">
        <span>当日涨跌</span><strong>{{ formatDailyReturn(inspectedPoint.dailyReturn) }}</strong>
      </div>
      <div v-if="benchmarkVisible && chartData.benchmarkValues.length">
        <span>基准净值</span><strong>{{ inspectedPoint.benchmark }}</strong>
      </div>
      <div v-if="excessVisible && chartData.excessValues.length">
        <span>超额净值</span><strong>{{ inspectedPoint.excess }}</strong>
      </div>
      <div>
        <span>当日回撤</span
        ><strong class="metric-negative">{{
          inspectedPoint.drawdown == null ? '—' : formatSummaryDrawdown(inspectedPoint.drawdown)
        }}</strong>
      </div>
      <div v-if="showHoldings" class="chart-inspector-holdings">
        <span>当日持仓</span><strong>{{ inspectedPoint.holdings.message }}</strong>
        <button v-if="holdingsError" class="chart-icon-btn" type="button" @click="emit('requestHoldings', true)">
          重试持仓
        </button>
      </div>
      <div class="chart-inspector-navigation" role="group" aria-label="净值点导航">
        <button
          class="chart-icon-btn"
          type="button"
          aria-label="上一个净值点"
          title="上一个交易日"
          :disabled="!focusedPoint || focusedPoint.index <= 0"
          @click="moveFocus(-1)"
        >
          <ChevronLeft :size="15" aria-hidden="true" />
        </button>
        <button type="button" aria-label="定位到最新净值" title="定位到最新净值" @click="focusLatest">
          <LocateFixed :size="14" aria-hidden="true" />最新
        </button>
        <button
          class="chart-icon-btn"
          type="button"
          aria-label="下一个净值点"
          title="下一个交易日"
          :disabled="!focusedPoint || focusedPoint.index >= chartData.dates.length - 1"
          @click="moveFocus(1)"
        >
          <ChevronRight :size="15" aria-hidden="true" />
        </button>
        <button v-if="isFocusPinned" class="chart-unpin" type="button" aria-label="解除日期固定" @click="releaseFocus">
          <Pin :size="13" aria-hidden="true" />解除固定
        </button>
      </div>
    </div>

    <div v-if="!hasChartData" class="empty-state detail-chart-empty">暂无回测数据</div>
    <div
      v-else
      ref="chartWrapRef"
      class="detail-chart-wrap"
      :class="{
        'is-chart-fullscreen': isFullscreen,
        'is-selecting-range': presentation === 'editorial' && interactionMode === 'select',
      }"
    >
      <button
        v-if="isFullscreen"
        class="chart-icon-btn chart-inline-fullscreen-exit"
        type="button"
        aria-label="退出全屏"
        title="退出全屏"
        @click="toggleFullscreen"
      >
        <Minimize2 :size="17" aria-hidden="true" />
      </button>
      <div
        ref="chartRef"
        class="detail-chart"
        role="img"
        tabindex="0"
        aria-keyshortcuts="ArrowLeft ArrowRight Home End + - Escape"
        :aria-label="chartAriaLabel"
        @keydown="handleChartKeydown"
        @dblclick="presentation === 'editorial' && interactionMode === 'inspect' && applyRange('all', false)"
      ></div>
      <div
        v-if="isCrosshairVisible"
        class="detail-crosshair detail-crosshair-vertical"
        :style="{ left: crosshairStyle.left }"
        aria-hidden="true"
      ></div>
      <div
        v-if="isCrosshairVisible"
        class="detail-crosshair detail-crosshair-horizontal"
        :style="{ top: crosshairStyle.top }"
        aria-hidden="true"
      ></div>
      <div
        v-if="isBandVisible && presentation !== 'editorial'"
        class="detail-selection-band"
        :style="selectionBandStyle"
      ></div>
      <div
        v-if="presentation === 'editorial'"
        class="interval-range-surface"
        :style="intervalSurfaceStyle"
        :data-mode="interactionMode"
        role="group"
        aria-label="净值图交互区：拖动框选统计，单击定位日期"
        tabindex="0"
        aria-keyshortcuts="ArrowLeft ArrowRight Home End + - Escape"
        @pointerdown.stop="startIntervalPointer"
        @pointermove.stop="moveIntervalPointer"
        @pointerup.stop="finishIntervalPointer"
        @pointerleave="leaveIntervalPointer"
        @pointercancel="selection.cancelPointer"
        @lostpointercapture="selection.cancelPointer"
        @wheel="handlePlotWheel"
        @keydown="handleChartKeydown"
        @contextmenu.prevent="clearSelection"
        @dblclick="applyRange('all', false)"
      >
        <div
          v-if="intervalBandStyle"
          class="interval-range-band"
          :class="{ 'is-preview': intervalPreview }"
          :style="intervalBandStyle"
        ></div>
        <span
          v-if="pendingIntervalStart != null || (interactionMode === 'select' && !analysisRange && !intervalPreview)"
          class="interval-range-instruction"
          >{{ pendingIntervalStart == null ? '拖动框选，或点击两个端点' : '起点已选，点击终点完成统计' }}</span
        >
      </div>
      <div
        v-if="presentation !== 'editorial' && selectionBoxPayload"
        class="detail-selection-box"
        :style="selectionBoxStyle"
      >
        <p class="detail-selection-title">框选区间</p>
        <div class="detail-selection-row">
          <span>时间区间</span>
          <span>{{ selectionBoxPayload.dateRange }}</span>
        </div>
        <div class="detail-selection-row">
          <span>净值范围</span>
          <span>{{ selectionBoxPayload.valueRange }}</span>
        </div>
        <div class="detail-selection-row">
          <span>区间收益</span>
          <span>{{ formatPercent(selectionBoxPayload.returnRate) }}</span>
        </div>
        <div class="detail-selection-row">
          <span>最大回撤</span>
          <span>{{ formatDrawdown(selectionBoxPayload.maxDrawdown) }}</span>
        </div>
      </div>
    </div>
    <Teleport :to="chartWrapRef || 'body'" :disabled="!isFullscreen && statsDocked">
      <ChartSelectionStats
        v-if="presentation === 'editorial' && selectionStats && !showIntervalEditor"
        class="plot-selection-stats"
        :class="{ 'is-docked': statsDocked, 'is-fullscreen-docked': isFullscreen && statsDocked }"
        :style="selectionStatsStyle"
        :stats="selectionStats"
        :preview="Boolean(intervalPreview)"
        :can-zoom="showDataZoom"
        @clear="clearSelection"
        @zoom="zoomToAnalysisRange"
      />
    </Teleport>
    <Teleport :to="chartWrapRef || 'body'" :disabled="!isFullscreen">
      <div
        v-if="presentation === 'editorial' && hasChartData"
        class="chart-interaction-footer"
        :class="{ 'is-fullscreen-summary': isFullscreen }"
      >
        <p class="chart-interaction-hint" aria-live="polite">
          <MousePointer2 :size="13" aria-hidden="true" /><span>{{
            analysisStatus || '左键拖动框选统计，单击定位；右键 / Esc 清除，Ctrl + 滚轮缩放，双击复位。'
          }}</span>
        </p>
      </div>
    </Teleport>
  </section>
</template>
