import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { NetValuePayload } from '../types/library'
import NetValueChartPanel from './NetValueChartPanel.vue'
import { buildDailyReturns } from '../utils/chartDayDetails'

const chartApi = vi.hoisted(() => ({
  init: vi.fn(),
}))

vi.mock('../lib/echarts', () => ({ init: chartApi.init }))

type EventHandler = (event: Record<string, unknown>) => void

function createChart(dates: string[]) {
  const chartHandlers = new Map<string, EventHandler>()
  const zrHandlers = new Map<string, EventHandler>()
  const zr = {
    on: vi.fn((name: string, handler: EventHandler) => zrHandlers.set(name, handler)),
    off: vi.fn((name: string) => zrHandlers.delete(name)),
  }
  const chart = {
    setOption: vi.fn(),
    dispatchAction: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
    getZr: vi.fn(() => zr),
    on: vi.fn((name: string, handler: EventHandler) => chartHandlers.set(name, handler)),
    off: vi.fn((name: string) => chartHandlers.delete(name)),
    containPixel: vi.fn(() => true),
    convertFromPixel: vi.fn((finder: Record<string, unknown>, value: number) => {
      if ('xAxisIndex' in finder) return Math.round(value / 100)
      return 1.3 - value / 1000
    }),
    convertToPixel: vi.fn((finder: Record<string, unknown>, value: string | number) => {
      if ('xAxisIndex' in finder) return Math.max(0, dates.indexOf(String(value))) * 100
      return (1.3 - Number(value)) * 1000
    }),
  }
  return { chart, chartHandlers, zrHandlers, zr }
}

const dates = Array.from({ length: 70 }, (_, index) => {
  const date = new Date(2025, 0, 1 + index)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
})

const values = dates.map((_, index) => {
  if (index === 25) return 1.01
  if (index === 45) return 1.04
  return 1 + index * 0.002
})

const payload: NetValuePayload = {
  dates,
  net_value: values,
  benchmark_net_value: dates.map((_, index) => 1 + index * 0.001),
  excess_net_value: dates.map((_, index) => 1 + index * 0.0008),
  benchmark_label: '创业板指 399006.SZ',
}

type NetValueOption = {
  legend?: { data: string[] }
  tooltip: {
    triggerOn: string
    backgroundColor: string
    borderColor: string
    textStyle: { color: string }
    extraCssText: string
    formatter?: (params: unknown) => string
    valueFormatter: (value: unknown) => string
    position: (
      point: number[],
      params: unknown,
      dom: unknown,
      rect: unknown,
      size: { contentSize: number[]; viewSize: number[] },
    ) => number[]
  }
  xAxis: Record<string, unknown> | Array<Record<string, unknown>>
  yAxis: Record<string, unknown> | Array<Record<string, unknown>>
  dataZoom?: Array<Record<string, unknown>>
  series: Array<Record<string, unknown>>
}

function fullOption(chart: ReturnType<typeof createChart>['chart']): NetValueOption {
  const call = chart.setOption.mock.calls.find(
    ([option]) => option && typeof option === 'object' && 'animation' in option && Array.isArray(option.series),
  )
  if (!call) throw new Error('full chart option was not rendered')
  return call[0] as NetValueOption
}

