import { computed, ref } from 'vue'
import { fetchBacktestStatus, loadTrackedStrategyRunId } from '../api/backtest'
import { getJson, HttpError } from '../api/http'
import { assistantConversation, type AssistantConversation } from '../api/strategyAssistant'
import type { Run } from '../features/codex/codexTypes'
import type { BacktestProgress } from '../types/library'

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
  syncBlocked?: boolean
  lastSynced?: number
}
const STORAGE_KEY = 'jshs.workspace-tasks.v1'
export const workspaceTasks = ref<WorkspaceTask[]>([])
export const taskNotices = ref<{ key: string; title: string; message: string; href: string }[]>([])
export const workspaceRunningCount = computed(() => workspaceTasks.value.filter((task) => task.running).length)
let timer: ReturnType<typeof setTimeout> | undefined
let controller: AbortController | undefined
let enabled = false
let epoch = 0
const localPollingOwners = new Set<(task: WorkspaceTask) => boolean>()

export function registerLocalTaskPolling(owns: (task: WorkspaceTask) => boolean): () => void {
  localPollingOwners.add(owns)
  return () => localPollingOwners.delete(owns)
}

function canPoll(task: WorkspaceTask): boolean {
  return task.running && !task.syncBlocked && !Array.from(localPollingOwners).some((owns) => owns(task))
}

function persist() {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(workspaceTasks.value))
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
export function trackBacktest(progress: BacktestProgress, title = '策略回测', href = '/strategies', synced = true) {
  if (!progress.task_id) return
  const key = `backtest:${progress.task_id}`
  const old = workspaceTasks.value.find((item) => item.key === key)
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
  })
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
  })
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

export async function refreshWorkspaceTasks() {
  const requestEpoch = epoch
  const signal = controller?.signal
  const tasks = workspaceTasks.value.filter(canPoll)
  // Production has a shared list endpoint; fetch it once per tick.
  const production = tasks.some((task) => task.kind === 'production')
    ? getJson<{ runs: Run[] }>('/api/codex/runs', signal, true)
    : null
  await Promise.allSettled(
    tasks.map(async (task) => {
      // A page update or another poll replaces the task object. Only the request
      // for the still-current snapshot may publish progress or a sync error.
      const isCurrent = () =>
        requestEpoch === epoch &&
        !signal?.aborted &&
        canPoll(task) &&
        workspaceTasks.value.find((item) => item.key === task.key) === task
      try {
        if (task.kind === 'backtest') {
          const result = await fetchBacktestStatus(task.id, signal)
          if (isCurrent()) trackBacktest(result, task.title, task.href)
        } else if (task.kind === 'production') {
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
        current.syncBlocked = reason instanceof HttpError && [401, 403, 404].includes(reason.status)
        current.syncError =
          reason instanceof HttpError && reason.status === 401
            ? '连接已过期，请打开任务重新连接；后台状态待确认'
            : '暂时无法同步进度，将自动重试；后台状态待确认'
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
  try {
    const stored: unknown = JSON.parse(window.sessionStorage.getItem(STORAGE_KEY) || '[]')
    if (Array.isArray(stored))
      workspaceTasks.value = stored
        .filter(
          (item): item is WorkspaceTask =>
            item &&
            ['backtest', 'production', 'assistant'].includes(item.kind) &&
            typeof item.id === 'string' &&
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
  if (tracked && !workspaceTasks.value.some((item) => item.id === tracked)) {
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
}
