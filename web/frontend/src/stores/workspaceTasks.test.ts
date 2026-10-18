import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import {
  refreshWorkspaceTasks,
  startWorkspaceTracking,
  stopWorkspaceTracking,
  trackBacktest,
  trackProduction,
  trackAssistant,
  workspaceTasks,
  taskNotices,
} from './workspaceTasks'
import type { Run } from '../features/codex/codexTypes'
import type { AssistantConversation } from '../api/strategyAssistant'
const api = vi.hoisted(() => ({
  fetchBacktestStatus: vi.fn(),
  loadTrackedStrategyRunId: vi.fn(() => ''),
  getJson: vi.fn(),
  assistantConversation: vi.fn(),
}))
vi.mock('../api/backtest', () => ({
  fetchBacktestStatus: api.fetchBacktestStatus,
  loadTrackedStrategyRunId: api.loadTrackedStrategyRunId,
}))
vi.mock('../api/strategyAssistant', () => ({ assistantConversation: api.assistantConversation }))
vi.mock('../api/http', async (original) => ({
  ...(await original<typeof import('../api/http')>()),
  getJson: api.getJson,
}))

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
