import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { stopCacheExportTracking, trackCacheExportTask } from './cacheExportStore'
import {
  prepareProductionHistoryMerge,
  refreshWorkspaceTasks,
  refreshBacktestTask,
  startWorkspaceTracking,
  stopWorkspaceTracking,
  trackBacktest,
  trackProduction,
  trackAssistant,
  forgetWorkspaceTask,
  workspaceTasks,
  taskNotices,
} from './workspaceTasks'
import type { Run } from '../features/codex/codexTypes'
import type { AssistantConversation } from '../api/strategyAssistant'
const api = vi.hoisted(() => ({
  fetchBacktestStatus: vi.fn(),
  loadTrackedStrategyRunId: vi.fn(() => ''),
  storeTrackedStrategyRunId: vi.fn(),
  getJson: vi.fn(),
  assistantConversation: vi.fn(),
}))
vi.mock('../api/backtest', () => ({
  fetchBacktestStatus: api.fetchBacktestStatus,
  loadTrackedStrategyRunId: api.loadTrackedStrategyRunId,
  storeTrackedStrategyRunId: api.storeTrackedStrategyRunId,
}))
vi.mock('../api/strategyAssistant', () => ({ assistantConversation: api.assistantConversation }))
vi.mock('../api/http', async (original) => ({
  ...(await original<typeof import('../api/http')>()),
  getJson: api.getJson,
}))

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((accept, fail) => {
    resolve = accept
    reject = fail
  })
  return { promise, resolve, reject }
}