function setChartDimensions(wrapper: ReturnType<typeof mount>) {
  const wrap = wrapper.get('.detail-chart-wrap').element
  Object.defineProperty(wrap, 'clientWidth', { configurable: true, value: 800 })
  Object.defineProperty(wrap, 'clientHeight', { configurable: true, value: 500 })
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('NetValueChartPanel', () => {
  it('shows daily return and exact-day stocks, including flat and missing dates, with safe tooltip text', async () => {
    const chartDates = ['2025-01-03', '2025-01-06', '2025-01-07']
    const mock = createChart(chartDates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: {
        data: { dates: chartDates, net_value: [1.1, 0.99, 1.02] },
        focusDate: chartDates[0],
        variant: 'workbench',
        presentation: 'editorial',
        showHoldings: true,
        holdingsLoaded: true,
        dailyReturns: buildDailyReturns({ dates: ['2025-01-02', ...chartDates], net_value: [1, 1.1, 0.99, 1.02] }, 1),
        holdings: {
          dates: chartDates.slice(0, 2),
          summary_by_date: {},
          holdings_by_date: {
            '20250103': [
              {
                code: '000001.SZ',
                name: '<img src=x onerror=alert(1)>',
                shares: 100,
                cost_value: 1000,
                unrealized_pnl: 100,
              },
              {
                code: '000001.SZ',
                name: '<img src=x onerror=alert(1)>',
                shares: 200,
                cost_value: 3000,
                unrealized_pnl: -60,
              },
            ],
          },
        },
      },
    })
    await flushPromises()
    const formatter = fullOption(mock.chart).tooltip.formatter!
    const first = formatter([{ dataIndex: 0 }])
    expect(first).toContain('当日涨跌')
    expect(first).toContain('+10.00%')
    expect(first).toContain('当日持仓 · 1 只')
    expect(first).toContain('浮动盈亏（元 / 比例）')
    expect(first).toContain('+40.00 元')
    expect(first).toContain('+1.00%')
    expect(first.match(/data-holding-code="000001.SZ"/g)).toHaveLength(1)
    expect(first).toContain('&lt;img')
    expect(first).not.toContain('<img')
    const flat = formatter([{ dataIndex: 1 }])
    expect(flat).toContain('-10.00%')
    expect(flat).toContain('空仓')
    expect(flat).not.toContain('000001.SZ')
    expect(formatter([{ dataIndex: 2 }])).toContain('当日持仓数据未提供')
    wrapper.unmount()
  })

  it('refreshes the current hover when holdings arrive without changing the pinned date or chart window', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: '', variant: 'workbench', presentation: 'editorial', showHoldings: true },
    })
    await flushPromises()
    setChartDimensions(wrapper)
    expect(wrapper.emitted('requestHoldings')).toBeUndefined()
    mock.zrHandlers.get('mousemove')!({ offsetX: 500, offsetY: 100 })
    await wrapper.vm.$nextTick()
    expect(wrapper.emitted('requestHoldings')).toEqual([[false]])
    const formatter = fullOption(mock.chart).tooltip.formatter!
    await wrapper.setProps({ holdingsLoading: true })
    expect(formatter([{ dataIndex: 5 }])).toContain('持仓加载中')
    mock.chart.setOption.mockClear()
    mock.chart.dispatchAction.mockClear()
    await wrapper.setProps({
      holdingsLoading: false,
      holdingsLoaded: true,
      holdings: {
        dates: [dates[5]!],
        summary_by_date: {},
        holdings_by_date: { [dates[5]!]: [{ code: '600000.SH', name: '浦发银行', shares: 100 }] },
      },
    })
    await flushPromises()
    expect(mock.chart.dispatchAction).toHaveBeenLastCalledWith({ type: 'showTip', seriesIndex: 0, dataIndex: 5 })
    expect(formatter([{ dataIndex: 5 }])).toContain('浦发银行')
    expect(mock.chart.setOption).not.toHaveBeenCalled()
    expect(wrapper.emitted('focusDate')).toBeUndefined()
    await wrapper.setProps({ holdingsGeneration: 'different-run' })
    expect(formatter([{ dataIndex: 5 }])).toContain('版本与当前结果不一致')
    expect(formatter([{ dataIndex: 5 }])).not.toContain('浦发银行')
    await wrapper.setProps({ holdingsLoaded: false, holdingsError: '加载失败' })
    expect(formatter([{ dataIndex: 5 }])).toContain('持仓加载失败')
    await wrapper.get('.chart-inspector-holdings button').trigger('click')
    expect(wrapper.emitted('requestHoldings')?.at(-1)).toEqual([true])
    wrapper.unmount()
  })
  it('expands mobile chart tools without resetting the selected interaction or curves', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: dates[0], presentation: 'editorial' },
    })
    const toggle = wrapper.get('.chart-mobile-tools-toggle')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    const select = wrapper.findAll('.chart-interaction-modes button')[1]
    await select.trigger('click')
    await toggle.trigger('click')
    await toggle.trigger('click')
    expect(select.attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('.chart-interaction-toolbar').classes()).toContain('is-tools-open')
    wrapper.unmount()
  })
  it('selects a historical scenario into the existing range statistics and zoom', async () => {
    const scenarioDates = ['2024-01-02', '2024-01-03', '2024-02-08', '2024-02-09']
    const mock = createChart(scenarioDates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: {
        data: { dates: scenarioDates, net_value: [1, 0.8, 0.9, 1] },
        focusDate: scenarioDates[0],
        variant: 'workbench',
        presentation: 'editorial',
      },
    })
    const button = wrapper.findAll('button').find((item) => item.text() === '历史情景')!
    await button.trigger('click')
    expect(wrapper.emitted('fullRange')).toHaveLength(1)
    await wrapper.get('[aria-label="2024 微盘流动性冲击，完整覆盖"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="区间分析结果"]').text()).toContain('-10.00%')
    expect(wrapper.get('[aria-label="区间分析结果"]').text()).toContain('-20.00%')
  })
  it('toggles comparison curves independently while preserving the displayed range', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: {
        data: payload,
        focusDate: dates[5],
        variant: 'workbench',
        presentation: 'editorial',
        showSummary: false,
      },
    })
    await flushPromises()
    expect(fullOption(mock.chart).series.map((series) => series.id)).toEqual([
      'net-value-series',
      'drawdown-risk-series',
    ])
    expect(wrapper.find('.net-value-chart-summary').exists()).toBe(false)
    mock.chartHandlers.get('datazoom')!({ startValue: dates[10], endValue: dates[19] })
    mock.chart.setOption.mockClear()
    await wrapper.get('.chart-series-toggle[title="创业板指 399006.SZ"]').trigger('click')
    await flushPromises()
    const option = fullOption(mock.chart)
    expect(option.series.map((series) => series.id)).toEqual([
      'net-value-series',
      'benchmark-series',
      'drawdown-risk-series',
    ])
    expect(option.series[0].data).toEqual(values)
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[10], endValue: dates[19] }),
          expect.objectContaining({ startValue: dates[10], endValue: dates[19] }),
        ],
      }),
    )
    mock.chart.setOption.mockClear()
    await wrapper.findAll('.chart-series-toggle')[1]!.trigger('click')
    await flushPromises()
    expect(fullOption(mock.chart).series.map((series) => series.id)).toEqual([
      'net-value-series',
      'benchmark-series',
      'excess-series',
      'drawdown-risk-series',
    ])
    wrapper.unmount()
  })
  it('previews a hovered date without changing holdings focus, then pins and releases it', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: '', variant: 'workbench', presentation: 'editorial' },
    })
    await flushPromises()
    setChartDimensions(wrapper)
    mock.zrHandlers.get('mousemove')!({ offsetX: 500, offsetY: 100 })
    await wrapper.vm.$nextTick()
    expect(wrapper.get('.chart-point-inspector').text()).toContain(dates[5])
    expect(wrapper.get('.chart-point-inspector').text()).toContain('悬停预览')
    expect(wrapper.emitted('focusDate')).toBeUndefined()
    mock.zrHandlers.get('click')!({ offsetX: 500, offsetY: 100, event: { button: 0 } })
    mock.zrHandlers.get('mousemove')!({ offsetX: 600, offsetY: 100 })
    await wrapper.vm.$nextTick()
    expect(wrapper.get('.chart-point-inspector').text()).toContain('已固定日期')
    expect(wrapper.get('.chart-point-inspector').text()).toContain(dates[5])
    expect(wrapper.emitted('focusDate')).toEqual([[dates[5]]])
    await wrapper.get('[aria-label="解除日期固定"]').trigger('click')
    mock.zrHandlers.get('mousemove')!({ offsetX: 600, offsetY: 100 })
    await wrapper.vm.$nextTick()
    expect(wrapper.get('.chart-point-inspector').text()).toContain(dates[6])
    expect(wrapper.emitted('focusDate')).toHaveLength(1)
    await wrapper.get('.detail-chart').trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.emitted('focusDate')?.at(-1)).toEqual([dates[4]])
    await wrapper.get('.detail-chart').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[aria-label="解除日期固定"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('draws a rectangle directly in inspect mode, previews statistics and clears with right click', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: '', variant: 'workbench', presentation: 'editorial' },
    })
    await flushPromises()
    setChartDimensions(wrapper)
    window.dispatchEvent(new Event('resize'))
    await flushPromises()
    expect(wrapper.find('.chart-analysis-panel').exists()).toBe(false)
    const surface = wrapper.get('.interval-range-surface')
    await surface.trigger('pointerdown', { clientX: 100, clientY: 80, pointerId: 1, button: 0 })
    await surface.trigger('pointermove', { clientX: 400, clientY: 220, pointerId: 1 })
    expect(wrapper.get('[aria-label="框选区间统计"]').text()).toContain('框选中')
    expect(wrapper.get('.interval-range-band').attributes('style')).toContain('height: 140px')
    mock.zrHandlers.get('globalout')!({})
    await surface.trigger('pointerup', { clientX: 400, clientY: 220, pointerId: 1, button: 0 })
    await flushPromises()
    const stats = wrapper.get('[aria-label="框选区间统计"]')
    expect(stats.text()).toContain(`${dates[1]} → ${dates[4]}`)
    expect(stats.text()).toContain('+0.60%')
    expect(stats.text()).toContain('4 个交易日')
    expect(wrapper.get('.interval-range-band').attributes('style')).toContain('width: 300px')
    expect(wrapper.find('.chart-analysis-panel').exists()).toBe(false)
    await surface.trigger('contextmenu')
    expect(wrapper.find('[aria-label="框选区间统计"]').exists()).toBe(false)
    expect(wrapper.find('.interval-range-band').exists()).toBe(false)
    wrapper.unmount()
  })

  it('restores the committed selection when a later preview loses pointer capture, then clears it with Escape', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: '', variant: 'workbench', presentation: 'editorial' },
    })
    try {
      await flushPromises()
      setChartDimensions(wrapper)
      window.dispatchEvent(new Event('resize'))
      await flushPromises()
      const surface = wrapper.get('.interval-range-surface')
      const stats = () => wrapper.get('.plot-selection-stats').text()
      await surface.trigger('pointerdown', { clientX: 100, clientY: 80, pointerId: 1, button: 0 })
      await surface.trigger('pointermove', { clientX: 400, clientY: 220, pointerId: 1 })
      await surface.trigger('pointerup', { clientX: 400, clientY: 220, pointerId: 1, button: 0 })
      const accepted = stats()
      const messages = wrapper.emitted('analysisRange')!.length
      await surface.trigger('pointerdown', { clientX: 200, clientY: 80, pointerId: 2, button: 0 })
      await surface.trigger('pointermove', { clientX: 500, clientY: 210, pointerId: 2 })
      expect(stats()).toContain('框选中')
      await surface.trigger('lostpointercapture', { pointerId: 2 })
      expect(stats()).toBe(accepted)
      expect(wrapper.emitted('analysisRange')).toHaveLength(messages)
      await surface.trigger('keydown', { key: 'Escape' })
      expect(wrapper.find('.plot-selection-stats').exists()).toBe(false)
      expect(wrapper.emitted('analysisRange')?.at(-1)).toEqual([null])
    } finally {
      wrapper.unmount()
    }
  })

  it('accepts reversed endpoint clicks, zooms the selection and opens precise dates without losing it', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: '', variant: 'workbench', presentation: 'editorial' },
    })
    await flushPromises()
    setChartDimensions(wrapper)
    await wrapper.findAll('.chart-interaction-modes button')[1]!.trigger('click')
    await flushPromises()
    const surface = wrapper.get('.interval-range-surface')
    await surface.trigger('pointerdown', { clientX: 500, pointerId: 2, button: 0 })
    await surface.trigger('pointerup', { clientX: 500, pointerId: 2, button: 0 })
    expect(wrapper.get('.chart-interaction-hint').text()).toContain('已选起点')
    await surface.trigger('pointerdown', { clientX: 100, pointerId: 3, button: 0 })
    await surface.trigger('pointerup', { clientX: 100, pointerId: 3, button: 0 })
    await flushPromises()
    expect(wrapper.get('[aria-label="框选区间统计"]').text()).toContain(`${dates[1]} → ${dates[5]}`)
    await wrapper.get('.plot-selection-stats footer button').trigger('click')
    await flushPromises()
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[1], endValue: dates[5] }),
          expect.objectContaining({ startValue: dates[1], endValue: dates[5] }),
        ],
      }),
    )
    await wrapper.findAll('.chart-interaction-modes button')[2]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="分析起始日期"]').element).toHaveProperty('value', dates[1])
    expect(wrapper.get('[aria-label="分析截止日期"]').element).toHaveProperty('value', dates[5])
    await wrapper.get('[aria-label="退出区间分析"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="框选区间统计"]').text()).toContain(`${dates[1]} → ${dates[5]}`)
    await surface.trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[aria-label="框选区间统计"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps Ctrl-wheel zoom available through the selection surface', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      props: { data: payload, focusDate: '', variant: 'workbench', presentation: 'editorial' },
    })
    await flushPromises()
    setChartDimensions(wrapper)
    window.dispatchEvent(new Event('resize'))
    await flushPromises()
    mock.chart.setOption.mockClear()
    await wrapper.get('.interval-range-surface').trigger('wheel', { clientX: 500, ctrlKey: true, deltaY: -100 })
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[0], endValue: dates[48] }),
          expect.objectContaining({ startValue: dates[0], endValue: dates[48] }),
        ],
      }),
    )
    wrapper.unmount()
  })
  it('builds benchmark, excess, accessibility, and range options from valid data', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: { data: payload, focusDate: dates[5] },
    })
    await flushPromises()

    const option = fullOption(mock.chart)
    expect(option.legend?.data).toEqual(['策略净值', '创业板指 399006.SZ', '超额曲线'])
    expect(option.series.map((series) => series.id)).toEqual(['net-value-series', 'benchmark-series', 'excess-series'])
    expect(wrapper.get('.panel-note').text()).toContain('基准：创业板指 399006.SZ')
    expect(wrapper.get('.panel-note').text()).toContain('包含超额曲线')
    expect(wrapper.get('[role="img"]').attributes('aria-label')).toContain(`共${dates.length}个净值点`)
    expect(wrapper.get('[role="img"]').attributes('aria-label')).toContain('最大回撤')
    expect(wrapper.get('.net-value-chart-summary').text()).toContain('最新净值')
    expect(wrapper.get('.net-value-chart-summary').text()).toContain('1.1380')
    expect(wrapper.get('.net-value-chart-summary').text()).toContain('13.80%')
    expect(wrapper.get('.net-value-chart-summary').text()).toContain(`${dates[0]} ~ ${dates[69]}`)
    expect(mock.chart.dispatchAction).toHaveBeenCalledWith({ type: 'hideTip' })

    expect(option.tooltip.triggerOn).toBe('none')
    expect(option.tooltip.backgroundColor).toBe('#ffffff')
    expect(option.tooltip.borderColor).toBe('#c8d9e5')
    expect(option.tooltip.textStyle.color).toBe('#24415c')
    expect(option.tooltip.extraCssText).toContain('border-radius: 4px')
    expect(option.tooltip.valueFormatter(1.23456)).toBe('1.2346')
    expect(option.tooltip.valueFormatter('invalid')).toBe('-')
    expect(
      option.tooltip.position([790, 10], null, null, null, { contentSize: [200, 100], viewSize: [800, 500] }),
    ).toEqual([588, 12])
    const tooltipElement = document.createElement('div')
    const [, tooltipTop] = option.tooltip.position([100, 150], null, tooltipElement, null, {
      contentSize: [240, 600],
      viewSize: [300, 300],
    })
    expect(tooltipElement.style.boxSizing).toBe('border-box')
    expect(Number.parseFloat(tooltipElement.style.maxHeight) + tooltipTop!).toBeLessThanOrEqual(300)
    const defaultYAxis = option.yAxis as {
      min: (axis: { min: number }) => number
      axisLabel: { formatter: (value: number) => string }
    }
    expect(defaultYAxis.min({ min: 0.95 })).toBe(0.8)
    expect(defaultYAxis.axisLabel.formatter(1.234)).toBe('1.23')

    await wrapper.findAll('.toolbar-btn')[0].trigger('click')
    expect(wrapper.findAll('.toolbar-btn')[0].classes()).toContain('active')
    expect(wrapper.findAll('.toolbar-btn')[0].attributes('aria-pressed')).toBe('true')
    expect(wrapper.findAll('.toolbar-btn')[1].attributes('aria-pressed')).toBe('false')
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[60], endValue: dates[69] }),
          expect.objectContaining({ startValue: dates[60], endValue: dates[69] }),
        ],
      }),
    )
    await wrapper.findAll('.toolbar-btn')[1].trigger('click')
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[10], endValue: dates[69] }),
          expect.objectContaining({ startValue: dates[10], endValue: dates[69] }),
        ],
      }),
    )
    await wrapper.findAll('.toolbar-btn')[2].trigger('click')
    expect(wrapper.findAll('.toolbar-btn')[2].classes()).toContain('active')
    expect(wrapper.findAll('.toolbar-btn')[2].attributes('aria-pressed')).toBe('true')
  })

  it('supports keyboard point navigation and explicit zoom controls', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: { data: payload, focusDate: '' },
    })
    await flushPromises()

    const chartElement = wrapper.get('[role="img"]')
    expect(chartElement.attributes('tabindex')).toBe('0')
    expect(chartElement.attributes('aria-keyshortcuts')).toContain('ArrowLeft')

    await chartElement.trigger('keydown', { key: 'ArrowLeft' })
    expect(mock.chart.dispatchAction).not.toHaveBeenCalledWith({ type: 'showTip', seriesIndex: 0, dataIndex: 68 })
    expect(wrapper.emitted('focusDate')?.at(-1)).toEqual([dates[68]])

    await wrapper.get('[aria-label="缩小显示区间"]').trigger('click')
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[21], endValue: dates[69] }),
          expect.objectContaining({ startValue: dates[21], endValue: dates[69] }),
        ],
      }),
    )
    expect(wrapper.get('.net-value-chart-summary').text()).toContain(`${dates[21]} ~ ${dates[69]}`)

    await chartElement.trigger('keydown', { key: 'Home' })
    expect(mock.chart.dispatchAction).not.toHaveBeenCalledWith({ type: 'showTip', seriesIndex: 0, dataIndex: 0 })
    expect(wrapper.emitted('focusDate')?.at(-1)).toEqual([dates[0]])
    expect(wrapper.get('.net-value-chart-summary').text()).toContain(`${dates[0]} ~ ${dates[48]}`)

    await chartElement.trigger('keydown', { key: 'End' })
    expect(mock.chart.dispatchAction).not.toHaveBeenCalledWith({ type: 'showTip', seriesIndex: 0, dataIndex: 69 })
    await chartElement.trigger('keydown', { key: 'Escape' })
  })

  it('shows the tooltip only after a right click and hides it on the next right click', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: { data: payload, focusDate: '' },
    })
    await flushPromises()
    setChartDimensions(wrapper)
    mock.chart.dispatchAction.mockClear()

    const move = mock.zrHandlers.get('mousemove')!
    const click = mock.zrHandlers.get('click')!
    move({ offsetX: 500, offsetY: 100 })
    expect(mock.chart.dispatchAction).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'showTip' }))

    click({ offsetX: 500, offsetY: 100, event: { button: 0 } })
    await wrapper.vm.$nextTick()
    expect(wrapper.findAll('.detail-crosshair')).toHaveLength(2)
    click({ offsetX: 600, offsetY: 100, event: { button: 0 } })
    await wrapper.vm.$nextTick()
    expect(wrapper.findAll('.detail-crosshair')).toHaveLength(0)
    expect(mock.chart.dispatchAction).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'showTip' }))

    await wrapper.get('.detail-chart').trigger('contextmenu', { offsetX: 500, offsetY: 100, button: 2 })
    expect(mock.chart.dispatchAction).toHaveBeenLastCalledWith({ type: 'showTip', seriesIndex: 0, dataIndex: 5 })
    expect(wrapper.findAll('.detail-crosshair')).toHaveLength(0)

    await wrapper.get('.detail-chart').trigger('contextmenu', { offsetX: 600, offsetY: 100, button: 2 })
    expect(mock.chart.dispatchAction).toHaveBeenLastCalledWith({ type: 'hideTip' })
    wrapper.unmount()
  })

  it('keeps a usable inline exit when native full-screen is unavailable', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: { data: payload, focusDate: '' },
    })
    await flushPromises()

    expect(wrapper.get('.chart-panel-actions').element.parentElement).toBe(wrapper.element)
    await wrapper.get('[aria-label="全屏查看图表"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('.detail-chart-wrap').classes()).toContain('is-chart-fullscreen')
    expect(wrapper.find('.detail-chart-wrap .chart-panel-actions').exists()).toBe(true)
    expect(wrapper.findAll('.chart-fullscreen-btn')).toHaveLength(0)
    expect(wrapper.findAll('.chart-inline-fullscreen-exit')).toHaveLength(1)

    await wrapper.get('.chart-inline-fullscreen-exit').trigger('click')
    await flushPromises()
    expect(wrapper.get('.detail-chart-wrap').classes()).not.toContain('is-chart-fullscreen')
    expect(wrapper.get('.chart-panel-actions').element.parentElement).toBe(wrapper.element)
    expect(wrapper.findAll('[aria-label="全屏查看图表"]')).toHaveLength(1)
  })

  it('turns a real pointer drag into a selection summary and synchronized focus date', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: { data: payload, focusDate: '' },
    })
    await flushPromises()
    setChartDimensions(wrapper)

    const down = mock.zrHandlers.get('mousedown')!
    const move = mock.zrHandlers.get('mousemove')!
    const up = mock.zrHandlers.get('mouseup')!
    down({ offsetX: 100, offsetY: 100, event: { button: 0 } })
    move({ offsetX: 400, offsetY: 300 })
    up({})
    await wrapper.vm.$nextTick()

    expect(wrapper.get('.detail-selection-band').attributes('style')).toContain('width: 400px')
    expect(wrapper.get('.detail-selection-box').text()).toContain(`${dates[1]} ~ ${dates[4]}`)
    expect(wrapper.get('.detail-selection-box').text()).toContain('1.0000 ~ 1.2000')
    expect(wrapper.get('.detail-selection-box').text()).toContain('区间收益')
    expect(wrapper.emitted('focusDate')?.at(-1)).toEqual([dates[4]])
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        series: [expect.objectContaining({ id: 'net-value-series', markArea: expect.any(Object) })],
      }),
    )

    window.dispatchEvent(new Event('resize'))
    expect(mock.chart.resize).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.secondary-btn').attributes('disabled')).toBeUndefined()
    await wrapper.get('.secondary-btn').trigger('click')
    expect(wrapper.find('.detail-selection-box').exists()).toBe(false)
    expect(wrapper.get('.secondary-btn').attributes('disabled')).toBeDefined()

    mock.chart.containPixel.mockReturnValueOnce(false)
    down({ offsetX: 20, offsetY: 20, event: { button: 0 } })
    expect(wrapper.find('.detail-selection-band').exists()).toBe(false)
    down({ offsetX: 20, offsetY: 20, event: { button: 2 } })
    expect(wrapper.find('.detail-selection-band').exists()).toBe(false)

    down({ offsetX: 100, offsetY: 100, event: { button: 0 } })
    move({ offsetX: 103, offsetY: 102 })
    up({})
    await wrapper.vm.$nextTick()
    expect(wrapper.find('.detail-selection-band').exists()).toBe(false)

    mock.zrHandlers.get('globalout')!({})
    expect(mock.chart.dispatchAction).toHaveBeenLastCalledWith({ type: 'hideTip' })
  })

  it('renders workbench axes and safely reacts to normalized datazoom events', async () => {
    const specialDates = ['2025-01-01', '2025-01-02', '2025-01-03', '2025-01-04']
    const mock = createChart(specialDates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: {
        data: {
          dates: specialDates,
          net_value: [1, 1.2, 1.05, 1.3],
          benchmark_net_value: [1, 1.1, 1.08, 1.2],
          excess_net_value: [1, 1.1, 0.97, 1.1],
          benchmark_label: '基准 <script> 399006.SZ',
        },
        focusDate: specialDates[1],
        variant: 'workbench',
        showDataZoom: false,
        showControls: false,
      },
    })
    await flushPromises()

    const option = fullOption(mock.chart)
    expect(wrapper.find('.detail-toolbar').exists()).toBe(false)
    expect(Array.isArray(option.xAxis)).toBe(true)
    expect(Array.isArray(option.yAxis)).toBe(true)
    expect(option.dataZoom).toBeUndefined()
    expect(option.series.map((series) => series.id)).toContain('drawdown-risk-series')
    expect(option.legend?.data).toContain('基准 <script>')
    expect(option.legend?.data).toContain('回撤')
    expect(mock.chart.dispatchAction).toHaveBeenCalledWith({ type: 'hideTip' })

    const tooltip = option.tooltip.formatter!([{ dataIndex: 2 }])
    expect(tooltip).toContain('2025-01-03')
    expect(tooltip).toContain('基准 &lt;script&gt;')
    expect(tooltip).not.toContain('基准 <script>')
    const legendFilteredTooltip = option.tooltip.formatter!([
      { dataIndex: 2, seriesName: '策略净值' },
      { dataIndex: 2, seriesName: '回撤' },
    ])
    expect(legendFilteredTooltip).toContain('策略净值')
    expect(legendFilteredTooltip).toContain('回撤')
    expect(legendFilteredTooltip).not.toContain('超额曲线')
    expect(option.tooltip.formatter!({ dataIndex: 999 })).toContain('2025-01-04')
    expect(option.tooltip.formatter!(null)).toContain('2025-01-02')
    expect(option.tooltip.valueFormatter(1.2)).toBe('1.2000')
    const axes = option.yAxis as Array<{
      axisLabel: { formatter: (value: number) => string }
      min: number
      max: number
    }>
    expect(axes[0].axisLabel.formatter(1.2)).toBe('1.20')
    expect(axes[1].axisLabel.formatter(-0.125)).toBe('-12%')
    expect(axes[0].min).toBeLessThan(1)
    expect(axes[0].max).toBeGreaterThan(1.2)

    const zoom = mock.chartHandlers.get('datazoom')!
    const before = mock.chart.setOption.mock.calls.length
    zoom({ start: 25, end: 75 })
    expect(mock.chart.setOption.mock.calls.length).toBe(before + 1)
    zoom({ start: 25, end: 75 })
    expect(mock.chart.setOption.mock.calls.length).toBe(before + 1)
    zoom({ batch: [{ startValue: specialDates[3], endValue: specialDates[1] }] })
    expect(mock.chart.setOption.mock.calls.length).toBe(before + 2)
    zoom({ startValue: 0, endValue: 2 })
    expect(mock.chart.setOption.mock.calls.length).toBe(before + 3)
    zoom({ start: 'invalid', end: 'invalid' })
    expect(mock.chart.setOption.mock.calls.length).toBe(before + 3)
    zoom(null as unknown as Record<string, unknown>)
    expect(mock.chart.setOption.mock.calls.length).toBe(before + 3)

    mock.zrHandlers.get('globalout')!({})
    expect(mock.chart.dispatchAction).toHaveBeenLastCalledWith({ type: 'hideTip' })
  })

  it('updates the visible-range summary and restores the workbench range', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: {
        data: payload,
        focusDate: '',
        variant: 'workbench',
        showControls: false,
        showDataZoom: true,
      },
    })
    await flushPromises()

    const resetButton = wrapper.get('.chart-reset-btn')
    expect(resetButton.attributes('aria-label')).toBe('恢复全区间')
    expect(resetButton.attributes('disabled')).toBeDefined()

    mock.chartHandlers.get('datazoom')!({ startValue: dates[10], endValue: dates[19] })
    await wrapper.vm.$nextTick()
    expect(wrapper.get('.net-value-chart-summary').text()).toContain(`${dates[10]} ~ ${dates[19]}`)
    expect(wrapper.get('.net-value-chart-summary').text()).toContain('1.0380')
    expect(resetButton.attributes('disabled')).toBeUndefined()

    await resetButton.trigger('click')
    expect(wrapper.get('.net-value-chart-summary').text()).toContain(`${dates[0]} ~ ${dates[69]}`)
    expect(resetButton.attributes('disabled')).toBeDefined()
    expect(mock.chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        dataZoom: [
          expect.objectContaining({ startValue: dates[0], endValue: dates[69] }),
          expect.objectContaining({ startValue: dates[0], endValue: dates[69] }),
        ],
      }),
    )
  })

  it('uses the explicit initial capital baseline for full-period drawdown and aria return', async () => {
    const shortDates = ['2025-01-02', '2025-01-03']
    const mock = createChart(shortDates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: {
        data: { dates: shortDates, net_value: [0.99, 1.01] },
        focusDate: '',
        variant: 'workbench',
        baselineValue: 1,
        showDataZoom: false,
        showControls: false,
      },
    })
    await flushPromises()

    const option = fullOption(mock.chart)
    expect(wrapper.get('[role="img"]').attributes('aria-label')).toContain('区间收益1.00%')
    const drawdownSeries = option.series.find((series) => series.id === 'drawdown-risk-series')
    const drawdownData = (drawdownSeries?.data as number[] | undefined) ?? []
    expect(drawdownData[0]).toBeCloseTo(-0.01)
    expect(drawdownData[1]).toBe(0)
  })

  it.each(['default', 'editorial'] as const)(
    'shows identical first-day metrics in the %s selection and summary',
    async (presentation) => {
      const sampleDates = dates.slice(0, 3)
      const mock = createChart(sampleDates)
      // The first data point is on the grid's left edge, 56px into the canvas.
      mock.chart.convertFromPixel.mockImplementation((finder, pixel) =>
        'xAxisIndex' in finder ? Math.round((pixel - 56) / 100) : 1.3 - pixel / 1000,
      )
      mock.chart.convertToPixel.mockImplementation((finder, value) =>
        'xAxisIndex' in finder ? 56 + sampleDates.indexOf(String(value)) * 100 : (1.3 - Number(value)) * 1000,
      )
      chartApi.init.mockReturnValue(mock.chart)
      const wrapper = mount(NetValueChartPanel, {
        attachTo: document.body,
        props: {
          data: { dates: sampleDates, net_value: [0.9, 0.95, 0.99] },
          baselineValue: 1,
          focusDate: '',
          variant: 'workbench',
          presentation,
        },
      })
      try {
        await flushPromises()
        setChartDimensions(wrapper)
        window.dispatchEvent(new Event('resize'))
        await flushPromises()
        const expectMetrics = (text: string) => {
          expect(text).toContain('-1.00%')
          expect(text).toContain('-10.00%')
        }
        expectMetrics(wrapper.get('.net-value-chart-summary').text())
        if (presentation === 'editorial') {
          const surface = wrapper.get('.interval-range-surface')
          await surface.trigger('pointerdown', { clientX: 56, clientY: 60, pointerId: 1, button: 0 })
          await surface.trigger('pointermove', { clientX: 256, clientY: 170, pointerId: 1 })
          await surface.trigger('pointerup', { clientX: 256, clientY: 170, pointerId: 1, button: 0 })
          await flushPromises()
          expectMetrics(wrapper.get('.plot-selection-stats').text())
          await wrapper.findAll('.chart-interaction-modes button')[2]!.trigger('click')
          await flushPromises()
          expectMetrics(wrapper.get('.chart-analysis-results').text())
        } else {
          mock.zrHandlers.get('mousedown')!({ offsetX: 56, offsetY: 60, event: { button: 0 } })
          mock.zrHandlers.get('mousemove')!({ offsetX: 256, offsetY: 170 })
          mock.zrHandlers.get('mouseup')!({})
          await flushPromises()
          expectMetrics(wrapper.get('.detail-selection-box').text())
        }
      } finally {
        wrapper.unmount()
      }
    },
  )

  it('updates focus and variant without recreating the chart, then disposes all handlers', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const removeEventListener = vi.spyOn(window, 'removeEventListener')
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: { data: payload, focusDate: dates[2], note: '自定义说明' },
    })
    await flushPromises()
    expect(wrapper.get('.panel-note').text()).toBe('自定义说明')

    await wrapper.setProps({ focusDate: dates[12] })
    expect(mock.chart.dispatchAction).not.toHaveBeenCalledWith({ type: 'showTip', seriesIndex: 0, dataIndex: 12 })
    await wrapper.setProps({ focusDate: 'missing' })
    await wrapper.setProps({ variant: 'workbench' })
    await flushPromises()
    expect(chartApi.init).toHaveBeenCalledTimes(1)
    expect(mock.chart.on).toHaveBeenCalledWith('datazoom', expect.any(Function))

    wrapper.unmount()
    expect(mock.chart.off).toHaveBeenCalledWith('datazoom')
    expect(mock.zr.off).toHaveBeenCalledWith('mousedown')
    expect(mock.zr.off).toHaveBeenCalledWith('click')
    expect(mock.zr.off).toHaveBeenCalledWith('globalout')
    expect(mock.chart.dispose).toHaveBeenCalledTimes(1)
    expect(removeEventListener).toHaveBeenCalledWith('resize', expect.any(Function))
  })

  it('fails closed for malformed series lengths and can recover when valid data is supplied', async () => {
    const mock = createChart(dates)
    chartApi.init.mockReturnValue(mock.chart)
    const wrapper = mount(NetValueChartPanel, {
      attachTo: document.body,
      props: {
        data: { dates: dates.slice(0, 2), net_value: [1, Number.NaN] },
        focusDate: '',
        showDataZoom: false,
      },
    })
    await flushPromises()

    expect(wrapper.get('.detail-chart-empty').text()).toBe('暂无回测数据')
    expect(wrapper.get('.panel-note').text()).toContain('还没有可展示')
    expect(chartApi.init).not.toHaveBeenCalled()

    await wrapper.setProps({
      data: {
        dates: dates.slice(0, 3),
        net_value: [0, 0, 0],
        benchmark_net_value: [1],
        excess_net_value: [1, 1],
        benchmark_name: '无代码基准',
      },
    })
    await flushPromises()

    expect(chartApi.init).toHaveBeenCalledTimes(1)
    const option = fullOption(mock.chart)
    expect(option.legend).toBeUndefined()
    expect(option.series).toHaveLength(1)
    expect(option.dataZoom).toBeUndefined()
    expect(wrapper.get('[role="img"]').attributes('aria-label')).toContain('区间收益-')

    await wrapper.setProps({ data: null })
    await flushPromises()
    expect(mock.chart.dispose).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.detail-chart-empty').exists()).toBe(true)
  })
})
