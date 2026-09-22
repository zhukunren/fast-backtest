import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import HistoricalScenarioPanel from './HistoricalScenarioPanel.vue'
import { scenarioCoverage } from '../utils/historicalScenarios'
describe('historical scenarios', () => {
  it('distinguishes complete, partial and missing coverage without fabricating dates', () => {
    expect(scenarioCoverage(['20240102', '20240208'], '2024-01-02', '2024-02-08').label).toBe('完整覆盖')
    expect(scenarioCoverage(['2024-01-08', '2024-02-08'], '2024-01-02', '2024-02-08').label).toBe('部分覆盖')
    expect(scenarioCoverage(['2025-01-02', '2025-01-03'], '2024-01-02', '2024-02-08').available).toBe(false)
  })
  it('disables unavailable presets and selects actual covered indices', async () => {
    const wrapper = mount(HistoricalScenarioPanel, { props: { dates: ['2024-01-08', '2024-02-08', '2024-02-09'] } })
    expect(wrapper.get('[aria-label="2015 杠杆牛转熊，无足够数据"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[aria-label="2024 微盘流动性冲击，部分覆盖"]').trigger('click')
    expect(wrapper.emitted('select')?.[0]?.[0]).toMatchObject({ startIndex: 0, endIndex: 1 })
  })
})