beforeEach(() => {
  vi.useFakeTimers()
  workspaceTasks.value = []
  taskNotices.value = []
  window.sessionStorage.clear()
  vi.clearAllMocks()
})
afterEach(() => {
  stopWorkspaceTracking()
  vi.useRealTimers()
})
describe('research task continuity', () => {
  it('shares a status request between the task center and page and rejects a different task ID', async () => {
    trackBacktest({ task_id: 'one', running: true })
    const pending = deferred<{ task_id: string; running: boolean }>()
    api.fetchBacktestStatus.mockReturnValueOnce(pending.promise)
    const center = refreshWorkspaceTasks()
    const page = refreshBacktestTask('one')
    expect(api.fetchBacktestStatus).toHaveBeenCalledTimes(1)
    pending.resolve({ task_id: 'different', running: false })
    await Promise.all([center, page])

    expect(workspaceTasks.value).toHaveLength(1)
    expect(workspaceTasks.value[0]).toMatchObject({ id: 'one', status: 'failed' })
    expect(workspaceTasks.value[0]?.backtestProgress?.error).toContain('任务身份已变化')
    expect(window.sessionStorage.getItem('jshs.workspace-tasks.v1')).not.toContain('backtestProgress')
  })

  it('restores legacy export IDs only through the cache export tracker', async () => {
    const progress = { task_id: 'export', running: true }
    trackBacktest(progress)
    trackCacheExportTask('saved-strategy', 'alpha', progress)
    stopCacheExportTracking()
    api.loadTrackedStrategyRunId.mockReturnValueOnce('export')
    startWorkspaceTracking()
    await flushPromises()

    expect(workspaceTasks.value).toEqual([])
    expect(api.storeTrackedStrategyRunId).toHaveBeenCalledExactlyOnceWith('')
    expect(api.fetchBacktestStatus).not.toHaveBeenCalled()
  })

  it('ignores a production response after tracking stops', async () => {
    const run = {
      task_id: 'production',
      running: true,
      status: 'generating',
      total: 20,
      results: [],
      request: { requirement: '动量策略' },
    } as unknown as Run
    trackProduction(run)
    const pending = deferred<{ runs: Run[] }>()
    api.getJson.mockReturnValueOnce(pending.promise)
    startWorkspaceTracking()
    stopWorkspaceTracking()
    pending.resolve({ runs: [{ ...run, running: false, status: 'unmet' }] })
    await flushPromises()
    expect(workspaceTasks.value[0]?.running).toBe(true)
    expect(taskNotices.value).toEqual([])
    await vi.advanceTimersByTimeAsync(6000)
    expect(api.getJson).toHaveBeenCalledTimes(1)
  })

  it('keeps a new production run across an older history response and accepts a fresh resume', () => {
    const run = {
      task_id: 'production',
      running: true,
      status: 'generating',
      total: 3,
      results: [],
      request: { requirement: '动量策略' },
    } as unknown as Run
    const mergeOlderHistory = prepareProductionHistoryMerge()
    trackProduction(run)
    expect(mergeOlderHistory([])).toEqual([run])

    trackProduction({ ...run, running: false, status: 'unmet' })
    const mergeFreshHistory = prepareProductionHistoryMerge()
    expect(mergeFreshHistory([run])).toEqual([run])
    expect(workspaceTasks.value[0]).toMatchObject({ status: 'generating', running: true })
    expect(window.sessionStorage.getItem('jshs.workspace-tasks.v1')).not.toContain('productionRun')
  })

  it('does not let an old poll overwrite completion reported by the active page', async () => {
    const running = { task_id: 'one', running: true, total: 1, completed: 0 }
    trackBacktest(running)
    const pending = deferred<typeof running>()
    api.fetchBacktestStatus.mockReturnValueOnce(pending.promise)
    const refresh = refreshWorkspaceTasks()
    trackBacktest({ ...running, running: false, completed: 1, results: [{ status: 'completed' }] })
    pending.resolve(running)
    await refresh
    expect(workspaceTasks.value[0]?.status).toBe('completed')
    expect(taskNotices.value).toHaveLength(1)
  })

  it('does not restore a completed task removed while an earlier poll is pending', async () => {
    const running = { task_id: 'one', running: true, total: 1 }
    trackBacktest(running)
    const pending = deferred<typeof running>()
    api.fetchBacktestStatus.mockReturnValueOnce(pending.promise)
    const refresh = refreshWorkspaceTasks()
    trackBacktest({ ...running, running: false, completed: 1, results: [{ status: 'completed' }] })
    forgetWorkspaceTask('backtest:one')
    pending.resolve(running)
    await refresh
    expect(workspaceTasks.value).toEqual([])
    expect(taskNotices.value).toEqual([])
  })

  it('ignores late errors after a newer task update', async () => {
    const running = { task_id: 'one', running: true, total: 1 }
    trackBacktest(running)
    const pending = deferred<typeof running>()
    api.fetchBacktestStatus.mockReturnValueOnce(pending.promise)
    const refresh = refreshWorkspaceTasks()
    trackBacktest({ ...running, running: false, cancelled: true })
    pending.reject(new Error('offline'))
    await refresh
    expect(workspaceTasks.value[0]?.status).toBe('cancelled')
    expect(workspaceTasks.value[0]?.syncError).toBeUndefined()
  })

  it('keeps a new assistant job running when an earlier poll returns the previous reply', async () => {
    const conversation = {
      id: 'chat',
      title: '分析',
      active_job: 'old-job',
      messages: [],
    } as unknown as AssistantConversation
    trackAssistant('alpha', conversation)
    const pending = deferred<{ conversation: AssistantConversation }>()
    api.assistantConversation.mockReturnValueOnce(pending.promise)
    const refresh = refreshWorkspaceTasks()
    trackAssistant('alpha', { ...conversation, active_job: 'new-job' })
    pending.resolve({ conversation: { ...conversation, active_job: undefined } })
    await refresh
    expect(workspaceTasks.value[0]?.running).toBe(true)
    expect(workspaceTasks.value[0]?.jobId).toBe('new-job')
    expect(taskNotices.value).toEqual([])
  })

  it('restores a submitted backtest after navigation/reload and reports completion only once', async () => {
    trackBacktest(
      { task_id: 'one', running: true, total: 2, completed: 0 },
      '统一回测',
      '/strategies/compare?names=a,b',
    )
    workspaceTasks.value = []
    api.fetchBacktestStatus.mockResolvedValue({
      task_id: 'one',
      running: false,
      total: 2,
      completed: 2,
      results: [{ status: 'completed' }, { status: 'no_signal' }],
    })
    startWorkspaceTracking()
    await flushPromises()
    expect(workspaceTasks.value[0]?.status).toBe('completed')
    expect(taskNotices.value[0]?.href).toBe('/strategies/compare?names=a,b')
    await vi.advanceTimersByTimeAsync(6000)
    expect(api.fetchBacktestStatus).toHaveBeenCalledTimes(1)
    expect(taskNotices.value).toHaveLength(1)
  })
  it('keeps unknown network state distinct from completion and rejects partial successes', async () => {
    trackBacktest({ task_id: 'one', running: true, total: 2 })
    api.fetchBacktestStatus.mockRejectedValueOnce(new Error('offline'))
    await refreshWorkspaceTasks()
    expect(workspaceTasks.value[0]?.running).toBe(true)
    expect(workspaceTasks.value[0]?.syncError).toContain('状态待确认')
    expect(taskNotices.value).toHaveLength(0)
    api.fetchBacktestStatus.mockResolvedValue({
      task_id: 'one',
      running: false,
      total: 2,
      completed: 1,
      results: [{ status: 'completed' }],
    })
    await refreshWorkspaceTasks()
    expect(workspaceTasks.value[0]?.status).toBe('failed')
  })
  it('tracks production and assistant jobs after their pages close, without starting new work', async () => {
    const run = {
      task_id: 'production',
      running: true,
      status: 'waiting_memory',
      total: 20,
      iteration: 1,
      results: [],
      request: { requirement: '动量策略' },
      elapsed_sec: 30,
    } as unknown as Run
    const chat = {
      id: 'chat',
      title: '回撤分析',
      active_job: 'job',
      messages: [{ role: 'assistant', status: 'streaming', activity: '分析回撤' }],
    } as unknown as AssistantConversation
    trackProduction(run)
    trackAssistant('alpha', chat)
    api.getJson.mockResolvedValue({ runs: [{ ...run, running: false, status: 'unmet' }] })
    api.assistantConversation.mockResolvedValue({
      conversation: { ...chat, active_job: undefined, messages: [{ role: 'assistant', status: 'complete' }] },
    })
    await refreshWorkspaceTasks()
    expect(workspaceTasks.value.every((task) => !task.running)).toBe(true)
    expect(taskNotices.value).toHaveLength(2)
    expect(workspaceTasks.value.find((task) => task.kind === 'production')?.message).toContain('未达目标')
    expect(api.getJson).toHaveBeenCalledTimes(1)
  })
})
