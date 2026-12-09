import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import BacktestHistoryPanel from './BacktestHistoryPanel.vue'
import { fetchGeneration, fetchGenerationHistory, type GenerationDetail } from '../../../api/research'
vi.mock('../../../api/research', () => ({ fetchGeneration: vi.fn(), fetchGenerationHistory: vi.fn() }))
const item = (id: string): GenerationDetail => ({
  generation_id: id,
  run_id: id,
  timestamp: '2024-02-01T12:00:00',
  status: 'available',
  start: '2024-01-02',
  end: '2024-01-04',
  source_hash: 'a',
  data_hash: '',
  engine: 'slot',
  parameters: {},
  curve: { dates: ['2024-01-02', '2024-01-03', '2024-01-04'], net_value: [1, 1.1, 1.05] },
})
beforeEach(() => {
  vi.mocked(fetchGenerationHistory).mockReset()
  vi.mocked(fetchGeneration).mockReset()
  vi.mocked(fetchGenerationHistory).mockResolvedValue({
    current: 'new',
    items: [item('new'), item('old')],
    invalid_count: 0,
  })
  vi.mocked(fetchGeneration).mockImplementation(async (_, id) => item(id))
})
const mountPanel = () =>
  mount(BacktestHistoryPanel, { props: { name: 'alpha' }, global: { stubs: { ResearchLineChart: true } } })
describe('backtest history', () => {
  it('loads on demand and compares fixed versions without mutating the current result', async () => {
    const wrapper = mountPanel()
    expect(fetchGenerationHistory).not.toHaveBeenCalled()
    await wrapper.get('.history-heading').trigger('click')
    await flushPromises()
    expect(fetchGeneration).toHaveBeenCalledWith('alpha', 'old', expect.any(AbortSignal))
    expect(fetchGeneration).toHaveBeenCalledWith('alpha', 'new', expect.any(AbortSignal))
    expect(wrapper.text()).toContain('5.00%')
    expect(wrapper.text()).toContain('无法确认两次行情输入相同')
    await wrapper.get('[aria-label="参考回测版本"]').setValue('new')
    await flushPromises()
    expect(wrapper.text()).toContain('请选择两个不同')
    expect(wrapper.findComponent({ name: 'ResearchLineChart' }).exists()).toBe(false)
  })
  it('explains why a single result cannot be compared', async () => {
    vi.mocked(fetchGenerationHistory).mockResolvedValue({ current: 'only', items: [item('only')], invalid_count: 0 })
    const wrapper = mountPanel()
    await wrapper.get('.history-heading').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('目前只有一次可比较的回测')
    expect(fetchGeneration).not.toHaveBeenCalled()
  })
})
