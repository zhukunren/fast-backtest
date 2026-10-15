import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import type { CacheExportTask } from '../utils/cacheExportTask'
import CacheExportTaskPanel from './CacheExportTaskPanel.vue'

function runningTask(): CacheExportTask {
  return {
    taskId: 'web-run-export',
    strategyName: 'codex_strategy',
    progress: {
      task_id: 'web-run-export',
      running: true,
      status: 'running',
      current: 'codex_strategy',
      total: 1,
      completed: 0,
      elapsed_sec: 12.5,
      queued_at: 1791945600,
      updated_at: 1791945612,
      results: [],
    },
  }
}

describe('CacheExportTaskPanel', () => {
  it('shows live stage, counts and elapsed time without inventing single-strategy progress', () => {
    const wrapper = mount(CacheExportTaskPanel, { props: { task: runningTask() } })
    expect(wrapper.text()).toContain('回测并导出中')
    expect(wrapper.text()).toContain('正在回测并导出缓存：codex_strategy')
    expect(wrapper.text()).toContain('已完成 0 / 1 个策略')
    expect(wrapper.text()).toContain('耗时 12.5 秒')
    const progress = wrapper.get('[role="progressbar"]')
    expect(progress.classes()).toContain('is-indeterminate')
    expect(progress.attributes('aria-valuenow')).toBeUndefined()
    expect(progress.attributes('aria-valuetext')).toBe('回测并导出中')
  })

  it('updates to a confirmed completion and exposes result details and submission times', async () => {
    const task = runningTask()
    const wrapper = mount(CacheExportTaskPanel, { props: { task } })
    await wrapper.setProps({
      task: {
        ...task,
        progress: {
          ...task.progress!,
          running: false,
          status: 'completed',
          completed: 1,
          elapsed_sec: 18.3,
          finished_at: 1791945618,
          results: [{ name: 'codex_strategy', module: 'strategy.py', status: 'completed', duration_sec: 18.3 }],
        },
      },
    })
    expect(wrapper.classes()).toContain('cache-task-completed')
    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('100')
    expect(wrapper.text()).toContain('缓存导出完成')
    expect(wrapper.get('summary').text()).toBe('任务详情')
    expect(wrapper.get('.cache-task-id').text()).toBe('web-run-export')
    expect(wrapper.text()).toContain('提交时间')
    expect(wrapper.text()).toContain('结束时间')
    expect(wrapper.text()).toContain('缓存已导出')
    expect(wrapper.text()).toContain('模块 strategy.py')
    expect(wrapper.get('.cache-result-duration').text()).toBe('耗时 18.3 秒')
  })

  it('shows a batch percentage in a compact panel suitable for the task drawer', () => {
    const task = runningTask()
    task.progress = { ...task.progress!, total: 4, completed: 1 }
    const wrapper = mount(CacheExportTaskPanel, { props: { task, compact: true } })
    expect(wrapper.classes()).toContain('is-compact')
    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('25')
    expect(wrapper.text()).toContain('25%')
    expect(wrapper.find('table').exists()).toBe(false)
  })

  it('keeps a known completion visible while exposing a sync failure and retry action', async () => {
    const task = runningTask()
    task.progress = {
      ...task.progress!,
      running: false,
      completed: 1,
      results: [{ status: 'completed' }],
    }
    task.syncError = '网络连接中断'
    const wrapper = mount(CacheExportTaskPanel, { props: { task } })
    expect(wrapper.classes()).toContain('cache-task-completed')
    expect(wrapper.text()).toContain('状态同步失败')
    expect(wrapper.text()).toContain('网络连接中断')
    await wrapper.get('.cache-task-refresh').trigger('click')
    expect(wrapper.emitted('refresh')).toEqual([[]])
  })

  it('marks incomplete results as failed instead of displaying completed', () => {
    const task = runningTask()
    task.progress = { ...task.progress!, running: false, status: 'completed', completed: 1 }
    const wrapper = mount(CacheExportTaskPanel, { props: { task } })
    expect(wrapper.classes()).toContain('cache-task-failed')
    expect(wrapper.text()).toContain('未完整结束')
    expect(wrapper.text()).not.toContain('缓存导出完成')
    expect(wrapper.text()).toContain('暂无策略执行结果')
  })

  it('presents no-signal results accurately and retains real cancellation progress', () => {
    const task = runningTask()
    task.progress = {
      ...task.progress!,
      running: false,
      cancelled: true,
      total: 4,
      completed: 1,
      results: [{ name: 'codex_strategy', status: 'no_signal', duration_sec: 3 }],
    }
    const wrapper = mount(CacheExportTaskPanel, { props: { task } })
    expect(wrapper.classes()).toContain('cache-task-cancelled')
    expect(wrapper.text()).toContain('已完成，无交易信号')
    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('25')
  })

  it('allows safe inspection of long technical failures without interpreting their HTML', async () => {
    const task = runningTask()
    const technical = `Traceback: cache export failed <script>alert(1)</script> ${'x'.repeat(2000)}`
    task.progress = {
      ...task.progress!,
      running: false,
      failed: true,
      error: 'task lease expired',
      results: [{ name: 'codex_strategy', status: 'failed', error: technical }],
    }
    const wrapper = mount(CacheExportTaskPanel, { props: { task } })
    expect(wrapper.classes()).toContain('cache-task-failed')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.findAll('.message-technical-detail')).toHaveLength(0)
    const result = wrapper.get('.cache-task-results li')
    await result.get('button').trigger('click')
    expect(result.get('.message-technical-detail').text()).toBe(technical)
    expect(wrapper.find('script').exists()).toBe(false)
  })

  it('shows unavailable records with their task identity and a refresh action', async () => {
    const task = { ...runningTask(), unavailable: true }
    const wrapper = mount(CacheExportTaskPanel, { props: { task } })
    expect(wrapper.get('h4').text()).toBe('任务记录不可用')
    expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
    expect(wrapper.get('.cache-task-id').text()).toBe(task.taskId)
    await wrapper.get('.cache-task-refresh').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
  })

  it('handles pending status without showing fabricated counts or elapsed time', () => {
    const wrapper = mount(CacheExportTaskPanel, {
      props: { task: { taskId: 'web-run-export', strategyName: 'codex_strategy' } },
    })
    expect(wrapper.text()).toContain('获取进度中')
    expect(wrapper.find('.cache-task-meta').exists()).toBe(false)
    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBeUndefined()
  })
})
