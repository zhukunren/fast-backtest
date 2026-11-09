import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import StrategyResearchAside from './StrategyResearchAside.vue'

const strategies = [
  {
    item: {
      name: 'alpha',
      title: '趋势策略',
      status: 'completed',
      cum_return: 0.12,
      max_drawdown: -0.08,
      sparkline: [1, 1.12],
    },
    detailHref: '/strategies/alpha?returnTo=%2F',
  },
  {
    item: { name: 'beta', title: '反转策略', status: 'completed', cum_return: -0.02, sparkline: [1, 0.98] },
    detailHref: '/strategies/beta?returnTo=%2F',
  },
]
const mountAside = (activeName = '') =>
  mount(StrategyResearchAside, {
    props: {
      strategies,
      activeName,
      filterSummary: [],
      styles: [],
      styleFilter: 'all',
      loading: false,
    },
    global: {
      stubs: {
        StrategyFocusChart: { props: ['item'], template: '<div data-test="focus-curve" :data-strategy="item.name" />' },
      },
    },
  })

describe('StrategyResearchAside', () => {
  it('shows risk beside returns and collapses the sidebar without clearing the selection', async () => {
    const wrapper = mountAside('alpha')
    expect(wrapper.get('.repository-preview-metrics').text()).toContain('最大回撤-8.00%')
    await wrapper.get('[aria-label="收起预览侧栏"]').trigger('click')
    expect(wrapper.emitted('collapse')).toHaveLength(1)
    expect(wrapper.emitted('clear')).toBeUndefined()
    await wrapper.setProps({ activeName: 'beta' })
    expect(wrapper.get('.repository-preview-metrics').text()).toContain('最大回撤—')
  })
  it('shows the current filters before a strategy is selected and exposes a preview action', async () => {
    const wrapper = mountAside()
    expect(wrapper.text()).toContain('2 个策略符合条件')
    expect(wrapper.find('[data-test="focus-curve"]').exists()).toBe(false)
    expect(wrapper.find('a').exists()).toBe(false)
    await wrapper.setProps({ filterSummary: ['搜索：趋势', '来源：动量'] })
    expect(wrapper.get('[aria-label="研究聚焦筛选摘要"]').text()).toContain('来源：动量')
    await wrapper.get('.repository-focus-start').trigger('click')
    expect(wrapper.emitted('select')).toEqual([['alpha']])
  })

  it('follows the selected row and requests adjacent selections without duplicating archive links', async () => {
    const wrapper = mountAside('alpha')
    expect(wrapper.get('.featured-carousel-title').text()).toContain('趋势策略')
    await wrapper.get('[aria-label="研究聚焦：下一个策略"]').trigger('click')
    expect(wrapper.emitted('select')).toEqual([['beta']])
    await wrapper.setProps({ activeName: 'beta' })
    expect(wrapper.get('.featured-carousel-title').text()).toContain('反转策略')
    expect(wrapper.get('.repository-featured-return').text()).toContain('-2.00%')
    expect(wrapper.get('[data-test="focus-curve"]').attributes('data-strategy')).toBe('beta')
    expect(wrapper.get('.featured-carousel-position').text()).toBe('02/ 02')
    expect(wrapper.find('.repository-featured-open').exists()).toBe(false)
    await wrapper.get('[aria-label="关闭策略预览"]').trigger('click')
    expect(wrapper.emitted('clear')).toHaveLength(1)
  })

  it('supports keyboard switching while selection identity survives reordered results', async () => {
    const wrapper = mountAside('alpha')
    await wrapper.get('.repository-featured-result').trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.emitted('select')).toEqual([['beta']])
    await wrapper.setProps({ activeName: 'beta', strategies: [...strategies].reverse() })
    expect(wrapper.get('.featured-carousel-title').text()).toContain('反转策略')
    expect(wrapper.get('.featured-carousel-position').text()).toBe('01/ 02')
    await wrapper.setProps({ strategies: strategies.slice(0, 1) })
    expect(wrapper.find('.featured-carousel-title').exists()).toBe(false)
    expect(wrapper.find('[data-test="focus-curve"]').exists()).toBe(false)
  })

  it('does not show previous metrics or request curves for failed results', async () => {
    const wrapper = mountAside('alpha')
    await wrapper.setProps({
      strategies: [{ ...strategies[0]!, item: { ...strategies[0]!.item, latest_attempt_status: 'failed' } }],
    })
    expect(wrapper.text()).toContain('最近回测失败')
    expect(wrapper.find('[data-test="focus-curve"]').exists()).toBe(false)
    expect(wrapper.find('.repository-featured-return').exists()).toBe(false)
  })

  it('handles loading and empty filters without stale links or selection actions', async () => {
    const wrapper = mountAside('alpha')
    await wrapper.setProps({ loading: true })
    expect(wrapper.get('[aria-label="研究聚焦：上一个策略"]').attributes('disabled')).toBeDefined()
    await wrapper.setProps({ strategies: [], activeName: '' })
    expect(wrapper.text()).toContain('正在载入目录')
    expect(wrapper.find('.repository-focus-start').exists()).toBe(false)
    await wrapper.setProps({ loading: false })
    expect(wrapper.text()).toContain('0 个策略符合条件')
    expect(wrapper.text()).toContain('调整筛选条件或关键词')
  })
})
