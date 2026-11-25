import { computed, ref } from 'vue'
import { fetchBacktestStatus, loadTrackedStrategyRunId, storeTrackedStrategyRunId } from '../api/backtest'
import { getJson, HttpError } from '../api/http'
import { assistantConversation, type AssistantConversation } from '../api/strategyAssistant'
import type { Run } from '../features/codex/codexTypes'
import type { BacktestProgress } from '../types/library'
import { cacheExportTasks } from './cacheExportStore'

type Kind = 'backtest' | 'production' | 'assistant'
export interface WorkspaceTask {
  key: string
  kind: Kind
  id: string
  name?: string
  jobId?: string
  title: string
  href: string
  running: boolean
  status: string
  message: string
  elapsed: number
  started: number
  syncError?: string
  lastSynced?: number
  backtestProgress?: BacktestProgress
  productionRun?: Run
}
const STORAGE_KEY = 'jshs.workspace-tasks.v1'
export const BACKTEST_IDENTITY_ERROR = '任务身份已变化，未确认原任务结果。'
export const workspaceTasks = ref<WorkspaceTask[]>([])
export const taskNotices = ref<{ key: string; title: string; message: string; href: string }[]>([])
export const workspaceRunningCount = computed(() => workspaceTasks.value.filter((task) => task.running).length)
let timer: ReturnType<typeof setTimeout> | undefined
let controller: AbortController | undefined
let enabled = false
let epoch = 0
const backtestRequests = new Map<string, Promise<void>>()

function persist() {
  try {
    window.sessionStorage.setItem(
      STORAGE_KEY,
      JSON.stringify(workspaceTasks.value, (key, value) =>
        key === 'backtestProgress' || key === 'productionRun' ? undefined : value,
      ),
    )
  } catch {
    /* Optional. */
  }
}
function upsert(task: WorkspaceTask) {
  const old = workspaceTasks.value.find((item) => item.key === task.key)
  if (old?.running && !task.running) {
    taskNotices.value = [
      ...taskNotices.value.filter((item) => item.key !== task.key),
      {
        key: task.key,
        title: task.title,
        message: task.message,
        href: task.href,
      },
    ].slice(-3)
  }
  workspaceTasks.value = [task, ...workspaceTasks.value.filter((item) => item.key !== task.key)]
    .sort((a, b) => Number(b.running) - Number(a.running) || b.started - a.started)
    .filter((item, index) => item.running || index < 30)
  persist()
}
export function dismissTaskNotice(key: string) {
  taskNotices.value = taskNotices.value.filter((item) => item.key !== key)
}
export function forgetWorkspaceTask(key: string) {
  workspaceTasks.value = workspaceTasks.value.filter((item) => item.key !== key)
  dismissTaskNotice(key)
  persist()
}

export function findBacktestTask(taskId: string) {
  return workspaceTasks.value.find((item) => item.key === `backtest:${taskId}`)
}

