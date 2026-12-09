import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { StrategyLibraryItem } from '../../../types/library'
import StrategyPreviewPanel from './StrategyPreviewPanel.vue'

const libraryApi = vi.hoisted(() => ({
  fetchLibraryNetValue: vi.fn(),
  fetchLibraryDetail: vi.fn(),
}))

vi.mock('../../../api/strategies', () => libraryApi)

const mockItem: StrategyLibraryItem = {
  name: 'beta_trend',
  title: 'Beta 趋势追踪',
  summary: '基于多因子动量与均线过滤的趋势跟踪。',
  style_label: '动量',
  portfolio_label: '动态持仓',
  family_label: '趋势家族',
  status: 'completed',
  status_label: '已完成',
  start_time: '20240101',
  end_time: '20241231',
  cum_return: 0.3245,
  ann_return: 0.2812,
  max_drawdown: -0.1123,
  sharpe: 1.85,
  win_rate: 0.625,
  trade_count: 48,
  sparkline: [1, 1.05, 1.12, 1.08, 1.32],
}

describe('StrategyPreviewPanel', () => {
  beforeEach(() => {
    libraryApi.fetchLibraryDetail.mockResolvedValue({
      catalog_entry: { buy_logic: '真实接口返回的买入条件', sell_logic: '真实接口返回的卖出条件' },
    })
    libraryApi.fetchLibraryNetValue.mockResolvedValue({
      dates: ['2024-01-02', '2024-06-30', '2024-12-31'],
      net_value: [1.0, 1.15, 1.32],
    })
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('renders strategy preview details and metrics', async () => {
    const wrapper = mount(StrategyPreviewPanel, {
      props: {
        item: mockItem,
        detailHref: '/strategies/beta_trend',
      },
    })

    expect(wrapper.get('.preview-title').text()).toBe('Beta 趋势追踪')
    expect(wrapper.get('.preview-code-row code').text()).toBe('beta_trend')
    expect(wrapper.text()).toContain('+32.45%')
    expect(wrapper.text()).toContain('+28.12%')
    expect(wrapper.text()).toContain('-11.23%')
    expect(wrapper.text()).toContain('1.85')
    expect(wrapper.text()).toContain('62.50%')
    expect(wrapper.text()).toContain('48')

    await flushPromises()
    expect(libraryApi.fetchLibraryNetValue).toHaveBeenCalledWith('beta_trend', expect.any(AbortSignal))
    expect(wrapper.find('.preview-svg-chart').exists()).toBe(true)
    expect(wrapper.text()).toContain('真实接口返回的买入条件')
    expect(wrapper.text()).toContain('真实接口返回的卖出条件')
  })

  it('emits events on user interactions', async () => {
    const wrapper = mount(StrategyPreviewPanel, {
      props: {
        item: mockItem,
        selectedForCompare: false,
        detailHref: '/strategies/beta_trend',
      },
    })

    await wrapper.get('.preview-close-button').trigger('click')
    expect(wrapper.emitted('close')).toBeTruthy()

    const actionButtons = wrapper.findAll('.preview-action-btn')
    // First action button is run
    await actionButtons[0].trigger('click')
    expect(wrapper.emitted('run')).toEqual([['beta_trend']])

    // Second action button is toggleCompare
    await actionButtons[1].trigger('click')
    expect(wrapper.emitted('toggleCompare')).toEqual([['beta_trend']])

    await wrapper.get('.preview-primary-btn').trigger('click')
    expect(wrapper.emitted('openDetail')).toEqual([['beta_trend']])
  })

  it('does not request or display result metrics for a definition-only strategy', async () => {
    const wrapper = mount(StrategyPreviewPanel, {
      props: {
        item: { ...mockItem, status: 'idle', cache_status: 'missing' },
        detailHref: '/strategies/beta_trend',
        embedded: true,
      },
    })
    await flushPromises()
    expect(libraryApi.fetchLibraryNetValue).not.toHaveBeenCalled()
    expect(wrapper.find('.preview-svg-chart').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('+32.45%')
    expect(wrapper.text()).toContain('真实接口返回的买入条件')
    wrapper.unmount()
  })

  it('shows a curve failure with retry instead of silently substituting an old sparkline', async () => {
    libraryApi.fetchLibraryNetValue.mockRejectedValueOnce(new Error('结果服务暂不可用'))
    const wrapper = mount(StrategyPreviewPanel, { props: { item: mockItem, detailHref: '/strategies/beta_trend' } })
    await flushPromises()
    expect(wrapper.get('.preview-chart-error').text()).toContain('结果服务暂不可用')
    expect(wrapper.find('.preview-svg-chart').exists()).toBe(false)
    await wrapper.get('.preview-chart-error button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.preview-chart-error').exists()).toBe(false)
    expect(wrapper.find('.preview-svg-chart').exists()).toBe(true)
    wrapper.unmount()
  })
})
