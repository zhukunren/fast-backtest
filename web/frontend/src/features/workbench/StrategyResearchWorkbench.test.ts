import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { LibraryCatalogResponse } from '../../types/library'

const strategiesApi = vi.hoisted(() => ({
  fetchLibraryCatalog: vi.fn(),
}))

vi.mock('../../api/strategies', () => strategiesApi)
vi.mock('../detail/StrategyDetailPage.vue', () => ({
  default: {
    name: 'StrategyDetailPage',
    props: { name: String, returnTo: String, workbenchMode: Boolean },
    emits: ['page-title'],
    template: '<section data-test="detail-stage" :data-name="name" :data-workbench="String(Boolean(workbenchMode))" />',
  },
}))
vi.mock('../catalog/StrategyLibraryPage.vue', () => ({
  default: {
    name: 'StrategyLibraryPage',
    props: { showCompare: Boolean },
    template: '<section data-test="catalog-stage" :data-show-compare="String(Boolean(showCompare))" />',
  },
}))

import StrategyResearchWorkbench from './StrategyResearchWorkbench.vue'
import { useResearchPreferences } from '../../stores/researchPreferences'

const mockCatalog: LibraryCatalogResponse = {
  overview: {
    total: 3,
    cached: 2,
    completed: 2,
    waiting: 1,
    positive: 1,
    latest_timestamp: '2025-07-01',
  },
  filters: {
    families: [],
    styles: [
      { label: '全部风格', value: 'all', count: 3 },
      { label: '动量型', value: 'momentum', count: 2 },
      { label: '反转型', value: 'reversal', count: 1 },
    ],
    statuses: [
      { label: '全部状态', value: 'all', count: 3 },
      { label: '已完成', value: 'completed', count: 2 },
      { label: '待回测', value: 'waiting', count: 1 },
    ],
  },
  items: [
    {
      name: 'beta_idle',
      title: 'Beta 待回测',
      summary: '等待运行的反转策略',
      style: 'reversal',
      style_label: '反转型',
      status: 'waiting',
      status_label: '待回测',
      cum_return: null,
      max_drawdown: null,
      timestamp: '2025-07-01',
    },
    {
      name: 'alpha_mom',
      title: 'Alpha 动量',
      summary: '趋势动量突破策略',
      style: 'momentum',
      style_label: '动量型',
      status: 'completed',
      status_label: '已完成',
      cum_return: 0.32,
      ann_return: 0.18,
      max_drawdown: -0.09,
      sharpe: 1.65,
      sparkline: [1, 1.08, 1.15, 1.32],
      timestamp: '2025-06-30',
    },
    {
      name: 'gamma_val',
      title: 'Gamma 稳健',
      summary: '低波质量红利策略',
      style: 'momentum',
      style_label: '动量型',
      status: 'completed',
      status_label: '已完成',
      cum_return: -0.04,
      ann_return: -0.02,
      max_drawdown: -0.05,
      sharpe: 0.9,
      sparkline: [1, 0.99, 0.96],
      timestamp: '2025-06-28',
    },
  ],
}

beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
  window.history.replaceState({}, '', '/strategies')
  document.body.innerHTML = ''
  strategiesApi.fetchLibraryCatalog.mockResolvedValue(mockCatalog)
  const prefs = useResearchPreferences()
  for (const name of [...prefs.favorites.value]) {
    prefs.toggleFavorite(name)
  }
})

afterEach(() => {
  document.body.innerHTML = ''
})