export function trackBacktest(progress: BacktestProgress, title = '策略回测', href = '/strategies', synced = true) {
  if (!progress.task_id) return
  const key = `backtest:${progress.task_id}`
  const old = findBacktestTask(progress.task_id)
  const results = progress.results || []
  const complete =
    !progress.running &&
    !progress.failed &&
    !progress.error &&
    (progress.total || 0) > 0 &&
    progress.completed === progress.total &&
    results.length === progress.total &&
    results.every((item) => !item.error && ['completed', 'cached', 'no_signal'].includes(item.status || ''))
  const cancelled = progress.cancelled || progress.status === 'cancelled'
  upsert({
    key,
    kind: 'backtest',
    id: progress.task_id,
    title: old?.title || title,
    href: old?.href || href,
    running: progress.running,
    status: progress.running
      ? ['queued', 'pending', 'cancelling'].includes(progress.status || '')
        ? progress.status!
        : 'running'
      : cancelled
        ? 'cancelled'
        : complete
          ? 'completed'
          : 'failed',
    message: progress.running
      ? `${progress.status === 'queued' || progress.status === 'pending' ? '排队等待' : '回测中'} · 已完成 ${progress.completed || 0}/${progress.total || 0}${progress.current ? ` · ${progress.current}` : ''}`
      : cancelled
        ? '回测已取消'
        : complete
          ? '回测完成，结果已更新'
          : '回测未完整成功，请查看执行结果',
    elapsed: progress.elapsed_sec || 0,
    started: old?.started || Date.now(),
    lastSynced: synced ? Date.now() : old?.lastSynced,
    backtestProgress: synced ? progress : undefined,
  })
  if (!progress.running && progress.task_id === loadTrackedStrategyRunId()) storeTrackedStrategyRunId('')
}
export function trackProduction(run: Run) {
  const key = `production:${run.task_id}`
  const old = workspaceTasks.value.find((item) => item.key === key)
  if (!run.running && !old) return
  const labels: Record<string, string> = {
    starting: '准备中',
    generating: '生成策略',
    backtesting: '执行回测',
    waiting_memory: '等待可用内存，资源释放后继续',
    cancelling: '正在取消',
    cancelled: '已取消',
    qualified: '目标已达成',
    validated: '单股验证通过',
    unmet: '已结束，未达目标',
    failed: '生产失败，请查看任务详情',
  }
  upsert({
    key,
    kind: 'production',
    id: run.task_id,
    title: run.request.requirement.slice(0, 64) || '固定组合回测',
    href: `/strategy-production?task=${encodeURIComponent(run.task_id)}`,
    running: run.running,
    status: run.status,
    message: `${labels[run.status] || '任务处理中'} · ${run.valid_iterations ?? run.results.filter((item) => item.valid).length}/${run.total} 次有效回测`,
    elapsed: run.elapsed_sec || 0,
    started: old?.started || (run.start_time ? run.start_time * 1000 : Date.now()),
    lastSynced: Date.now(),
    productionRun: run,
  })
}

function productionTasksById() {
  return new Map(workspaceTasks.value.filter((task) => task.kind === 'production').map((task) => [task.id, task]))
}

export function prepareProductionHistoryMerge() {
  const beforeRequest = productionTasksById()
  return (history: Run[]): Run[] => {
    const current = productionTasksById()
    const received = new Set(history.map((run) => run.task_id))
    const added: Run[] = []
    for (const [id, task] of current) {
      if (task !== beforeRequest.get(id) && task.productionRun && !received.has(id)) added.push(task.productionRun)
    }

    return added.concat(
      history.map((run) => {
        const previous = beforeRequest.get(run.task_id)
        const task = current.get(run.task_id)
        // Keep updates that arrived through the task center or a command while the list was in flight.
        if (task !== previous) {
          if (!task) return previous?.productionRun ?? run
          if (task.productionRun) return task.productionRun
        }
        trackProduction(run)
        return run
      }),
    )
  }
}

export function trackAssistant(name: string, conversation: AssistantConversation) {
  const key = `assistant:${name}:${conversation.id}`
  const old = workspaceTasks.value.find((item) => item.key === key)
  if (!conversation.active_job && !old) return
  const last = conversation.messages.at(-1)
  const started =
    conversation.active_job && conversation.active_job !== old?.jobId ? Date.now() : old?.started || Date.now()
  upsert({
    key,
    kind: 'assistant',
    jobId: conversation.active_job || old?.jobId,
    id: conversation.id,
    name,
    title: conversation.title || '策略分析',
    href: `/strategies/${encodeURIComponent(name)}?assistant=${encodeURIComponent(conversation.id)}`,
    running: Boolean(conversation.active_job),
    status: conversation.active_job ? 'running' : last?.error ? 'failed' : last?.status || 'complete',
    message: conversation.active_job
      ? last?.activity || '正在分析'
      : last?.error
        ? '分析未完成，可查看原因并重试'
        : last?.status === 'cancelled'
          ? '分析已停止'
          : '分析完成，可查看回复和诊断结果',
    elapsed: Math.max(0, Math.round((Date.now() - started) / 1000)),
    started,
    lastSynced: Date.now(),
  })
}

function syncErrorMessage(reason: unknown) {
  return reason instanceof HttpError && reason.status === 401
    ? '连接已过期，请打开任务重新连接；后台状态待确认'
    : '暂时无法同步进度，将自动重试；后台状态待确认'
}

