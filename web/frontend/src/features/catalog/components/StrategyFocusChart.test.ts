import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import StrategyFocusChart from './StrategyFocusChart.vue'
import type { NetValuePayload } from '../../../types/library'

const api = vi.hoisted(() => ({ fetchLibraryNetValue: vi.fn() }))
vi.mock('../../../api/strategies', () => api)
const data: NetValuePayload = { dates: ['2025-01-02', '2025-01-03', '2025-01-06'], net_value: [1, 1.05, 1.12] }
beforeEach(() => api.fetchLibraryNetValue.mockReset())

describe('StrategyFocusChart', () => {
  it('loads real NAV dates and lets the reader inspect individual values', async () => {
    api.fetchLibraryNetValue.mockResolvedValue(data)
    const wrapper = mount(StrategyFocusChart, { props: { item: { name: 'alpha', title: '趋势策略' } } })
    await flushPromises()
    expect(wrapper.get('.focus-nav-readout').text()).toContain('2025-01-06')
    expect(wrapper.get('.focus-nav-readout').text()).toContain('1.1200')
    await wrapper.get('input[type=range]').setValue('1')
    expect(wrapper.get('.focus-nav-readout').text()).toContain('2025-01-03')
    expect(wrapper.get('.focus-nav-readout').text()).toContain('1.0500')
    const signal = api.fetchLibraryNetValue.mock.calls[0]![1] as AbortSignal
    wrapper.unmount()
    expect(signal.aborted).toBe(true)
  })

  it('selects an area with the pointer and includes the first trading day in full-period statistics', async () => {
    api.fetchLibraryNetValue.mockResolvedValue({ ...data, net_value: [0.9, 0.95, 0.99] })
    const wrapper = mount(StrategyFocusChart, { props: { item: { name: 'alpha' } } })
    await flushPromises()
    const svg = wrapper.get('svg[role="img"]')
    vi.spyOn(svg.element, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 320, 190))
    await svg.trigger('pointerdown', { button: 0, pointerId: 1, clientX: 312, clientY: 150 })
    await svg.trigger('pointermove', { pointerId: 1, clientX: 8, clientY: 50 })
    expect(wrapper.get('.focus-nav-selection').attributes('height')).toBe('100')
    await svg.trigger('pointerup', { button: 0, pointerId: 1, clientX: 8, clientY: 50 })
    expect(wrapper.get('[aria-label="框选区间统计"]').text()).toContain('-1.00%')
    expect(wrapper.get('[aria-label="框选区间统计"]').text()).toContain('-10.00%')
    expect(wrapper.get('[aria-label="框选区间统计"]').text()).toContain('3 个交易日')
    await svg.trigger('contextmenu')
    expect(wrapper.find('[aria-label="框选区间统计"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('does not let a slower previous strategy overwrite the current curve', async () => {
    let resolveOld!: (value: NetValuePayload) => void
    api.fetchLibraryNetValue.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOld = resolve
        }),
    )
    api.fetchLibraryNetValue.mockResolvedValueOnce({ dates: data.dates, net_value: [1, 0.98, 0.95] })
    const wrapper = mount(StrategyFocusChart, { props: { item: { name: 'alpha' } } })
    const signal = api.fetchLibraryNetValue.mock.calls[0]![1] as AbortSignal
    await wrapper.setProps({ item: { name: 'beta' } })
    await flushPromises()
    resolveOld(data)
    await flushPromises()
    expect(signal.aborted).toBe(true)
    expect(wrapper.get('.focus-nav-readout').text()).toContain('0.9500')
    expect(wrapper.get('svg').attributes('aria-label')).toBe('beta净值走势')
    wrapper.unmount()
  })

  it('shows a retryable error for invalid date/value alignment', async () => {
    api.fetchLibraryNetValue.mockResolvedValueOnce({ dates: data.dates, net_value: [1, 1.1] })
    const wrapper = mount(StrategyFocusChart, { props: { item: { name: 'alpha' } } })
    await flushPromises()
    expect(wrapper.find('svg').exists()).toBe(false)
    expect(wrapper.text()).toContain('净值数据不完整')
    api.fetchLibraryNetValue.mockResolvedValueOnce(data)
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('svg').exists()).toBe(true)
    wrapper.unmount()
  })
})
