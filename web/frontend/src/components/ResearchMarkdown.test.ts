import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ResearchMarkdown from './ResearchMarkdown.vue'

describe('research answer rendering', () => {
  it('renders tables, formatting and evidence without executing HTML or unsafe links', async () => {
    const wrapper = mount(ResearchMarkdown, {
      props: {
        text: '# 分析\n**结论**\n<script>alert(1)</script>\n[危险](javascript:alert)\n[报告](https://example.com/report)\n| 股票 | 日期 |\n| --- | --- |\n| 300001.SZ | 2026-10-16 |\n```python\nprint("hello")\n```',
      },
    })
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.findAll('a')).toHaveLength(1)
    expect(wrapper.get('a').attributes('rel')).toBe('noopener noreferrer')
    expect(wrapper.get('strong').text()).toBe('结论')
    expect(wrapper.findAll('tbody td')).toHaveLength(2)
    expect(wrapper.get('pre code').text()).toBe('print("hello")')
    await wrapper.get('tbody td button').trigger('click')
    expect(wrapper.emitted('locate')?.[0]).toEqual([{ kind: 'stock', value: '300001.SZ' }])
  })
})
