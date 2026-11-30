import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import FactorSeriesChart from './FactorSeriesChart.vue'

describe('FactorSeriesChart', () => {
  it.each([
    { comparison: false, minWidth: 240, narrowTicks: 2 },
    { comparison: true, minWidth: 320, narrowTicks: 3 },
  ])(
    'resizes the chart and releases its observer (comparison=$comparison)',
    async ({ comparison, minWidth, narrowTicks }) => {
      let resize!: () => void
      const disconnect = vi.fn()
      vi.stubGlobal(
        'ResizeObserver',
        class {
          constructor(callback: () => void) {
            resize = callback
          }
          observe() {}
          disconnect = disconnect
        },
      )
      try {
        const records = ['2024-01-01', '2024-01-02', '2024-01-03'].map((trade_date) => ({
          trade_date,
          horizon: 5,
          ic: 0.1,
        }))
        const source = comparison ? { comparisonSeries: [{ name: 'a', title: 'A', records }] } : { records }
        const wrapper = mount(FactorSeriesChart, { props: { ...source, horizon: 5, field: 'ic', label: '每日 IC' } })
        const element = wrapper.get('[role="img"]').element
        expect(element.getAttribute('aria-label')).toBe('每日 IC')
        expect(wrapper.get('.factor-chart-axis').text()).toBe('0.100')
        let width = 200
        Object.defineProperty(element, 'clientWidth', { get: () => width })
        resize()
        await nextTick()
        expect(wrapper.get('svg').attributes('viewBox')).toBe(`0 0 ${minWidth} 252`)
        expect(wrapper.findAll('[data-date-tick]')).toHaveLength(narrowTicks)
        width = 600
        resize()
        await nextTick()
        expect(wrapper.get('svg').attributes('viewBox')).toBe('0 0 600 252')
        expect(wrapper.findAll('[data-date-tick]')).toHaveLength(3)
        wrapper.unmount()
        expect(disconnect).toHaveBeenCalledOnce()
      } finally {
        vi.unstubAllGlobals()
      }
    },
  )

  it('sorts dates and keeps horizons in separate date-aligned series without changing the input', () => {
    const records = [
      { trade_date: '2024-01-03', horizon: 5, rank_ic: -0.2 },
      { trade_date: '2024-01-01', horizon: 1, rank_ic: 0.2 },
      { trade_date: '2024-01-03', horizon: 1, rank_ic: 0.1 },
      { trade_date: '2024-01-01', horizon: 5, rank_ic: -0.1 },
    ]
    const original = structuredClone(records)
    const wrapper = mount(FactorSeriesChart, { props: { records } })
    expect(wrapper.findAll('[data-horizon]').map((group) => group.attributes('data-horizon'))).toEqual(['1', '5'])
    const points = (horizon: number) =>
      wrapper
        .get(`[data-horizon="${horizon}"] polyline`)
        .attributes('points')!
        .split(' ')
        .map((point) => point.split(',').map(Number))
    const positive = points(1)
    const negative = points(5)
    const zero = Number(wrapper.get('.factor-chart-zero').attributes('y1'))
    expect(positive.map(([x]) => x)).toEqual(negative.map(([x]) => x))
    expect(positive[0][0]).toBeLessThan(positive[1][0])
    expect(positive.every(([, y]) => y < zero)).toBe(true)
    expect(negative.every(([, y]) => y > zero)).toBe(true)
    expect(wrapper.findAll('[data-date-tick]').map((tick) => tick.text())).toEqual(['2024-01-01', '2024-01-03'])
    expect(records).toEqual(original)
  })

  it('uses only the selected horizon when computing the scale and points', () => {
    const wrapper = mount(FactorSeriesChart, {
      props: {
        horizon: 5,
        records: [
          { trade_date: '2024-01-02', horizon: 1, rank_ic: 1 },
          { trade_date: '2024-01-03', horizon: 5, rank_ic: -0.1 },
          { trade_date: '2024-01-01', horizon: 5, rank_ic: 0.1 },
        ],
      },
    })
    expect(wrapper.findAll('[data-horizon]')).toHaveLength(1)
    const axis = wrapper.findAll('.factor-chart-axis').map((tick) => tick.text())
    expect(axis).toContain('0.100')
    expect(axis).toContain('-0.100')
    expect(axis).not.toContain('1.000')
  })

  it('leaves missing observations as gaps and renders isolated observations', () => {
    const wrapper = mount(FactorSeriesChart, {
      props: {
        records: [
          { trade_date: '2024-01-01', horizon: 5, rank_ic: 0.1 },
          { trade_date: '2024-01-02', horizon: 5, rank_ic: null },
          { trade_date: '2024-01-03', horizon: 5, rank_ic: -0.1 },
          { trade_date: '2024-01-04', horizon: 5, rank_ic: Number.NaN },
        ],
      },
    })
    expect(wrapper.find('polyline').exists()).toBe(false)
    expect(wrapper.findAll('circle')).toHaveLength(2)
    expect(wrapper.find('.factor-chart-empty').exists()).toBe(false)
  })
})
