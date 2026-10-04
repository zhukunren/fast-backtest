import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import UserFacingMessage from './UserFacingMessage.vue'

describe('UserFacingMessage', () => {
  it.each([
    'v1-schema-v2/artifact_generations/current.json unavailable',
    'manifest sha256 mismatch: ' + 'a'.repeat(64),
    'task lease timeout',
  ])('keeps engineering details out of the initial message: %s', async (message) => {
    const wrapper = mount(UserFacingMessage, { props: { message } })
    expect(wrapper.text()).not.toContain(message)
    expect(wrapper.get('button').attributes('aria-expanded')).toBe('false')
    await wrapper.get('button').trigger('click')
    expect(wrapper.get('.message-technical-detail').text()).toBe(message)
    await wrapper.setProps({ message: '回测完成' })
    expect(wrapper.text()).toBe('回测完成')
    expect(wrapper.find('button').exists()).toBe(false)
    await wrapper.setProps({ message })
    expect(wrapper.find('.message-technical-detail').exists()).toBe(false)
  })

  it('preserves actionable research errors without adding disclosure controls', () => {
    const wrapper = mount(UserFacingMessage, { props: { message: '起始日期不能晚于截止日期。' } })
    expect(wrapper.text()).toBe('起始日期不能晚于截止日期。')
    expect(wrapper.find('button').exists()).toBe(false)
  })
})
