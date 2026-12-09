import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import type { BacktestProgress } from '../types/library'

const api = vi.hoisted(() => ({ fetchBacktestStatus: vi.fn(), storeTrackedStrategyRunId: vi.fn() }))
vi.mock('../api/backtest', () => api)
let store: typeof import('./cacheExportStore')
let taskStore: typeof import('./taskStore')
let HttpError: typeof import('../api/http').HttpError
const initial: BacktestProgress = {
  task_id: 'cache-one',
  running: true,
  status: 'queued',
  total: 1,
  completed: 0,
  results: [],
}
const complete: BacktestProgress = {
  ...initial,
  running: false,
  status: 'completed',
  completed: 1,
  results: [{ name: 'strategy-one', status: 'completed', duration_sec: 42 }],
}

beforeEach(async () => {
  vi.useFakeTimers()
  vi.resetModules()
  vi.clearAllMocks()
  window.sessionStorage.clear()
  api.fetchBacktestStatus.mockResolvedValue(initial)
  store = await import('./cacheExportStore')
  taskStore = await import('./taskStore')
  ;({ HttpError } = await import('../api/http'))
})
afterEach(() => {
  store.stopCacheExportTracking()
  vi.useRealTimers()
})

describe('cache export tracking', () => {
  it('tracks the submitted ID and updates the shared task center until verified completion', async () => {
    store.trackCacheExportTask('codex-one', 'strategy-one', initial)
    expect(taskStore.currentBacktestTask.value?.message).toContain('等待执行')
    expect(api.storeTrackedStrategyRunId).toHaveBeenCalledWith('cache-one')
    api.fetchBacktestStatus.mockResolvedValueOnce({
      ...initial,
      status: 'running',
      current: 'strategy-one',
      elapsed_sec: 12,
    })
    await vi.advanceTimersByTimeAsync(1000)
    expect(api.fetchBacktestStatus).toHaveBeenCalledWith('cache-one', expect.any(AbortSignal))
    expect(taskStore.currentBacktestTask.value?.percent).toBeNull()
    expect(taskStore.currentBacktestTask.value?.cacheExport?.progress?.elapsed_sec).toBe(12)
    api.fetchBacktestStatus.mockResolvedValueOnce(complete)
    await vi.advanceTimersByTimeAsync(1000)
    expect(taskStore.currentBacktestTask.value?.status).toBe('completed')
    expect(taskStore.currentBacktestTask.value?.percent).toBe(100)
    expect(store.isCacheExportTaskActive(store.cacheExportTasks.value['codex-one'])).toBe(false)
    const count = api.fetchBacktestStatus.mock.calls.length
    await vi.advanceTimersByTimeAsync(5000)
    expect(api.fetchBacktestStatus).toHaveBeenCalledTimes(count)
  })

  it('restores valid task mappings in the same tab and re-reads their persisted results', async () => {
    window.sessionStorage.setItem(
      store.CACHE_EXPORT_TASK_STORAGE_KEY,
      JSON.stringify({
        'saved-run': { taskId: 'cache-one', strategyName: 'strategy-one' },
        invalid: { taskId: 12, strategyName: 'bad' },
      }),
    )
    api.fetchBacktestStatus.mockResolvedValueOnce(complete)
    store.startCacheExportTracking()
    await vi.advanceTimersByTimeAsync(0)
    expect(Object.keys(store.cacheExportTasks.value)).toEqual(['saved-run'])
    expect(store.cacheExportTasks.value['saved-run']?.progress?.results).toEqual(complete.results)
    expect(taskStore.currentBacktestTask.value?.status).toBe('completed')
  })

  it('retries network failures without changing execution status and allows manual refresh after 404', async () => {
    store.trackCacheExportTask('run', 'strategy-one', initial)
    api.fetchBacktestStatus.mockRejectedValueOnce(new Error('offline'))
    await vi.advanceTimersByTimeAsync(1000)
    expect(store.cacheExportTasks.value.run?.syncError).toContain('正在重试')
    expect(taskStore.currentBacktestTask.value?.status).toBe('running')
    api.fetchBacktestStatus.mockRejectedValueOnce(new HttpError(404, 'strategy run not found'))
    await vi.advanceTimersByTimeAsync(1000)
    expect(store.cacheExportTasks.value.run?.unavailable).toBe(true)
    const count = api.fetchBacktestStatus.mock.calls.length
    await vi.advanceTimersByTimeAsync(3000)
    expect(api.fetchBacktestStatus).toHaveBeenCalledTimes(count)
    api.fetchBacktestStatus.mockResolvedValueOnce(complete)
    await store.refreshCacheExportTaskById('cache-one')
    expect(store.cacheExportTasks.value.run?.syncError).toBeUndefined()
    expect(taskStore.currentBacktestTask.value?.status).toBe('completed')
  })

  it('refuses another task identity instead of attaching its success', async () => {
    store.trackCacheExportTask('run', 'strategy-one', initial)
    api.fetchBacktestStatus.mockResolvedValueOnce({ ...complete, task_id: 'another-task' })
    await vi.advanceTimersByTimeAsync(1000)
    expect(store.cacheExportTasks.value.run?.unavailable).toBe(true)
    expect(store.cacheExportTasks.value.run?.progress?.task_id).toBe('cache-one')
    expect(taskStore.currentBacktestTask.value?.status).not.toBe('completed')
  })

  it('prevents overlapping status requests and ignores a response after tracking stops', async () => {
    let resolve!: (value: typeof complete) => void
    api.fetchBacktestStatus.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done
      }),
    )
    store.trackCacheExportTask('run', 'strategy-one', initial)
    await vi.advanceTimersByTimeAsync(1000)
    await store.refreshCacheExportTask('run')
    expect(api.fetchBacktestStatus).toHaveBeenCalledTimes(1)
    const signal = api.fetchBacktestStatus.mock.calls[0]![1] as AbortSignal
    store.stopCacheExportTracking()
    expect(signal.aborted).toBe(true)
    resolve(complete)
    await flushPromises()
    expect(store.cacheExportTasks.value.run?.progress?.running).toBe(true)
  })

  it('ignores an old export response when a new export replaces it', async () => {
    let resolve!: (value: typeof complete) => void
    api.fetchBacktestStatus.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done
      }),
    )
    store.trackCacheExportTask('run', 'strategy-one', initial)
    await vi.advanceTimersByTimeAsync(1000)
    store.trackCacheExportTask('run', 'strategy-one', { ...initial, task_id: 'cache-two' })
    resolve(complete)
    await flushPromises()
    expect(store.cacheExportTasks.value.run?.taskId).toBe('cache-two')
    expect(store.cacheExportTasks.value.run?.progress?.running).toBe(true)
    expect(JSON.parse(window.sessionStorage.getItem(store.CACHE_EXPORT_TASK_STORAGE_KEY)!)).toEqual({
      run: { taskId: 'cache-two', strategyName: 'strategy-one' },
    })
  })

  it('keeps the task center active when the latest export finishes before an earlier export', async () => {
    store.trackCacheExportTask('run-one', 'strategy-one', initial)
    store.trackCacheExportTask('run-two', 'strategy-two', { ...initial, task_id: 'cache-two' })
    api.fetchBacktestStatus.mockResolvedValueOnce({
      ...complete,
      task_id: 'cache-two',
      results: [{ name: 'strategy-two', status: 'completed' }],
    })
    await store.refreshCacheExportTask('run-two')
    expect(taskStore.currentBacktestTask.value?.id).toBe('cache-one')
    expect(taskStore.isBacktestRunning.value).toBe(true)
    api.fetchBacktestStatus.mockResolvedValueOnce(complete)
    await store.refreshCacheExportTask('run-one')
    expect(taskStore.isBacktestRunning.value).toBe(false)
  })

  it('preserves active and recently re-exported mappings beyond twenty production runs', () => {
    store.trackCacheExportTask('long-running', 'strategy-one', initial)
    for (let index = 0; index < 21; index++) {
      store.trackCacheExportTask(`run-${index}`, 'strategy-one', { ...complete, task_id: `cache-${index}` })
    }
    let saved = JSON.parse(window.sessionStorage.getItem(store.CACHE_EXPORT_TASK_STORAGE_KEY)!)
    expect(Object.keys(saved)).toHaveLength(20)
    expect(saved['long-running']?.taskId).toBe('cache-one')
    expect(taskStore.currentBacktestTask.value?.id).toBe('cache-one')
    expect(taskStore.isBacktestRunning.value).toBe(true)
    store.trackCacheExportTask('run-0', 'strategy-one', { ...initial, task_id: 'cache-re-export' })
    saved = JSON.parse(window.sessionStorage.getItem(store.CACHE_EXPORT_TASK_STORAGE_KEY)!)
    expect(saved['run-0']?.taskId).toBe('cache-re-export')
    expect(saved['long-running']?.taskId).toBe('cache-one')
    expect(taskStore.taskHistoryList.value.some((task) => task.id === 'cache-one')).toBe(true)
  })

  it('restores every active export even when more than twenty are in flight', async () => {
    for (let index = 0; index < 21; index++) {
      store.trackCacheExportTask(`run-${index}`, 'strategy-one', { ...initial, task_id: `cache-${index}` })
    }
    expect(Object.keys(JSON.parse(window.sessionStorage.getItem(store.CACHE_EXPORT_TASK_STORAGE_KEY)!))).toHaveLength(
      21,
    )
    expect(taskStore.taskHistoryList.value).toHaveLength(21)
    store.stopCacheExportTracking()
    vi.resetModules()
    store = await import('./cacheExportStore')
    store.startCacheExportTracking()
    expect(Object.keys(store.cacheExportTasks.value)).toHaveLength(21)
  })

  it('refreshes a previous export by its fixed ID without overwriting the replacement export', async () => {
    store.trackCacheExportTask('run', 'strategy-one', complete)
    store.trackCacheExportTask('run', 'strategy-one', { ...initial, task_id: 'cache-two' })
    let resolve!: (value: typeof complete) => void
    api.fetchBacktestStatus.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done
      }),
    )
    const refresh = store.refreshCacheExportTaskById('cache-one')
    await store.refreshCacheExportTaskById('cache-one')
    expect(api.fetchBacktestStatus).toHaveBeenCalledTimes(1)
    expect(api.fetchBacktestStatus).toHaveBeenCalledWith('cache-one', expect.any(AbortSignal))
    resolve({ ...complete, elapsed_sec: 90 })
    await refresh
    expect(
      taskStore.taskHistoryList.value.find((task) => task.id === 'cache-one')?.cacheExport?.progress?.elapsed_sec,
    ).toBe(90)
    expect(store.cacheExportTasks.value.run?.taskId).toBe('cache-two')
    expect(taskStore.currentBacktestTask.value?.id).toBe('cache-two')
    api.fetchBacktestStatus.mockRejectedValueOnce(new Error('offline'))
    await store.refreshCacheExportTaskById('cache-one')
    expect(taskStore.taskHistoryList.value.find((task) => task.id === 'cache-one')?.cacheExport?.syncError).toContain(
      '请刷新',
    )
  })

  it('aborts a historical refresh and ignores its response after tracking stops', async () => {
    store.trackCacheExportTask('run', 'strategy-one', complete)
    store.trackCacheExportTask('run', 'strategy-one', { ...initial, task_id: 'cache-two' })
    let resolve!: (value: typeof complete) => void
    api.fetchBacktestStatus.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done
      }),
    )
    const refresh = store.refreshCacheExportTaskById('cache-one')
    const signal = api.fetchBacktestStatus.mock.calls[0]![1] as AbortSignal
    store.stopCacheExportTracking()
    expect(signal.aborted).toBe(true)
    resolve({ ...complete, elapsed_sec: 90 })
    await refresh
    expect(
      taskStore.taskHistoryList.value.find((task) => task.id === 'cache-one')?.cacheExport?.progress?.elapsed_sec,
    ).toBeUndefined()
  })
})