describe('StrategyResearchWorkbench', () => {
  it('auto-selects the top ready strategy on entry so strategy detail opens in zero clicks', async () => {
    const wrapper = mount(StrategyResearchWorkbench, { attachTo: document.body })
    await flushPromises()

    const detail = wrapper.get('[data-test="detail-stage"]')
    expect(detail.attributes('data-name')).toBe('alpha_mom')
    expect(detail.attributes('data-workbench')).toBe('true')
    expect(wrapper.get('.workbench-rail-item.is-active').attributes('data-strategy')).toBe('alpha_mom')
    expect(wrapper.get('.workbench-rail-count').text()).toBe('3')

    wrapper.getComponent({ name: 'StrategyDetailPage' }).vm.$emit('page-title', {
      name: 'alpha_mom',
      title: 'Alpha 动量',
    })
    expect(wrapper.emitted('page-title')).toEqual([[{ name: 'alpha_mom', title: 'Alpha 动量' }]])
    wrapper.unmount()
  })

  it('switches strategy in-place from the left rail, supports stepping, and updates the URL', async () => {
    const wrapper = mount(StrategyResearchWorkbench, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('.workbench-rail-item[data-strategy="gamma_val"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="detail-stage"]').attributes('data-name')).toBe('gamma_val')
    expect(window.location.pathname).toBe('/strategies/gamma_val')

    await wrapper.get('button[aria-label="下一个策略"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="detail-stage"]').attributes('data-name')).toBe('beta_idle')

    await wrapper.get('button[aria-label="上一个策略"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="detail-stage"]').attributes('data-name')).toBe('gamma_val')
    wrapper.unmount()
  })

  it('filters by search, style, status, favorites, sorts, and focuses search on slash key', async () => {
    const prefs = useResearchPreferences()
    prefs.toggleFavorite('gamma_val')

    const wrapper = mount(StrategyResearchWorkbench, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('select[aria-label="侧栏策略风格"]').setValue('reversal')
    expect(wrapper.findAll('.workbench-rail-item').map((el) => el.attributes('data-strategy'))).toEqual(['beta_idle'])
    expect(wrapper.get('.workbench-rail-count').text()).toBe('1/3')

    await wrapper.get('.workbench-rail-clear').trigger('click')
    expect(wrapper.findAll('.workbench-rail-item')).toHaveLength(3)

    await wrapper.get('select[aria-label="侧栏结果状态"]').setValue('completed')
    expect(wrapper.findAll('.workbench-rail-item')).toHaveLength(2)

    await wrapper.get('.workbench-rail-fav-btn').trigger('click')
    expect(wrapper.findAll('.workbench-rail-item').map((el) => el.attributes('data-strategy'))).toEqual(['gamma_val'])

    await wrapper.get('.workbench-rail-clear').trigger('click')
    await wrapper.get('select[aria-label="侧栏策略排序"]').setValue('name')
    await wrapper.get('input[type="search"]').setValue('不存在的策略')
    expect(wrapper.text()).toContain('没有匹配的策略')

    await wrapper.get('.workbench-rail-empty .workbench-rail-retry').trigger('click')
    expect(wrapper.findAll('.workbench-rail-item')).toHaveLength(3)

    const input = wrapper.get('input[type="search"]').element as HTMLInputElement
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '/', cancelable: true }))
    await flushPromises()
    expect(document.activeElement).toBe(input)
    wrapper.unmount()
  })

  it('collapses and persists the left rail, toggles full catalog mode, and handles mobile drawer escape', async () => {
    const wrapper = mount(StrategyResearchWorkbench, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('button[aria-label="收起策略列表"]').trigger('click')
    expect(wrapper.classes()).toContain('is-rail-collapsed')
    expect(window.localStorage.getItem('strategy-workbench:rail-collapsed')).toBe('1')

    await wrapper.get('.workbench-stage-toggle.workbench-mobile-only').trigger('click')
    expect(wrapper.classes()).toContain('is-drawer-open')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.classes()).not.toContain('is-drawer-open')

    await wrapper.get('.workbench-stage-catalog-btn').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="catalog-stage"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="catalog-stage"]').attributes('data-show-compare')).toBe('false')
    expect(window.location.search).toBe('?view=catalog')

    await wrapper.get('.workbench-back-btn').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="detail-stage"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('recovers from catalog load failure and shows empty state when catalog has no items', async () => {
    strategiesApi.fetchLibraryCatalog.mockRejectedValueOnce(new Error('目录服务暂不可用')).mockResolvedValueOnce({
      overview: { total: 0, cached: 0, completed: 0, waiting: 0, positive: 0 },
      filters: { families: [], statuses: [] },
      items: [],
    })

    const wrapper = mount(StrategyResearchWorkbench, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.text()).toContain('策略目录加载失败')

    await wrapper.get('.workbench-rail-empty .workbench-rail-retry').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('当前暂无可研究的策略')
    wrapper.unmount()
  })

  it('supports J/K keyboard stepping between strategies and clears search via clear button or Escape', async () => {
    const wrapper = mount(StrategyResearchWorkbench, { attachTo: document.body })
    await flushPromises()

    const orderedNames = wrapper.findAll('.workbench-rail-item').map((el) => el.attributes('data-strategy'))
    expect(orderedNames).toEqual(['alpha_mom', 'gamma_val', 'beta_idle'])
    expect(wrapper.get('[data-test="detail-stage"]').attributes('data-name')).toBe('alpha_mom')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'j', cancelable: true }))
    await flushPromises()
    expect(wrapper.get('[data-test="detail-stage"]').attributes('data-name')).toBe('gamma_val')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', cancelable: true }))
    await flushPromises()
    expect(wrapper.get('[data-test="detail-stage"]').attributes('data-name')).toBe('alpha_mom')

    const searchInput = wrapper.get('input[type="search"]')
    await searchInput.setValue('Beta')
    await flushPromises()
    expect(wrapper.findAll('.workbench-rail-item').map((el) => el.attributes('data-strategy'))).toEqual(['beta_idle'])
    const clearBtn = wrapper.get('button[aria-label="清空搜索"]')
    await clearBtn.trigger('click')
    await flushPromises()
    expect((searchInput.element as HTMLInputElement).value).toBe('')
    expect(wrapper.find('button[aria-label="清空搜索"]').exists()).toBe(false)
    expect(wrapper.findAll('.workbench-rail-item')).toHaveLength(3)

    await searchInput.setValue('Alpha')
    await flushPromises()
    expect(wrapper.findAll('.workbench-rail-item').map((el) => el.attributes('data-strategy'))).toEqual(['alpha_mom'])
    await searchInput.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect((searchInput.element as HTMLInputElement).value).toBe('')
    expect(wrapper.findAll('.workbench-rail-item')).toHaveLength(3)

    wrapper.unmount()
  })
})
