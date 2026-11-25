import type { EChartsOption, SeriesOption } from '../lib/echarts'
import {
  normalizeIndexRange,
  resolveFixedAxisRange,
  type ChartRangeValue,
  type RangeIndices as IndexRange,
} from '../utils/chart'

export type ChartVariant = 'default' | 'workbench'

export function netValuePalette(variant: ChartVariant, dark: boolean) {
  const workbench = variant === 'workbench'
  return {
    strategy: dark ? '#78b4df' : '#377fae',
    strategyArea: dark ? 'rgba(120, 180, 223, 0.12)' : 'rgba(55, 127, 174, 0.08)',
    benchmark: dark ? '#b4c4d4' : '#9aabc0',
    excess: workbench ? (dark ? '#8099ae' : '#60778c') : '#0f766e',
    drawdown: workbench ? (dark ? '#59bea6' : '#208575') : '#0f766e',
    drawdownArea: workbench
      ? dark
        ? 'rgba(89, 190, 166, 0.16)'
        : 'rgba(32, 133, 117, 0.10)'
      : 'rgba(15, 118, 110, 0.16)',
  }
}

export interface NetValuePlot {
  data: { dates: string[]; values: number[]; benchmarkValues: number[]; excessValues: number[]; benchmarkLabel: string }
  variant: ChartVariant
  dark: boolean
  logScale: boolean
  rangeValue: ChartRangeValue
  benchmarkVisible: boolean
  excessVisible: boolean
  drawdownValues: number[]
  palette: ReturnType<typeof netValuePalette>
}

interface ChartLayout {
  editorial: boolean
  fullscreen: boolean
  showControls: boolean
  showDataZoom: boolean
  selecting: boolean
  fullscreenPlotTop: number
  analysisOffset: number
  ariaLabel: string
}

interface AxisScale {
  min: number
  max: number
  interval: number
}

function buildNiceStep(rawStep: number): number {
  if (!Number.isFinite(rawStep) || rawStep <= 0) return 0.01
  const exponent = Math.floor(Math.log10(rawStep))
  const magnitude = 10 ** exponent
  const fraction = rawStep / magnitude
  const niceFraction = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10
  return niceFraction * magnitude
}

function roundAxisValue(value: number): number {
  return Number(value.toPrecision(12))
}

function buildWorkbenchValueScale(plot: NetValuePlot, range: IndexRange | null): AxisScale {
  const visibleRange = normalizeIndexRange(range, plot.data.dates.length)
  const seriesValues = [
    plot.data.values,
    ...(plot.benchmarkVisible ? [plot.data.benchmarkValues] : []),
    ...(plot.excessVisible ? [plot.data.excessValues] : []),
  ]
  let minimum = 1
  let maximum = 1
  for (const values of seriesValues) {
    for (let index = visibleRange.startIndex; index <= visibleRange.endIndex; index += 1) {
      const value = Number(values[index])
      if (!Number.isFinite(value)) continue
      minimum = Math.min(minimum, value)
      maximum = Math.max(maximum, value)
    }
  }

  const rawSpan = maximum - minimum
  const span = rawSpan > 0 ? rawSpan : 0.1
  const padding = Math.max(span * 0.08, 0.005)
  const paddedMinimum = minimum - padding
  const paddedMaximum = maximum + padding
  const interval = buildNiceStep((paddedMaximum - paddedMinimum) / 5)
  const axisMinimum = 1 + Math.floor((paddedMinimum - 1) / interval) * interval
  const axisMaximum = 1 + Math.ceil((paddedMaximum - 1) / interval) * interval

  return {
    min: roundAxisValue(axisMinimum),
    max: roundAxisValue(Math.max(axisMinimum + interval, axisMaximum)),
    interval: roundAxisValue(interval),
  }
}

function buildDrawdownScale(plot: NetValuePlot, range: IndexRange | null): AxisScale {
  const visibleRange = normalizeIndexRange(range, plot.data.dates.length)
  let maximumDrawdown = 0
  for (let index = visibleRange.startIndex; index <= visibleRange.endIndex; index += 1) {
    const value = Number(plot.drawdownValues[index])
    if (!Number.isFinite(value)) continue
    maximumDrawdown = Math.max(maximumDrawdown, Math.abs(Math.min(0, value)))
  }
  const paddedDrawdown = Math.max(maximumDrawdown * 1.08, 0.02)
  const interval = buildNiceStep(paddedDrawdown / 2.5)
  const minimum = -Math.max(interval * 2, Math.ceil(paddedDrawdown / interval) * interval)
  return {
    min: roundAxisValue(minimum),
    max: 0,
    interval: roundAxisValue(interval),
  }
}

