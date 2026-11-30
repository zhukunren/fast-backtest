import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import FactorComparisonChart from './FactorComparisonChart.vue'

describe('FactorComparisonChart', () => {
  it('uses one sorted date axis and scale, filters a shared horizon and preserves missing gaps', () => {
    const wrapper = mount(FactorComparisonChart, {
      props: {
        horizon: 5,
        series: [
          {
            name: 'a',
            title: 'A',
            records: [
              { trade_date: '2024-01-03', horizon: 5, rank_ic: 0.2 },
              { trade_date: '2024-01-01', horizon: 5, rank_ic: 0 },
              { trade_date: '2024-01-02', horizon: 1, rank_ic: 0.9 },
            ],
          },
          {
            name: 'b',
            title: 'B',
            records: [
              { trade_date: '2024-01-01', horizon: 5, rank_ic: 0 },
              { trade_date: '2024-01-02', horizon: 5, rank_ic: -0.2 },
              { trade_date: '2024-01-03', horizon: 5, rank_ic: null },
            ],
          },
        ],
      },
    })
    expect(wrapper.findAll('[data-date-tick]').map((tick) => tick.text())).toEqual([
      '2024-01-01',
      '2024-01-02',
      '2024-01-03',
    ])
    const a = wrapper.get('[data-factor="a"]')
    expect(wrapper.get('[role="img"]').attributes('aria-label')).toContain('5 日各因子每日 RankIC')
    expect(
      wrapper
        .get('[aria-label="因子色标"]')
        .findAll('li')
        .map((entry) => entry.text()),
    ).toEqual(['A', 'B'])
    expect(a.get('title').text()).toBe('A · 5 日')
    expect(a.find('polyline').exists()).toBe(false)
    expect(a.findAll('circle')).toHaveLength(2)
    expect(a.get('circle title').text()).toBe('2024-01-01 · 0.000')
    const b = wrapper.get('[data-factor="b"] polyline')
    expect(b.attributes('points')!.split(' ')).toHaveLength(2)
    expect(b.attributes('points')!.split(' ')[0]).toBe(
      `${Number(a.findAll('circle')[0]!.attributes('cx')).toFixed(2)},${Number(a.findAll('circle')[0]!.attributes('cy')).toFixed(2)}`,
    )
    expect(
      wrapper
        .findAll('.factor-chart-axis')
        .slice(0, 3)
        .map((tick) => tick.text()),
    ).toEqual(['0.200', '0.000', '-0.200'])
  })
  it('renders unavailable data without inventing a zero series', () => {
    const wrapper = mount(FactorComparisonChart, {
      props: {
        horizon: 5,
        series: [{ name: 'a', title: 'A', records: [{ trade_date: '2024-01-01', horizon: 5, rank_ic: null }] }],
      },
    })
    expect(wrapper.find('polyline').exists()).toBe(false)
    expect(wrapper.find('circle').exists()).toBe(false)
    expect(wrapper.get('.factor-chart-empty').text()).toContain('未生成')
  })
})
