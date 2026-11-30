import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { trackBacktest, workspaceTasks, taskNotices } from '../stores/workspaceTasks'
import * as backtestApi from '../api/backtest'
import {
  cacheExportHistory,
  refreshCacheExportTask,
  stopCacheExportTracking,
  trackCacheExportTask,
} from '../stores/cacheExportStore'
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
    trackCacheExportTask('run', task.strategyName, task.progress)
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })
    expect(wrapper.get('.task-trigger-text').text()).toContain('导出中')
    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.get('[aria-label="缓存导出任务"]').classes()).toContain('is-compact')
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('耗时 18.0 秒')
    vi.spyOn(backtestApi, 'fetchBacktestStatus').mockResolvedValueOnce({
      ...task.progress,
      running: false,
      completed: 1,
      status: 'completed',
      results: [{ name: 'trend', status: 'completed', duration_sec: 40 }],
    })
    await refreshCacheExportTask('run')
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('缓存导出完成')
    expect(wrapper.get('[aria-label="策略执行结果"]').text()).toContain('耗时 40.0 秒')
    expect(wrapper.get('[aria-label="缓存导出任务进度"]').attributes('aria-valuenow')).toBe('100')
    await wrapper.get('.task-clear-btn').trigger('click')
    expect(wrapper.find('.task-current-card').exists()).toBe(false)
    expect(wrapper.get('.task-history-item').text()).toContain('trend · 缓存导出')
    expect(wrapper.get('.task-history-item .history-badge').text()).toBe('成功')
  })

  afterEach(stopCacheExportTracking)

  beforeEach(() => {
    cacheExportHistory.value = []
    workspaceTasks.value = []
    taskNotices.value = []
  })

  it('distinguishes queued, resource waiting, unmet, failed and completed tasks', async () => {
    workspaceTasks.value = [
      { id: 'queued', kind: 'backtest' as const, running: true, status: 'queued', message: '排队等待' },
      {
        id: 'waiting',
        kind: 'production' as const,
        running: true,
        status: 'waiting_memory',
        message: '等待可用内存，资源释放后继续',
      },
      { id: 'unmet', kind: 'production' as const, running: false, status: 'unmet', message: '本轮未达目标' },
      { id: 'failed', kind: 'assistant' as const, running: false, status: 'failed', message: '请重试' },
      { id: 'done', kind: 'backtest' as const, running: false, status: 'completed', message: '回测完成' },
      { id: 'cancelled', kind: 'backtest' as const, running: false, status: 'cancelled', message: '回测取消' },
    ].map((task) => ({
      ...task,
      key: task.id,
      title: task.id,
      href: '/strategies',
      elapsed: 20,
      started: Date.now(),
      lastSynced: Date.now(),
    }))
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })
    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.findAll('.workspace-task-badge').map((item) => item.text())).toEqual([
      '排队等待',
      '等待资源',
      '未达目标',
      '失败',
      '已完成',
      '已取消',
    ])
    expect(wrapper.get('.workspace-task-list').text()).toContain('等待可用内存')
    expect(wrapper.get('.workspace-task-list').text()).toContain('最后同步：')
    workspaceTasks.value[0]!.syncError = '暂时无法同步进度'
    await wrapper.vm.$nextTick()
    expect(wrapper.findAll('.workspace-task-badge')[0]!.text()).toBe('状态待确认')
    expect(workspaceTasks.value[0]!.running).toBe(true)
  })

  it('traps keyboard focus, closes on Escape and restores background and trigger focus', async () => {
    const host = document.createElement('div')
    document.body.append(host)
    document.body.style.overflow = 'auto'
    trackBacktest({ task_id: 'keyboard', running: true, status: 'queued', total: 1 })
    const wrapper = mount(TaskCenterDrawer, { attachTo: host })
    const trigger = wrapper.get('.task-center-trigger')
    ;(trigger.element as HTMLElement).focus()
    await trigger.trigger('click')
    await flushPromises()
    const page = new DOMWrapper(document.body)
    const panel = page.get('[role="dialog"]')
    const close = page.get('.task-close-btn')
    expect(panel.attributes('aria-modal')).toBe('true')
    expect(document.activeElement).toBe(close.element)
    expect(host.inert).toBe(true)
    const last = page.get('.workspace-task-actions a')
    await close.trigger('keydown', { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last.element)
    await last.trigger('keydown', { key: 'Tab' })
    expect(document.activeElement).toBe(close.element)
    await close.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(page.find('[role="dialog"]').exists()).toBe(false)
    expect(host.inert).toBe(false)
    expect(document.body.style.overflow).toBe('auto')
    expect(document.activeElement).toBe(trigger.element)
    wrapper.unmount()
    host.remove()
    document.body.style.overflow = ''
  })

  it('keeps the last successful synchronization time until fresh progress arrives', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-11-06T02:15:00Z'))
    trackBacktest({ task_id: 'sync', running: true, status: 'queued', total: 1 })
    const timestamp = workspaceTasks.value[0]!.lastSynced
    vi.setSystemTime(new Date('2026-11-06T02:16:00Z'))
    workspaceTasks.value[0]!.syncError = '连接中断'
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })
    await wrapper.get('.task-center-trigger').trigger('click')
    expect(workspaceTasks.value[0]!.lastSynced).toBe(timestamp)
    expect(wrapper.get('.workspace-task-badge').text()).toBe('状态待确认')
    expect(wrapper.get('.workspace-task-timing').text()).toContain('15:00')
    trackBacktest({ task_id: 'sync', running: true, status: 'running', total: 1 })
    await wrapper.vm.$nextTick()
    expect(wrapper.get('.workspace-task-badge').text()).toBe('运行中')
    expect(wrapper.get('.workspace-task-timing').text()).toContain('16:00')
    vi.useRealTimers()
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
    const progress = { task_id: 'task-run-99', running: true, total: 1, completed: 0 }
    trackBacktest(progress, '多因子日频回测')
    const wrapper = mount(TaskCenterDrawer, { global: { stubs: { Teleport: true } } })

    expect(wrapper.get('.task-center-trigger').classes()).toContain('is-running')
    expect(wrapper.get('.task-trigger-text').text()).toContain('1 项进行中')
    await wrapper.get('.task-center-trigger').trigger('click')
    expect(wrapper.get('.workspace-task-card').text()).toContain('多因子日频回测')
    expect(wrapper.find('.task-current-card').exists()).toBe(false)

    trackBacktest({ ...progress, running: false, completed: 1, results: [{ name: 'trend', status: 'completed' }] })
    await wrapper.vm.$nextTick()
    expect(wrapper.findAll('.workspace-task-card')).toHaveLength(1)
    expect(wrapper.get('.workspace-task-badge').text()).toBe('已完成')
    expect(wrapper.get('.task-center-trigger').classes()).not.toContain('is-running')
  })
})
