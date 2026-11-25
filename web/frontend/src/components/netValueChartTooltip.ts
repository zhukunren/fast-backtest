import type { EChartsOption } from '../lib/echarts'
import { clamp, formatDrawdown } from '../utils/chart'
import { chartDateKey, formatDailyReturn, formatHoldingPnl, type ChartHoldingStock } from '../utils/chartDayDetails'
import type { NetValuePlot } from './netValueChartOptions'

interface DayHoldings {
  stocks: ChartHoldingStock[]
  message: string
}

function tooltipPalette(dark: boolean) {
  return dark
    ? {
        backgroundColor: 'rgba(25, 41, 55, 0.96)',
        borderColor: 'rgba(148, 163, 184, 0.36)',
        textColor: '#e6f0f7',
        shadow: '0 8px 24px rgba(0, 0, 0, 0.28)',
      }
    : {
        backgroundColor: '#ffffff',
        borderColor: '#c8d9e5',
        textColor: '#24415c',
        shadow: '0 8px 24px rgba(35, 74, 103, 0.14)',
      }
}

function escapeTooltipText(value: unknown): string {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function resolveTooltipDataIndex(rawParams: unknown, length: number, fallbackIndex: number): number {
  const params = Array.isArray(rawParams) ? rawParams : [rawParams]
  for (const param of params) {
    if (!param || typeof param !== 'object') continue
    const dataIndex = Number((param as { dataIndex?: unknown }).dataIndex)
    if (Number.isFinite(dataIndex)) {
      return clamp(Math.round(dataIndex), 0, Math.max(0, length - 1))
    }
  }
  return clamp(fallbackIndex, 0, Math.max(0, length - 1))
}

function resolveTooltipSeriesNames(rawParams: unknown): Set<string> | null {
  const params = Array.isArray(rawParams) ? rawParams : [rawParams]
  const names = params
    .map((param) => {
      if (!param || typeof param !== 'object') return null
      const seriesName = (param as { seriesName?: unknown }).seriesName
      return typeof seriesName === 'string' && seriesName ? seriesName : null
    })
    .filter((name): name is string => name != null)
  return names.length ? new Set(names) : null
}

export function formatNetValueTooltip(
  rawParams: unknown,
  plot: NetValuePlot,
  fallbackIndex: number,
  dailyReturns: ReadonlyMap<string, number | null>,
  holdingsFor?: (date: string) => DayHoldings,
): string {
  const index = resolveTooltipDataIndex(rawParams, plot.data.dates.length, fallbackIndex)
  const visibleSeriesNames = resolveTooltipSeriesNames(rawParams)
  const palette = plot.palette
  const rows = [
    {
      label: '策略净值',
      value: plot.data.values[index],
      color: palette.strategy,
      formatter: (value: number) => value.toFixed(4),
    },
    ...(plot.data.benchmarkValues.length
      ? [
          {
            label: plot.data.benchmarkLabel.replace(/\s+\d{6}\.(?:SZ|SH)$/i, ''),
            value: plot.data.benchmarkValues[index],
            color: palette.benchmark,
            formatter: (value: number) => value.toFixed(4),
          },
        ]
      : []),
    ...(plot.data.excessValues.length
      ? [
          {
            label: '超额曲线',
            value: plot.data.excessValues[index],
            color: palette.excess,
            formatter: (value: number) => value.toFixed(4),
          },
        ]
      : []),
    {
      label: '回撤',
      value: plot.drawdownValues[index],
      color: palette.drawdown,
      formatter: (value: number) => formatDrawdown(value),
    },
  ].filter(
    (row) => Number.isFinite(Number(row.value)) && (visibleSeriesNames == null || visibleSeriesNames.has(row.label)),
  )

  return [
    `<div style="margin-bottom:6px;font-weight:700">${escapeTooltipText(plot.data.dates[index])}</div>`,
    ...rows.map(
      (row) =>
        `<div style="display:flex;min-width:190px;align-items:center;justify-content:space-between;gap:16px">` +
        `<span><i style="display:inline-block;width:8px;height:8px;margin-right:7px;border-radius:50%;background:${row.color}"></i>${escapeTooltipText(row.label)}</span>` +
        `<strong>${escapeTooltipText(row.formatter(Number(row.value)))}</strong>` +
        '</div>',
    ),
    `<div style="display:flex;justify-content:space-between;gap:16px;margin-top:4px"><span>当日涨跌</span><strong>${formatDailyReturn(dailyReturns.get(chartDateKey(plot.data.dates[index]!)))}</strong></div>`,
    ...(holdingsFor ? [formatHoldingsTooltip(holdingsFor(plot.data.dates[index]!), plot.dark)] : []),
  ].join('')
}

function formatHoldingsTooltip(holdings: DayHoldings, dark: boolean): string {
  return (
    `<div style="margin-top:8px;padding-top:6px;border-top:1px solid ${tooltipPalette(dark).borderColor}">` +
    `<div style="margin-bottom:4px">当日持仓 · ${escapeTooltipText(holdings.message)}</div>` +
    (holdings.stocks.length
      ? '<div style="font-size:12px;opacity:.85;margin-bottom:6px">浮动盈亏（元 / 比例）</div>'
      : '') +
    holdings.stocks
      .map(
        (stock) =>
          `<div data-holding-code="${escapeTooltipText(stock.code)}" style="margin-top:6px;overflow-wrap:anywhere">` +
          `<div>${escapeTooltipText(stock.name || stock.code)}${stock.name && stock.code ? ` <span style="opacity:.8">${escapeTooltipText(stock.code)}</span>` : ''}</div>` +
          `<div style="font-variant-numeric:tabular-nums;color:${holdingPnlColor(stock.unrealizedPnl ?? stock.unrealizedPnlPct, dark)}">${formatHoldingPnl(stock.unrealizedPnl)} 元 <span style="margin-left:8px">${formatDailyReturn(stock.unrealizedPnlPct)}</span></div>` +
          '</div>',
      )
      .join('') +
    '</div>'
  )
}

function holdingPnlColor(value: number | null, dark: boolean): string {
  if (value === null || value === 0) return tooltipPalette(dark).textColor
  return value > 0 ? (dark ? '#ff858c' : '#be414a') : dark ? '#52c9a9' : '#208575'
}

export function buildNetValueTooltip(
  dark: boolean,
  formatter: ((params: unknown) => string) | undefined,
  viewport: () => { chartTop: number; bottomReserve: number },
): NonNullable<EChartsOption['tooltip']> {
  const palette = tooltipPalette(dark)
  return {
    trigger: 'axis',
    triggerOn: 'none',
    alwaysShowContent: false,
    backgroundColor: palette.backgroundColor,
    borderColor: palette.borderColor,
    borderWidth: 1,
    textStyle: { color: palette.textColor },
    extraCssText: `border-radius: 4px; box-shadow: ${palette.shadow}; max-width:min(320px,calc(100vw - 32px)); max-height:min(360px,70vh); overflow-y:auto; white-space:normal;`,
    enterable: true,
    className: 'net-value-point-tooltip',
    axisPointer: { type: 'none' },
    formatter,
    valueFormatter: (value: unknown) => {
      const num = Number(value)
      if (!Number.isFinite(num)) return '-'
      return num.toFixed(4)
    },
    position: (point, _params, dom, _rect, size) => {
      const [x, y] = point as number[]
      const [boxWidth, boxHeight] = size.contentSize as number[]
      const [viewWidth, viewHeight] = size.viewSize as number[]
      const { chartTop, bottomReserve } = viewport()
      const visibleBottom = Math.min(viewHeight - 12, window.innerHeight - chartTop - bottomReserve - 12)
      const maxHeight = Math.max(80, Math.min(360, visibleBottom - 12))
      if (dom instanceof HTMLElement) {
        dom.style.maxHeight = `${maxHeight}px`
        dom.style.boxSizing = 'border-box'
        dom.style.overscrollBehavior = 'contain'
      }
      const height = Math.min(boxHeight, maxHeight)
      return [
        clamp(x + 18, 12, Math.max(12, viewWidth - boxWidth - 12)),
        clamp(y - height - 18, 12, Math.max(12, visibleBottom - height)),
      ]
    },
  }
}