export async function refreshBacktestTask(taskId: string): Promise<void> {
  if (!taskId) return
  const pending = backtestRequests.get(taskId)
  if (pending) return pending
  if (!findBacktestTask(taskId)) trackBacktest({ task_id: taskId, running: true }, '策略回测', '/strategies', false)
  const task = findBacktestTask(taskId)!
  if (!task.running && task.backtestProgress) return

  const requestEpoch = epoch
  const signal = controller?.signal
  const isCurrent = () => requestEpoch === epoch && !signal?.aborted && findBacktestTask(taskId) === task
  const request = (async () => {
    try {
      const result = await fetchBacktestStatus(taskId, signal)
      if (!isCurrent()) return
      const progress =
        result.task_id === taskId
          ? result
          : { task_id: taskId, running: false, failed: true, error: BACKTEST_IDENTITY_ERROR }
      trackBacktest(progress, task.title, task.href)
    } catch (reason) {
      if (isCurrent()) task.syncError = syncErrorMessage(reason)
      persist()
    }
  })()
  backtestRequests.set(taskId, request)
  try {
    await request
  } finally {
    if (backtestRequests.get(taskId) === request) backtestRequests.delete(taskId)
  }
}

export async function refreshWorkspaceTasks() {
  const requestEpoch = epoch
  const signal = controller?.signal
  const tasks = workspaceTasks.value.filter((task) => task.running)
  // Production has a shared list endpoint; fetch it once per tick.
  const production = tasks.some((task) => task.kind === 'production')
    ? getJson<{ runs: Run[] }>('/api/codex/runs', signal, true)
    : null
  await Promise.allSettled(
    tasks.map(async (task) => {
      if (task.kind === 'backtest') return refreshBacktestTask(task.id)
      // A page update or another poll replaces the task object. Only the request
      // for the still-current snapshot may publish progress or a sync error.
      const isCurrent = () =>
        requestEpoch === epoch &&
        !signal?.aborted &&
        workspaceTasks.value.find((item) => item.key === task.key) === task
      try {
        if (task.kind === 'production') {
          const result = await production!
          const run = result.runs.find((item) => item.task_id === task.id)
          if (!isCurrent()) return
          if (!run) throw new Error('生产记录暂不可用，请打开详情确认')
          trackProduction(run)
        } else {
          const result = await assistantConversation(task.name!, task.id, signal)
          if (isCurrent()) trackAssistant(task.name!, result.conversation)
        }
      } catch (reason) {
        if (!isCurrent()) return
        const current = workspaceTasks.value.find((item) => item.key === task.key)
        if (!current) return
        current.syncError = syncErrorMessage(reason)
      }
    }),
  )
  persist()
}
export function startWorkspaceTracking() {
  if (enabled) return
  enabled = true
  epoch += 1
  controller = new AbortController()
  const exportIds = new Set(Object.values(cacheExportTasks.value).map((task) => task.taskId))
  try {
    const stored: unknown = JSON.parse(window.sessionStorage.getItem(STORAGE_KEY) || '[]')
    if (Array.isArray(stored))
      workspaceTasks.value = stored
        .filter(
          (item): item is WorkspaceTask =>
            item &&
            ['backtest', 'production', 'assistant'].includes(item.kind) &&
            typeof item.id === 'string' &&
            (item.kind !== 'backtest' || !exportIds.has(item.id)) &&
            typeof item.key === 'string' &&
            typeof item.href === 'string' &&
            /^\/(strategies|strategy-production)([/?]|$)/.test(item.href) &&
            typeof item.running === 'boolean' &&
            Number.isFinite(item.started) &&
            (item.kind !== 'assistant' || typeof item.name === 'string'),
        )
        .slice(0, 60)
  } catch {
    /* Retain current state when browser storage is unavailable. */
  }
  const tracked = loadTrackedStrategyRunId()
  if (exportIds.has(tracked)) {
    storeTrackedStrategyRunId('')
  } else if (tracked && !findBacktestTask(tracked)) {
    trackBacktest(
      { task_id: tracked, running: true, total: 0, completed: 0, results: [] },
      '策略回测',
      '/strategies',
      false,
    )
  }
  const currentEpoch = epoch
  async function poll() {
    await refreshWorkspaceTasks()
    if (enabled && epoch === currentEpoch) timer = setTimeout(poll, 3000)
  }
  void poll()
}
export function stopWorkspaceTracking() {
  enabled = false
  epoch += 1
  clearTimeout(timer)
  controller?.abort()
  controller = undefined
  backtestRequests.clear()
}
