import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { LibraryCatalogResponse } from '../../types/library'
import { fetchLibraryCatalog } from '../../api/strategies'
import ResearchOverviewPage from './ResearchOverviewPage.vue'

vi.mock('../../api/strategies', () => ({ fetchLibraryCatalog: vi.fn() }))
const catalog: LibraryCatalogResponse = {
  overview: { total: 3, cached: 2, completed: 2, positive: 1, latest_timestamp: '2026-11-26' },
  filters: { families: [], statuses: [], styles: [{ label: '趋势', value: 'trend', count: 2 }] },
  items: [
    {
      name: 'failed',
      title: '失败的运行',
      timestamp: '2026-11-26',
      status: 'completed',
      latest_attempt_status: 'failed',
      cum_return: 5,
    },
    {
      name: 'recent',
      title: '最近策略',
      timestamp: '2026-11-25',
      status: 'completed',
      ann_return: 0.12,
      sparkline: [1, 1.12],
    },
    {
      name: 'older',
      title: '上一策略',
      timestamp: '20261124',
      status: 'completed',
      ann_return: -0.05,
      sparkline: [1, 0.95],
    },
  ],
}
afterEach(() => vi.clearAllMocks())
describe('research overview', () => {
  it('uses dated valid runs for snapshots and keeps whole-library status counts', async () => {
    vi.mocked(fetchLibraryCatalog).mockResolvedValueOnce(catalog)
    const wrapper = mount(ResearchOverviewPage)
    expect(wrapper.get('[data-stat="total"] dd').text()).toBe('—')
    await flushPromises()
    expect(wrapper.get('[data-stat="total"] dd').text()).toBe('3')
    expect(wrapper.get('[data-stat="ready"] dd').text()).toContain('66.7%')
    expect(wrapper.get('[data-stat="attention"] dd').text()).toBe('1')
    const entries = wrapper.findAll('.activity-runs button')
    expect(entries).toHaveLength(2)
    expect(wrapper.get('.run-snapshot h3').text()).toBe('最近策略')
    await entries[1]!.trigger('click')
    expect(wrapper.get('.run-snapshot h3').text()).toBe('上一策略')
    expect(wrapper.get('.run-snapshot a').attributes('href')).toBe('/strategies/older?returnTo=%2F')
    expect(wrapper.get('.overview-styles a').attributes('href')).toBe('/strategies?style=trend')
    expect(fetchLibraryCatalog).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('distinguishes a failed request from an empty catalog and retries', async () => {
    vi.mocked(fetchLibraryCatalog)
      .mockRejectedValueOnce(new Error('目录服务不可用'))
      .mockResolvedValueOnce({
        ...catalog,
        items: [],
        filters: { families: [], statuses: [] },
        overview: { ...catalog.overview, total: 0, latest_timestamp: null },
      })
    const wrapper = mount(ResearchOverviewPage)
    await flushPromises()
    expect(wrapper.get('[data-stat="ready"] dd').text()).toBe('—')
    expect(wrapper.find('.run-snapshot a').exists()).toBe(false)
    await wrapper.get('.overview-error button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-stat="total"] dd').text()).toBe('0')
    expect(wrapper.find('.overview-error').exists()).toBe(false)
    expect(wrapper.find('.run-snapshot a').exists()).toBe(false)
    wrapper.unmount()
  })
})
