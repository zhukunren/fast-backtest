<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init } from '../lib/echarts'
import type { ECharts, EChartsOption, SeriesOption } from '../lib/echarts'
import type { NetValuePayload, TimingRegion } from '../types/library'
import {
  clamp,
  computeSliceMetrics,
  formatDrawdown,
  formatPercent,
  normalizeRangeValue,
  resolveFixedAxisRange,
  resolveRangeIndices,
} from '../utils/chart'

interface SelectionState {
  startIndex: number
  endIndex: number
  yMin: number
  yMax: number
}

interface DragState {
  startX: number
  startY: number
  currentX: number
  currentY: number
}

const props = withDefaults(defineProps<{
  data: NetValuePayload | null
  focusDate: string
  title?: string
  note?: string
  showControls?: boolean
  showDataZoom?: boolean
}>(), {
  title: '净值走势图',
  showControls: true,
  showDataZoom: true,
})

const emit = defineEmits<{
  focusDate: [date: string]
}>()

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
const selectionBoxPayload = ref<{
  dateRange: string
  valueRange: string
  returnRate: number
  maxDrawdown: number
} | null>(null)
const rangeValue = ref<'all' | 10 | 60>('all')
const isBandVisible = ref(false)
const isSelectionBoxVisible = ref(false)

let chart: ECharts | null = null
let dragState: DragState | null = null
let activeSelection: SelectionState | null = null
let lastFocusedIndex = -1

const chartData = computed(() => {
  const dates = Array.isArray(props.data?.dates) ? props.data?.dates?.map(String) : []
  const netValues = Array.isArray(props.data?.net_value) ? props.data.net_value.map(Number).filter(Number.isFinite) : []
  const benchmarkValues = Array.isArray(props.data?.benchmark_net_value) ? props.data.benchmark_net_value.map(Number) : []
  const excessValues = Array.isArray(props.data?.excess_net_value) ? props.data.excess_net_value.map(Number) : []
  const hasSameLength = dates.length > 0 && netValues.length === dates.length
  const safeDates = hasSameLength ? dates : []
  return {
    dates: safeDates,
    values: hasSameLength ? netValues : [],
    benchmarkValues: benchmarkValues.length === dates.length ? benchmarkValues : [],
    excessValues: excessValues.length === dates.length ? excessValues : [],
    benchmarkLabel: String(props.data?.benchmark_label || props.data?.benchmark_name || '创业板指 399006.SZ'),
    timingRegions: normalizeTimingRegions(props.data, safeDates),
  }
})

const hasChartData = computed(() => chartData.value.dates.length > 0)
const chartNote = computed(() => {
  if (!hasChartData.value) return '当前策略还没有可展示的净值曲线。'
  const parts = ['黑底卡片会随十字光标移动并同步每日持仓焦点。']
  if (chartData.value.benchmarkValues.length) {
    parts.push(`基准：${chartData.value.benchmarkLabel}`)
  }
  if (chartData.value.excessValues.length) {
    parts.push('包含超额曲线')
  }
  if (chartData.value.timingRegions.length) {
    parts.push('指数择时：绿色允许开仓，红色禁止开仓')
  }
  return parts.join(' · ')
})
const displayChartNote = computed(() => props.note ?? chartNote.value)

watch(chartData, async () => {
  await nextTick()
  renderChart()
})

watch(
  () => props.focusDate,
  value => {
    if (!value || !chartData.value.dates.length) return
    const index = chartData.value.dates.indexOf(value)
    if (index >= 0) {
      syncFocusToIndex(index)
    }
  },
)

onMounted(() => {
  renderChart()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  disposeChart()
})

function handleResize() {
  chart?.resize()
  if (activeSelection) {
    syncSelectionOverlay(activeSelection)
  }
}

function disposeChart() {
  if (!chart) return
  const zr = chart.getZr()
  zr.off('mousedown')
  zr.off('mousemove')
  zr.off('mouseup')
  zr.off('globalout')
  chart.dispose()
  chart = null
}

