import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import FactorSeriesChart from './FactorSeriesChart.vue'

describe('FactorSeriesChart', () => {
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
    expect(wrapper.get('[data-horizon="1"] polyline').attributes('points')).toBe('20.00,20.00 700.00,65.00')
    expect(wrapper.get('[data-horizon="5"] polyline').attributes('points')).toBe('20.00,155.00 700.00,200.00')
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
    expect(wrapper.get('polyline').attributes('points')).toBe('20.00,20.00 700.00,200.00')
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
