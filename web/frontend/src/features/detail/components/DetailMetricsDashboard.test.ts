import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import DetailMetricsDashboard from './DetailMetricsDashboard.vue'

describe('DetailMetricsDashboard', () => {
  it('uses A-share return colors and preserves missing metrics as unavailable', async () => {
    const wrapper = mount(DetailMetricsDashboard, {
      props: {
        cumulativeReturn: 0.12,
        annualReturn: -0.03,
        maxDrawdown: 0.08,
        sharpe: null,
        calmar: 1.5,
        winRate: null,
        tradeCount: 0,
        volatility: Number.NaN,
      },
    })
    const metric = (name: string) => wrapper.get(`[data-metric="${name}"] dd`)
    expect(metric('cum_return').text()).toBe('+12.00%')
    expect(metric('cum_return').classes()).toContain('is-up')
    expect(metric('ann_return').text()).toBe('-3.00%')
    expect(metric('ann_return').classes()).toContain('is-down')
    expect(metric('max_drawdown').text()).toBe('-8.00%')
    expect(metric('sharpe').text()).toBe('-')
    expect(metric('win_rate').text()).toBe('-')
    expect(metric('trade_count').text()).toBe('0')
    expect(metric('volatility').text()).toBe('-')
    expect(wrapper.findAll('.dashboard-primary [data-metric]')).toHaveLength(3)
    expect(wrapper.findAll('.dashboard-secondary-strip [data-metric]')).toHaveLength(5)
    expect(wrapper.get('.dashboard-more').attributes('open')).toBeUndefined()
    expect(wrapper.get('.dashboard-more').text()).toContain('夏普比率')
    expect(wrapper.get('[data-metric="max_drawdown"] .metric-explanation').text()).toContain('最大跌幅')
    await wrapper.setProps({ loading: true })
    expect(wrapper.findAll('dd:not(.metric-explanation)').every((value) => value.text() === '-')).toBe(true)
  })
})