function buildOption(): EChartsOption {
  const hasBenchmark = chartData.value.benchmarkValues.length === chartData.value.dates.length
  const hasExcess = chartData.value.excessValues.length === chartData.value.dates.length
  const hasTiming = chartData.value.timingRegions.length > 0
  const series: SeriesOption[] = [
    {
      id: 'net-value-series',
      name: '策略净值',
      type: 'line',
      data: chartData.value.values,
      showSymbol: false,
      lineStyle: { width: 2, color: '#2563eb' },
      itemStyle: { color: '#2563eb' },
      areaStyle: { color: 'rgba(37, 99, 235, 0.08)' },
      markLine: {
        silent: true,
        symbol: 'none',
        lineStyle: { color: 'rgba(132, 148, 168, 0.5)', type: 'dashed' },
        label: { color: '#8494a8', formatter: '1.00' },
        data: [{ yAxis: 1 }],
      },
    },
  ]
  if (hasBenchmark) {
    series.push({
      id: 'benchmark-series',
      name: chartData.value.benchmarkLabel,
      type: 'line',
      data: chartData.value.benchmarkValues,
      showSymbol: false,
      lineStyle: { width: 1.7, color: '#64748b' },
      itemStyle: { color: '#64748b' },
    })
  }
  if (hasExcess) {
    series.push({
      id: 'excess-series',
      name: '超额曲线',
      type: 'line',
      data: chartData.value.excessValues,
      showSymbol: false,
      lineStyle: { width: 1.9, color: '#0f766e' },
      itemStyle: { color: '#0f766e' },
    })
  }
  if (hasTiming) {
    series.push({
      id: 'timing-background-series',
      name: '',
      type: 'line',
      data: chartData.value.values,
      showSymbol: false,
      silent: true,
      lineStyle: { opacity: 0 },
      itemStyle: { opacity: 0 },
      tooltip: { show: false },
      markArea: {
        silent: true,
        label: { show: false },
        itemStyle: { opacity: 1 },
        data: buildTimingMarkAreaData(chartData.value.timingRegions, chartData.value.dates),
      },
      z: 0,
    } as SeriesOption)
  }

  return {
    animation: false,
    legend: (hasBenchmark || hasExcess)
      ? {
          top: 2,
          left: 56,
          itemWidth: 18,
          itemHeight: 2,
          textStyle: { color: '#586a80', fontSize: 12 },
        }
      : undefined,
    tooltip: {
      trigger: 'axis',
      triggerOn: 'mousemove|click',
      alwaysShowContent: true,
      backgroundColor: 'rgba(15, 23, 42, 0.88)',
      borderColor: 'rgba(148, 163, 184, 0.24)',
      borderWidth: 1,
      textStyle: { color: '#e2e8f0' },
      axisPointer: { type: 'cross', snap: true, crossStyle: { color: 'rgba(148, 163, 184, 0.45)' } },
      valueFormatter: (value: unknown) => {
        const num = Number(value)
        return Number.isFinite(num) ? num.toFixed(4) : '-'
      },
      position: (point, _params, _dom, _rect, size) => {
        const [x, y] = point as number[]
        const [boxWidth, boxHeight] = size.contentSize as number[]
        const [viewWidth, viewHeight] = size.viewSize as number[]
        return [
          clamp(x + 18, 12, Math.max(12, viewWidth - boxWidth - 12)),
          clamp(y - boxHeight - 18, 12, Math.max(12, viewHeight - boxHeight - 12)),
        ]
      },
    },
    grid: { left: 56, right: 24, top: (hasBenchmark || hasExcess) ? 56 : 28, bottom: props.showDataZoom ? 48 : 22 },
    xAxis: {
      type: 'category',
      data: chartData.value.dates,
      boundaryGap: false,
      axisLabel: { color: '#8494a8', rotate: 28 },
      axisLine: { lineStyle: { color: '#d9e2ec' } },
    },
    yAxis: {
      type: 'value' as const,
      ...(buildYAxisOption(rangeValue.value) as Record<string, unknown>),
      axisLabel: { color: '#8494a8', formatter: (value: number) => Number(value).toFixed(2) },
      splitLine: { lineStyle: { color: '#edf2f8' } },
    },
    dataZoom: props.showDataZoom
      ? [
          { id: 'detail-zoom-inside', type: 'inside' },
          {
            id: 'detail-zoom-slider',
            type: 'slider',
            height: 12,
            bottom: 14,
            borderColor: '#d9e2ec',
            fillerColor: 'rgba(37, 99, 235, 0.14)',
            backgroundColor: 'rgba(217, 226, 236, 0.28)',
            textStyle: { color: '#8494a8' },
          },
        ]
      : undefined,
    series,
  }
}

