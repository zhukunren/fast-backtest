import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import {
  clearFinishedTask,
  registerTaskCompleted,
  registerTaskStarted,
  setTaskDrawerOpen,
} from '../stores/taskStore'
import TaskCenterDrawer from './TaskCenterDrawer.vue'

describe('TaskCenterDrawer', () => {
  beforeEach(() => {
    clearFinishedTask()
    setTaskDrawerOpen(false)
  })

  it('renders idle trigger button and opens drawer on click', async () => {
    const wrapper = mount(TaskCenterDrawer)
    expect(wrapper.get('.task-trigger-text').text()).toContain('任务')
    expect(wrapper.find('.task-drawer-panel').exists()).toBe(false)

    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.find('.task-drawer-panel').exists()).toBe(true)
    expect(wrapper.text()).toContain('回测任务中心')

    await wrapper.get('.task-close-btn').trigger('click')
    expect(wrapper.find('.task-drawer-panel').exists()).toBe(false)
  })

  it('displays running task status in trigger and inside drawer', async () => {
    registerTaskStarted('task-run-99', '多因子日频回测')
    const wrapper = mount(TaskCenterDrawer)

    expect(wrapper.get('.task-center-trigger').classes()).toContain('is-running')
    expect(wrapper.get('.task-trigger-text').text()).toContain('回测中')

    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.text()).toContain('多因子日频回测')
    expect(wrapper.find('.task-current-card').exists()).toBe(true)

    registerTaskCompleted('task-run-99', true, '回测已完成')
  })
})
