import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ChartIntervalPanel from './ChartIntervalPanel.vue'

const props = {
  dates: ['2025-01-03', '2025-01-06', '2025-01-07'],
  values: [1, 1.1, 0.99],
  range: { startIndex: 0, endIndex: 2 },
  status: '',
}

describe('ChartIntervalPanel', () => {
  it('reports drawdown and return from the selected interval and maps weekends to actual trading days', async () => {
    const wrapper = mount(ChartIntervalPanel, { props })
    expect(wrapper.get('[aria-label="区间分析结果"]').text()).toContain('-1.00%')
    expect(wrapper.get('[aria-label="区间分析结果"]').text()).toContain('-10.00%')
    await wrapper.get('[aria-label="分析起始日期"]').setValue('2025-01-04')
    await wrapper.get('[aria-label="分析截止日期"]').setValue('2025-01-07')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('select')).toEqual([[{ startIndex: 1, endIndex: 2 }]])
    await wrapper.setProps({ range: { startIndex: 1, endIndex: 2 } })
    expect(wrapper.get('[aria-label="分析起始日期"]').element).toHaveProperty('value', '2025-01-06')
    expect(wrapper.get('.analysis-value-change').text()).toBe('1.1000 → 0.9900')
  })

  it('rejects reversed dates and intervals without two data points without changing the selection', async () => {
    const wrapper = mount(ChartIntervalPanel, { props })
    await wrapper.get('[aria-label="分析起始日期"]').setValue('2025-01-07')
    await wrapper.get('[aria-label="分析截止日期"]').setValue('2025-01-03')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('截止日期必须晚于')
    await wrapper.get('[aria-label="分析起始日期"]').setValue('2025-01-04')
    await wrapper.get('[aria-label="分析截止日期"]').setValue('2025-01-05')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('至少需要两个')
    expect(wrapper.emitted('select')).toBeUndefined()
  })
})