function buildYAxisOption(plot: NetValuePlot, range: IndexRange | null = null) {
  if (plot.variant === 'workbench') return buildWorkbenchValueScale(plot, range)
  const fixed = resolveFixedAxisRange(plot.data.values, plot.rangeValue)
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

export function buildChartYAxis(plot: NetValuePlot, range: IndexRange | null = null) {
  const isDark = plot.dark
  const gridColor = isDark ? 'rgba(255, 255, 255, 0.08)' : '#edf2f8'
  const textColor = isDark ? '#94a3b8' : '#8494a8'
  const badgeBg = isDark ? 'rgba(20, 25, 35, 0.9)' : 'rgba(255, 255, 255, 0.9)'

  const primaryAxis = {
    type: plot.logScale ? ('log' as const) : ('value' as const),
    gridIndex: 0,
    ...(buildYAxisOption(plot, range) as Record<string, unknown>),
    axisPointer: plot.variant === 'workbench' ? { label: { show: false } } : undefined,
    axisLabel: {
      color: textColor,
      formatter: (value: number) => Number(value).toFixed(2),
    },
    splitLine: { lineStyle: { color: gridColor } },
  }
  if (plot.variant !== 'workbench') return primaryAxis

  return [
    primaryAxis,
    {
      type: 'value' as const,
      gridIndex: 1,
      ...buildDrawdownScale(plot, range),
      name: '回撤',
      nameLocation: 'end' as const,
      nameRotate: 0,
      nameGap: -14,
      nameTextStyle: {
        color: textColor,
        fontSize: 9,
        align: 'left' as const,
        backgroundColor: badgeBg,
        borderRadius: 2,
        padding: [1, 3],
      },
      axisLabel: {
        color: textColor,
        fontSize: 9,
        formatter: (value: number) => `${Math.round(Number(value) * 100)}%`,
      },
      axisTick: { show: false },
      axisLine: { show: false },
      splitLine: { lineStyle: { color: gridColor, type: 'dashed' as const } },
    },
  ]
}

function visibleSeries(plot: NetValuePlot) {
  const hasBenchmark = plot.benchmarkVisible && plot.data.benchmarkValues.length === plot.data.dates.length
  const hasExcess = plot.excessVisible && plot.data.excessValues.length === plot.data.dates.length
  const isWorkbench = plot.variant === 'workbench'
  const benchmarkSeriesName = isWorkbench
    ? plot.data.benchmarkLabel.replace(/\s+\d{6}\.(?:SZ|SH)$/i, '')
    : plot.data.benchmarkLabel
  return { hasBenchmark, hasExcess, isWorkbench, benchmarkSeriesName }
}

export function buildPlotLayout(
  plot: NetValuePlot,
  layout: ChartLayout,
): Pick<EChartsOption, 'aria' | 'legend' | 'grid' | 'dataZoom'> {
  const { hasBenchmark, hasExcess, isWorkbench, benchmarkSeriesName } = visibleSeries(plot)
  const legendData = [
    '策略净值',
    ...(hasBenchmark ? [benchmarkSeriesName] : []),
    ...(hasExcess ? ['超额曲线'] : []),
    ...(isWorkbench ? ['回撤'] : []),
  ]
  const zoomAxisIndex = isWorkbench ? [0, 1] : 0
  return {
    aria: { enabled: true, decal: { show: false }, label: { description: layout.ariaLabel } },
    legend:
      !layout.editorial && legendData.length > 1
        ? {
            type: 'scroll',
            data: legendData,
            top: layout.fullscreen && layout.showControls ? 88 : 2,
            left: 56,
            right: 36,
            itemWidth: 18,
            itemHeight: 2,
            textStyle: { color: '#60778c', fontSize: 12 },
          }
        : undefined,
    grid: isWorkbench
      ? [
          {
            left: 56,
            right: 36,
            top: layout.fullscreen && layout.showControls ? layout.fullscreenPlotTop : layout.editorial ? 24 : 36,
            bottom: (layout.showDataZoom ? 104 : 68) + layout.analysisOffset,
          },
          {
            left: 56,
            right: 36,
            height: 36,
            bottom: (layout.showDataZoom ? 54 : 22) + layout.analysisOffset,
          },
        ]
      : {
          left: 56,
          right: 24,
          top:
            layout.fullscreen && layout.showControls ? layout.fullscreenPlotTop : hasBenchmark || hasExcess ? 56 : 28,
          bottom: (layout.showDataZoom ? 48 : 22) + layout.analysisOffset,
        },
    dataZoom: layout.showDataZoom
      ? [
          {
            id: 'detail-zoom-inside',
            type: 'inside',
            xAxisIndex: zoomAxisIndex,
            ...(layout.editorial
              ? { disabled: layout.selecting, zoomOnMouseWheel: 'ctrl', moveOnMouseMove: false }
              : {}),
          },
          {
            id: 'detail-zoom-slider',
            type: 'slider',
            xAxisIndex: zoomAxisIndex,
            height: 12,
            bottom: (isWorkbench ? 16 : 14) + layout.analysisOffset,
            showDetail: false,
            borderColor: '#dce5ee',
            fillerColor: 'rgba(37, 99, 235, 0.14)',
            backgroundColor: 'rgba(220, 229, 238, 0.28)',
            textStyle: { color: '#718599' },
          },
        ]
      : undefined,
  }
}

export function buildNetValueChartOption(
  plot: NetValuePlot,
  range: IndexRange | null,
  layout: ReturnType<typeof buildPlotLayout>,
  tooltip: EChartsOption['tooltip'],
): EChartsOption {
  const { hasBenchmark, hasExcess, isWorkbench, benchmarkSeriesName } = visibleSeries(plot)
  const palette = plot.palette
  const series: SeriesOption[] = [
    {
      id: 'net-value-series',
      name: '策略净值',
      type: 'line',
      data: plot.data.values,
      showSymbol: false,
      lineStyle: { width: 2, color: palette.strategy },
      itemStyle: { color: palette.strategy },
      areaStyle: { color: palette.strategyArea },
      markLine: {
        silent: true,
        symbol: 'none',
        lineStyle: { color: 'rgba(132, 148, 168, 0.5)', type: 'dashed' },
        label: { color: '#718599', formatter: '1.00' },
        data: [{ yAxis: 1 }],
      },
    },
  ]
  if (hasBenchmark) {
    series.push({
      id: 'benchmark-series',
      name: benchmarkSeriesName,
      type: 'line',
      data: plot.data.benchmarkValues,
      showSymbol: false,
      lineStyle: { width: 1.7, color: palette.benchmark },
      itemStyle: { color: palette.benchmark },
    })
  }
  if (hasExcess) {
    series.push({
      id: 'excess-series',
      name: '超额曲线',
      type: 'line',
      data: plot.data.excessValues,
      showSymbol: false,
      lineStyle: { width: 1.9, color: palette.excess },
      itemStyle: { color: palette.excess },
    })
  }
  if (isWorkbench) {
    series.push({
      id: 'drawdown-risk-series',
      name: '回撤',
      type: 'line',
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: plot.drawdownValues,
      showSymbol: false,
      lineStyle: { width: 1.35, color: palette.drawdown },
      itemStyle: { color: palette.drawdown },
      areaStyle: { color: palette.drawdownArea },
      z: 2,
    })
  }

  const primaryXAxis = {
    type: 'category' as const,
    gridIndex: 0,
    data: plot.data.dates,
    boundaryGap: false,
    axisLabel: {
      show: !isWorkbench,
      color: '#718599',
      rotate: isWorkbench ? 0 : 28,
      hideOverlap: true,
    },
    axisTick: { show: !isWorkbench },
    axisLine: { lineStyle: { color: '#dce5ee' } },
  }
  const workbenchTimeAxis = {
    type: 'category' as const,
    gridIndex: 1,
    data: plot.data.dates,
    boundaryGap: false,
    axisLabel: {
      color: '#718599',
      fontSize: 10,
      width: 64,
      overflow: 'truncate' as const,
      hideOverlap: true,
      showMinLabel: true,
      showMaxLabel: true,
    },
    axisTick: { show: false },
    axisLine: { lineStyle: { color: '#dce5ee' } },
  }
  return {
    ...layout,
    animation: false,
    axisPointer: isWorkbench ? { link: [{ xAxisIndex: [0, 1] }] } : undefined,
    tooltip,
    xAxis: isWorkbench ? [primaryXAxis, workbenchTimeAxis] : primaryXAxis,
    yAxis: buildChartYAxis(plot, range),
    series,
  }
}
