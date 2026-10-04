import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import StrategyResearchAside from './StrategyResearchAside.vue'

const strategies = [
  {
    item: { name: 'alpha', title: '趋势策略', cum_return: 0.12, sparkline: [1, 1.12] },
    detailHref: '/strategies/alpha?returnTo=%2F',
  },
  {
    item: { name: 'beta', title: '反转策略', cum_return: -0.02, sparkline: [1, 0.98] },
    detailHref: '/strategies/beta?returnTo=%2F',
  },
]
const mountAside = (entries = strategies) =>
  mount(StrategyResearchAside, {
    props: { strategies: entries, styles: [], styleFilter: 'all', loading: false },
    global: {
      stubs: {
        StrategyFocusChart: { props: ['item'], template: '<div data-test="focus-curve" :data-strategy="item.name" />' },
      },
    },
  })

describe('StrategyResearchAside', () => {
  it('cycles in both directions and keeps the title, curve, return and detail link together', async () => {
    const wrapper = mountAside()
    await wrapper.get('[aria-label="研究聚焦：下一个策略"]').trigger('click')
    expect(wrapper.get('.featured-carousel-title').text()).toContain('反转策略')
    expect(wrapper.get('.repository-featured-return').text()).toContain('-2.00%')
    expect(wrapper.get('[data-test="focus-curve"]').attributes('data-strategy')).toBe('beta')
    expect(wrapper.get('.repository-featured-open').attributes('href')).toBe(strategies[1]!.detailHref)
    expect(wrapper.get('.featured-carousel-position').text()).toBe('02/ 02')
    await wrapper.get('[aria-label="研究聚焦：下一个策略"]').trigger('click')
    expect(wrapper.get('.featured-carousel-title').text()).toContain('趋势策略')
    await wrapper.get('[aria-label="研究聚焦：上一个策略"]').trigger('click')
    expect(wrapper.get('.featured-carousel-title').text()).toContain('反转策略')
    await wrapper.get('.repository-featured-open').trigger('click')
    expect(wrapper.emitted('openDetail')).toHaveLength(1)
  })

  it('supports keyboard switching and preserves the selected strategy across refreshes', async () => {
    const wrapper = mountAside()
    await wrapper.get('.repository-featured-result').trigger('keydown', { key: 'ArrowRight' })
    await wrapper.setProps({ strategies: [...strategies].reverse() })
    expect(wrapper.get('.featured-carousel-title').text()).toContain('反转策略')
    await wrapper.setProps({ strategies: strategies.slice(0, 1) })
    expect(wrapper.get('.featured-carousel-title').text()).toContain('趋势策略')
    expect(wrapper.get('[aria-label="研究聚焦：下一个策略"]').attributes('disabled')).toBeDefined()
  })

  it('handles loading and an empty catalog without stale links', async () => {
    const wrapper = mountAside()
    await wrapper.setProps({ loading: true })
    expect(wrapper.get('[aria-label="研究聚焦：上一个策略"]').attributes('disabled')).toBeDefined()
    await wrapper.setProps({ strategies: [] })
    expect(wrapper.text()).toContain('正在载入研究目录')
    expect(wrapper.find('.repository-featured-open').exists()).toBe(false)
    await wrapper.setProps({ loading: false })
    expect(wrapper.text()).toContain('尚无可用结果')
  })
})