function normalizeTimingRegions(data: NetValuePayload | null, dates: string[]): TimingRegion[] {
  const rawRegions = data?.timing?.regions
  if (!Array.isArray(rawRegions) || !dates.length) return []
  const dateOrder = new Map(dates.map((date, index) => [date, index]))
  return rawRegions.reduce<TimingRegion[]>((regions, rawRegion) => {
    const start = String(rawRegion?.start || '')
    const end = String(rawRegion?.end || '')
    const startIndex = dateOrder.get(start)
    const endIndex = dateOrder.get(end)
    if (startIndex === undefined || endIndex === undefined || endIndex < startIndex) {
      return regions
    }
    if (typeof rawRegion?.time_ok !== 'boolean') {
      return regions
    }
    regions.push({
      start,
      end,
      time_ok: rawRegion.time_ok,
      label: String(rawRegion.label || (rawRegion.time_ok ? '允许开仓' : '禁止开仓')),
    })
    return regions
  }, [])
}

function buildTimingMarkAreaData(regions: TimingRegion[], dates: string[]) {
  const dateOrder = new Map(dates.map((date, index) => [date, index]))
  return regions.map(region => {
    const endIndex = dateOrder.get(region.end) ?? dates.length - 1
    const endBoundary = dates[Math.min(endIndex + 1, dates.length - 1)] || region.end
    return [
      {
        name: region.label || (region.time_ok ? '允许开仓' : '禁止开仓'),
        xAxis: region.start,
        itemStyle: {
          color: region.time_ok ? 'rgba(22, 163, 74, 0.08)' : 'rgba(220, 38, 38, 0.09)',
        },
      },
      { xAxis: endBoundary },
    ]
  })
}

function buildYAxisOption(value: 'all' | 10 | 60) {
  const fixed = resolveFixedAxisRange(chartData.value.values, value)
  if (fixed) {
    return {
      min: fixed.min,
      max: fixed.max,
    }
  }
  return {
    min: (axis: { min: number }) => Math.min(0.8, Number(axis.min || 0.8)),
    max: null,
  }
}

function renderChart() {
  if (!chartRef.value || !hasChartData.value) {
    disposeChart()
    clearSelection()
    return
  }

  const instance = chart ?? init(chartRef.value)
  chart = instance
  instance.setOption(buildOption(), true)
  attachSelectionHandlers()
  applyRange(rangeValue.value)

  const preferredIndex = props.focusDate ? chartData.value.dates.indexOf(props.focusDate) : -1
  syncFocusToIndex(preferredIndex >= 0 ? preferredIndex : chartData.value.dates.length - 1)
}

function syncFocusToIndex(index: number) {
  if (!chart || !chartData.value.dates.length) return
  const safeIndex = clamp(index, 0, chartData.value.dates.length - 1)
  lastFocusedIndex = safeIndex
  chart.dispatchAction({
    type: 'showTip',
    seriesIndex: 0,
    dataIndex: safeIndex,
  })
}

