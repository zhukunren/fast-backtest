import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import SavedResearchViews from './SavedResearchViews.vue'
import FavoriteStrategyButton from './FavoriteStrategyButton.vue'

describe('saved research', () => {
  it('restores named filters after remounting, updates matching names and removes saved records', async () => {
    let wrapper = mount(SavedResearchViews, { props: { kind: 'filters', values: { q: '动量', sort: 'return_desc' } } })
    await wrapper.get('.saved-research-toggle').trigger('click')
    await wrapper.get('input').setValue('趋势观察')
    await wrapper.get('form').trigger('submit')
    wrapper.unmount()
    wrapper = mount(SavedResearchViews, { props: { kind: 'filters', values: { q: '低波动' } } })
    await wrapper.get('.saved-research-toggle').trigger('click')
    await wrapper.get('li button').trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual([{ q: '动量', sort: 'return_desc' }])
    await wrapper.get('input').setValue('趋势观察')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.findAll('li')).toHaveLength(1)
    await wrapper.get('li button[aria-label]').trigger('click')
    expect(wrapper.findAll('li')).toHaveLength(0)
  })
  it('persists attention across remounts and allows removing it', async () => {
    let wrapper = mount(FavoriteStrategyButton, { props: { name: 'alpha', title: '动量' } })
    await wrapper.get('button').trigger('click')
    wrapper.unmount()
    wrapper = mount(FavoriteStrategyButton, { props: { name: 'alpha', title: '动量' } })
    expect(wrapper.get('button').attributes('aria-pressed')).toBe('true')
    await wrapper.get('button').trigger('click')
    expect(wrapper.get('button').attributes('aria-pressed')).toBe('false')
  })
})
