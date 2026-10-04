import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import StockDrilldownDrawer from './StockDrilldownDrawer.vue'
import { fetchStockHistory } from '../../../api/research'
vi.mock('../../../api/research', () => ({ fetchStockHistory: vi.fn() }))
const result = {
  generation_id: 'old-result',
  symbol: '300001.SZ',
  price_adjustment: 'source_native',
  data_as_of: '2024-02-08',
  data_hash: '',
  bars: [],
  executions: [{ date: '2024-01-02', side: 'buy', price: 10, shares: 100, source: '策略' }],
}
const selection = { symbol: '300001.SZ', generation: 'old-result', date: '2024-01-02' }
const mountDrawer = () =>
  mount(StockDrilldownDrawer, {
    attachTo: document.body,
    props: { name: 'alpha', selection: null },
    global: { stubs: { teleport: true, StockPriceChart: true } },
  })
beforeEach(() => {
  vi.mocked(fetchStockHistory).mockReset()
  vi.mocked(fetchStockHistory).mockResolvedValue(result as never)
})
describe('stock drilldown', () => {
  it('pins the clicked generation, retains fills without prices and restores focus on close', async () => {
    const trigger = document.createElement('button')
    document.body.append(trigger)
    trigger.focus()
    const wrapper = mountDrawer()
    await wrapper.setProps({ selection })
    await flushPromises()
    expect(fetchStockHistory).toHaveBeenCalledWith(
      'alpha',
      'old-result',
      '300001.SZ',
      '2023-07-06',
      '2024-02-01',
      expect.any(AbortSignal),
    )
    expect(wrapper.text()).toContain('本地行情在此区间没有')
    expect(wrapper.text()).toContain('B 买入')
    expect(document.body.style.overflow).toBe('hidden')
    await wrapper.get('[role="dialog"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.emitted('close')).toHaveLength(1)
    await wrapper.setProps({ selection: null })
    expect(document.activeElement).toBe(trigger)
    expect(document.body.style.overflow).not.toBe('hidden')
  })
  it('aborts stale requests when choosing another security and when closing', async () => {
    vi.mocked(fetchStockHistory).mockImplementation(() => new Promise(() => {}))
    const wrapper = mountDrawer()
    await wrapper.setProps({ selection })
    const firstSignal = vi.mocked(fetchStockHistory).mock.calls[0]![5]!
    await wrapper.setProps({ selection: { ...selection, symbol: '300002.SZ' } })
    expect(firstSignal.aborted).toBe(true)
    const secondSignal = vi.mocked(fetchStockHistory).mock.calls[1]![5]!
    await wrapper.setProps({ selection: null })
    expect(secondSignal.aborted).toBe(true)
  })
  it('shows actionable error and rejects reversed ranges before fetching', async () => {
    vi.mocked(fetchStockHistory).mockRejectedValue(new Error('本地行情暂不可用'))
    const wrapper = mountDrawer()
    await wrapper.setProps({ selection })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('本地行情暂不可用')
    await wrapper.get('[aria-label="K线起始日期"]').setValue('2024-02-02')
    await wrapper.get('[aria-label="K线截止日期"]').setValue('2024-01-01')
    await wrapper.get('form').trigger('submit')
    expect(fetchStockHistory).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[role="alert"]').text()).toContain('有效的起止日期')
  })
})
