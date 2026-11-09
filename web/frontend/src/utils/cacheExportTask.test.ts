import { describe, expect, it } from 'vitest'
import type { BacktestProgress } from '../types/library'
import {
  cacheExportTaskMessage,
  cacheExportTaskPercent,
  cacheExportTaskStatus,
  type CacheExportTask,
} from './cacheExportTask'

function task(progress?: Partial<BacktestProgress>, extra: Partial<CacheExportTask> = {}): CacheExportTask {
  return {
    taskId: 'web-run-export',
    strategyName: 'codex_strategy',
    ...(progress ? { progress: { running: false, task_id: 'web-run-export', ...progress } } : {}),
    ...extra,
  }
}

const complete: Partial<BacktestProgress> = {
  status: 'completed',
  total: 1,
  completed: 1,
  results: [{ name: 'codex_strategy', status: 'completed', duration_sec: 18.3 }],
}

describe('cache export task state', () => {
  it('keeps a submitted task pending until its first status arrives', () => {
    const pending = task()
    expect(cacheExportTaskStatus(pending)).toBe('pending')
    expect(cacheExportTaskPercent(pending)).toBeNull()
    expect(cacheExportTaskMessage(pending)).toContain('正在获取进度')
  })

  it.each([
    ['queued', 'queued'],
    ['running', 'running'],
    ['cancelling', 'cancelling'],
    ['completed', 'running'],
  ] as const)('keeps an active task active when its reported status is %s', (reported, expected) => {
    const active = task({ ...complete, running: true, status: reported, failed: true })
    expect(cacheExportTaskStatus(active)).toBe(expected)
    expect(cacheExportTaskPercent(active)).toBeNull()
  })

  it('shows cancellation while owned work is still running', () => {
    expect(cacheExportTaskStatus(task({ running: true, status: 'running', cancellation_requested: true }))).toBe(
      'cancelling',
    )
  })

  it('shows actual batch completion without estimating progress inside one strategy', () => {
    const single = task({ running: true, total: 1, completed: 0 })
    expect(cacheExportTaskPercent(single)).toBeNull()
    expect(cacheExportTaskPercent(task({ running: true, total: 4, completed: 1 }))).toBe(25)
  })

  it.each(['completed', 'cached', 'no_signal'])('accepts a full valid %s result as completed', (status) => {
    const finished = task({ ...complete, results: [{ name: 'codex_strategy', status }] })
    expect(cacheExportTaskStatus(finished)).toBe('completed')
    expect(cacheExportTaskPercent(finished)).toBe(100)
  })

  it.each([
    { ...complete, results: undefined },
    { ...complete, results: [] },
    { ...complete, completed: 0 },
    { ...complete, total: 0, completed: 0, results: [] },
    { ...complete, total: 1.5, completed: 1.5 },
  ])('rejects a terminal task with incomplete work: %j', (progress) => {
    const incomplete = task(progress)
    expect(cacheExportTaskStatus(incomplete)).toBe('failed')
    expect(cacheExportTaskMessage(incomplete)).toContain('未完整结束')
  })

  it.each(['failed', 'config_failed', 'error', 'unknown', ''])(
    'rejects a %s result in a nominally completed task',
    (status) => {
      const failed = task({ ...complete, results: [{ status }] })
      expect(cacheExportTaskStatus(failed)).toBe('failed')
      expect(cacheExportTaskMessage(failed)).toContain('失败')
    },
  )

  it('rejects top level or per-strategy errors even when counts match', () => {
    expect(cacheExportTaskStatus(task({ ...complete, error: 'cache publication failed' }))).toBe('failed')
    expect(cacheExportTaskStatus(task({ ...complete, failed: true }))).toBe('failed')
    expect(cacheExportTaskStatus(task({ ...complete, status: 'failed' }))).toBe('failed')
    expect(
      cacheExportTaskStatus(task({ ...complete, results: [{ status: 'completed', error: 'export failed' }] })),
    ).toBe('failed')
  })

  it.each([
    [{ cancelled: true }, 'cancelled'],
    [{ status: 'cancelled' }, 'cancelled'],
    [{ failed: true }, 'failed'],
  ] as const)('preserves the real completion count for terminal failure or cancellation', (flags, status) => {
    const ended = task({ ...flags, total: 4, completed: 1 })
    expect(cacheExportTaskStatus(ended)).toBe(status)
    expect(cacheExportTaskPercent(ended)).toBe(25)
  })

  it('does not replace a confirmed successful result with a transient sync error', () => {
    const finished = task(complete, { syncError: 'network failed' })
    expect(cacheExportTaskStatus(finished)).toBe('completed')
    expect(cacheExportTaskPercent(finished)).toBe(100)
  })

  it('marks a missing record unavailable while retaining the requested task identity', () => {
    const missing = task(complete, { unavailable: true })
    expect(cacheExportTaskStatus(missing)).toBe('unavailable')
    expect(cacheExportTaskPercent(missing)).toBeNull()
    expect(cacheExportTaskMessage(missing)).toContain('无法找到任务记录')
  })

  it('never accepts a successful status belonging to another task', () => {
    const wrongTask = task({ ...complete, task_id: 'other-user-task' })
    expect(cacheExportTaskStatus(wrongTask)).toBe('failed')
    expect(cacheExportTaskMessage(wrongTask)).toContain('任务标识不一致')
  })

  it('contains the current strategy in the running message', () => {
    expect(cacheExportTaskMessage(task({ running: true, current: 'codex_strategy' }))).toContain('codex_strategy')
  })

  it.each([
    { total: 0, completed: 0 },
    { total: Number.NaN, completed: 0 },
    { total: 2, completed: -1 },
    { total: 2, completed: Number.POSITIVE_INFINITY },
    { total: 2, completed: 0.5 },
  ])('does not display an invalid completion percentage: %j', (progress) => {
    expect(cacheExportTaskPercent(task({ ...progress, running: true }))).toBeNull()
  })
})