function applyRange(value: 'all' | 10 | 60) {
  rangeValue.value = normalizeRangeValue(value)
  if (!chart || !chartData.value.dates.length) return

  const range = resolveRangeIndices(chartData.value.dates, rangeValue.value)
  if (!range) return

  chart.setOption({
    yAxis: buildYAxisOption(rangeValue.value),
    dataZoom: props.showDataZoom
      ? [
          { id: 'detail-zoom-inside', startValue: chartData.value.dates[range.startIndex], endValue: chartData.value.dates[range.endIndex] },
          { id: 'detail-zoom-slider', startValue: chartData.value.dates[range.startIndex], endValue: chartData.value.dates[range.endIndex] },
        ]
      : [],
  })
  clearSelection()
  syncFocusToIndex(lastFocusedIndex >= 0 ? lastFocusedIndex : chartData.value.dates.length - 1)
}

function clearSelection() {
  activeSelection = null
  dragState = null
  isBandVisible.value = false
  isSelectionBoxVisible.value = false
  selectionBoxPayload.value = null
  if (chart) {
    chart.setOption({
      series: [{ id: 'net-value-series', markArea: { data: [] } }],
    })
  }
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
  const step = selection.endIndex > selection.startIndex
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

function applySelection(selection: SelectionState) {
  const metrics = computeSliceMetrics(chartData.value.values, selection.startIndex, selection.endIndex)
  const pixels = selectionPixels(selection)
  if (!metrics || !pixels || !chartWrapRef.value) return

  activeSelection = selection
  chart?.setOption({
    series: [{
      id: 'net-value-series',
      markArea: {
        silent: true,
        itemStyle: { color: 'rgba(37, 99, 235, 0.10)' },
        data: [[
          { xAxis: chartData.value.dates[selection.startIndex], yAxis: selection.yMax },
          { xAxis: chartData.value.dates[selection.endIndex], yAxis: selection.yMin },
        ]],
      },
    }],
  })
  syncSelectionOverlay(selection)
  selectionBoxPayload.value = {
    dateRange: `${chartData.value.dates[selection.startIndex]} ~ ${chartData.value.dates[selection.endIndex]}`,
    valueRange: `${selection.yMin.toFixed(4)} ~ ${selection.yMax.toFixed(4)}`,
    returnRate: metrics.returnRate,
    maxDrawdown: metrics.maxDrawdown,
  }
  const wrap = chartWrapRef.value
  const margin = 12
  const boxLeft = clamp(pixels.right + 16, margin, Math.max(margin, wrap.clientWidth - 260))
  const boxTop = clamp(pixels.top - 16, margin, Math.max(margin, wrap.clientHeight - 132))
  selectionBoxStyle.value = {
    left: `${boxLeft}px`,
    top: `${boxTop}px`,
  }
  isSelectionBoxVisible.value = true
  syncFocusToIndex(selection.endIndex)
  emitFocusDate(selection.endIndex)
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

function syncFocusToPixel(x: number) {
  if (!chart || !chartWrapRef.value || !chartData.value.dates.length) return
  const safeX = clamp(x, 0, chartWrapRef.value.clientWidth)
  const rawIndex = chart.convertFromPixel({ xAxisIndex: 0 }, safeX)
  const resolvedIndex = resolveDataIndex(rawIndex)
  const focusIndex = resolvedIndex >= 0 ? resolvedIndex : (lastFocusedIndex >= 0 ? lastFocusedIndex : chartData.value.dates.length - 1)
  lastFocusedIndex = focusIndex
  chart.dispatchAction({
    type: 'showTip',
    seriesIndex: 0,
    dataIndex: focusIndex,
  })
  emitFocusDate(focusIndex)
}

function attachSelectionHandlers() {
  if (!chart) return
  const zr = chart.getZr()
  zr.off('mousedown')
  zr.off('mousemove')
  zr.off('mouseup')
  zr.off('globalout')

  zr.on('mousedown', event => {
    const pointerEvent = event.event as MouseEvent | undefined
    if (pointerEvent && typeof pointerEvent.button === 'number' && pointerEvent.button !== 0) return
    if (!chart?.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) return
    if (activeSelection) {
      clearSelection()
      syncFocusToPixel(event.offsetX)
      return
    }
    dragState = {
      startX: event.offsetX,
      startY: event.offsetY,
      currentX: event.offsetX,
      currentY: event.offsetY,
    }
    syncFocusToPixel(event.offsetX)
    updateSelectionBand(event.offsetX, event.offsetY, event.offsetX, event.offsetY)
  })

  zr.on('mousemove', event => {
    if (chart?.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) {
      syncFocusToPixel(event.offsetX)
    }
    if (!dragState) return
    dragState.currentX = event.offsetX
    dragState.currentY = event.offsetY
    updateSelectionBand(dragState.startX, dragState.startY, dragState.currentX, dragState.currentY)
  })

  zr.on('mouseup', () => {
    if (!chart || !dragState) return
    const moved = Math.max(
      Math.abs(dragState.currentX - dragState.startX),
      Math.abs(dragState.currentY - dragState.startY),
    )
    if (moved < 6) {
      dragState = null
      isBandVisible.value = false
      return
    }

    const leftPixel = Math.min(dragState.startX, dragState.currentX)
    const rightPixel = Math.max(dragState.startX, dragState.currentX)
    const topPixel = Math.min(dragState.startY, dragState.currentY)
    const bottomPixel = Math.max(dragState.startY, dragState.currentY)
    let startIndex = resolveDataIndex(chart.convertFromPixel({ xAxisIndex: 0 }, leftPixel))
    let endIndex = resolveDataIndex(chart.convertFromPixel({ xAxisIndex: 0 }, rightPixel))
    dragState = null

    if (startIndex < 0 || endIndex < 0) return
    startIndex = clamp(startIndex, 0, chartData.value.dates.length - 1)
    endIndex = clamp(endIndex, 0, chartData.value.dates.length - 1)
    if (endIndex <= startIndex) return

    const yTopRaw = Number(chart.convertFromPixel({ yAxisIndex: 0 }, topPixel))
    const yBottomRaw = Number(chart.convertFromPixel({ yAxisIndex: 0 }, bottomPixel))
    if (!Number.isFinite(yTopRaw) || !Number.isFinite(yBottomRaw)) return

    applySelection({
      startIndex,
      endIndex,
      yMin: Math.min(yTopRaw, yBottomRaw),
      yMax: Math.max(yTopRaw, yBottomRaw),
    })
  })

  zr.on('globalout', () => {
    if (!chartData.value.dates.length) return
    const fallbackIndex = lastFocusedIndex >= 0 ? lastFocusedIndex : chartData.value.dates.length - 1
    syncFocusToIndex(fallbackIndex)
  })
}
</script>

<template>
  <section class="panel">
    <header class="panel-head">
      <div>
        <h2 class="panel-title">{{ props.title }}</h2>
        <p v-if="displayChartNote" class="panel-note">{{ displayChartNote }}</p>
      </div>
      <div v-if="props.showControls" class="detail-toolbar">
        <div class="range-chip-group">
          <button class="toolbar-btn" type="button" :class="{ active: rangeValue === 10 }" @click="applyRange(10)">近10日</button>
          <button class="toolbar-btn" type="button" :class="{ active: rangeValue === 60 }" @click="applyRange(60)">近60日</button>
          <button class="toolbar-btn" type="button" :class="{ active: rangeValue === 'all' }" @click="applyRange('all')">全区间</button>
        </div>
        <button class="secondary-btn" type="button" :disabled="!selectionBoxPayload" @click="clearSelection">取消框选</button>
      </div>
    </header>

    <div v-if="!hasChartData" class="empty-state detail-chart-empty">暂无回测数据</div>
    <div v-else ref="chartWrapRef" class="detail-chart-wrap">
      <div ref="chartRef" class="detail-chart"></div>
      <div v-if="isBandVisible" class="detail-selection-band" :style="selectionBandStyle"></div>
      <div v-if="isSelectionBoxVisible && selectionBoxPayload" class="detail-selection-box" :style="selectionBoxStyle">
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
  </section>
</template>
