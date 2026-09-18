import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import { applyTheme } from '../stores/themeStore'
import ThemeToggle from './ThemeToggle.vue'

describe('ThemeToggle', () => {
  beforeEach(() => {
    applyTheme('light')
  })

  it('renders correctly and toggles theme on click', async () => {
    const wrapper = mount(ThemeToggle)
    expect(wrapper.text()).toContain('浅色模式')

    await wrapper.trigger('click')
    expect(wrapper.text()).toContain('深色模式')

    await wrapper.trigger('click')
    expect(wrapper.text()).toContain('浅色模式')
  })
})
