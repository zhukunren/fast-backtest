import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import {
  clearFinishedTask,
  registerTaskCompleted,
  registerTaskStarted,
  setTaskDrawerOpen,
  syncCacheExportTask,
} from '../stores/taskStore'
import TaskCenterDrawer from './TaskCenterDrawer.vue'

describe('TaskCenterDrawer', () => {
  it('shows shared export progress and per-strategy details in the task center', async () => {
    const task = {
      taskId: 'export-drawer',
      strategyName: 'trend',
      progress: {
        task_id: 'export-drawer',
        running: true,
        status: 'running',
        total: 1,
        completed: 0,
        elapsed_sec: 18,
        results: [],
      },
    }
    syncCacheExportTask(task)
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })
    expect(wrapper.get('.task-trigger-text').text()).toContain('导出中')
    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.get('[aria-label="缓存导出任务"]').classes()).toContain('is-compact')
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('耗时 18.0 秒')
    syncCacheExportTask({
      ...task,
      progress: {
        ...task.progress,
        running: false,
        completed: 1,
        status: 'completed',
        results: [{ name: 'trend', status: 'completed', duration_sec: 40 }],
      },
    })
    await wrapper.vm.$nextTick()
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('缓存导出完成')
    expect(wrapper.get('[aria-label="策略执行结果"]').text()).toContain('耗时 40.0 秒')
    expect(wrapper.get('[aria-label="缓存导出任务进度"]').attributes('aria-valuenow')).toBe('100')
  })

  beforeEach(() => {
    clearFinishedTask()
    setTaskDrawerOpen(false)
  })

  it('renders idle trigger button and opens drawer on click', async () => {
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })
    expect(wrapper.get('.task-trigger-text').text()).toContain('任务')
    expect(wrapper.find('.task-drawer-panel').exists()).toBe(false)

    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.find('.task-drawer-panel').exists()).toBe(true)
    expect(wrapper.text()).toContain('研究任务中心')

    await wrapper.get('.task-close-btn').trigger('click')
    expect(wrapper.find('.task-drawer-panel').exists()).toBe(false)
  })

  it('displays running task status in trigger and inside drawer', async () => {
    registerTaskStarted('task-run-99', '多因子日频回测')
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })

    expect(wrapper.get('.task-center-trigger').classes()).toContain('is-running')
    expect(wrapper.get('.task-trigger-text').text()).toContain('回测中')

    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.text()).toContain('多因子日频回测')
    expect(wrapper.find('.task-current-card').exists()).toBe(true)

    registerTaskCompleted('task-run-99', true, '回测已完成')
  })
})
