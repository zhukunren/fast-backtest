import { computed, reactive, ref } from 'vue'
import { fetchBacktestStatus } from '../api/backtest'
import { HttpError } from '../api/http'
import type { BacktestProgress } from '../types/library'
import { cacheExportTaskStatus, type CacheExportTask } from '../utils/cacheExportTask'

export const CACHE_EXPORT_TASK_STORAGE_KEY = 'jshs.codexCacheExportTasks'
const tasks = reactive<Record<string, CacheExportTask>>({})
export const cacheExportTasks = computed(() => tasks)
const requests = new Map<string, AbortController>()
let timer: ReturnType<typeof setTimeout> | null = null
let enabled = false
let epoch = 0

interface ExportHistoryEntry {
  task: CacheExportTask
  status: 'running' | 'completed' | 'cancelled' | 'failed'
  startedAt: number
}

export const cacheExportHistory = ref<ExportHistoryEntry[]>([])
const currentExportId = ref('')
export const currentExport = computed(() =>
  cacheExportHistory.value.find(({ task }) => task.taskId === currentExportId.value),
)

function exportHistoryStatus(task: CacheExportTask): ExportHistoryEntry['status'] {
  const status = cacheExportTaskStatus(task)
  if (status === 'completed' || status === 'cancelled') return status
  if (status === 'failed' || status === 'unavailable') return 'failed'
  return 'running'
}

export function isCacheExportTaskActive(task?: CacheExportTask): boolean {
  return !!task && exportHistoryStatus(task) === 'running'
}

export function clearFinishedExport() {
  if (currentExport.value?.status !== 'running') currentExportId.value = ''
}

function recordExport(task: CacheExportTask) {
  const history = cacheExportHistory.value
  const index = history.findIndex((entry) => entry.task.taskId === task.taskId)
  const start = task.progress?.start_time || task.progress?.queued_at
  const entry: ExportHistoryEntry = {
    task,
    status: exportHistoryStatus(task),
    startedAt: start ? start * 1000 : history[index]?.startedAt || Date.now(),
  }
  if (index < 0) history.unshift(entry)
  else history[index] = entry
  if (!currentExport.value || index < 0) currentExportId.value = task.taskId

  const running = history.filter((item) => item.status === 'running')
  if (running[0] && currentExport.value?.status !== 'running') currentExportId.value = running[0].task.taskId
  if (history.length > Math.max(20, running.length)) {
    const finished = history.filter((item) => item.status !== 'running').slice(0, Math.max(0, 20 - running.length))
    cacheExportHistory.value = history.filter((item) => item.status === 'running' || finished.includes(item))
  }
}

function persistTasks() {
  try {
    const allEntries = Object.entries(tasks)
    const activeEntries = allEntries.filter(([, task]) => isCacheExportTaskActive(task))
    const historySlots = Math.max(0, 20 - activeEntries.length)
    const finishedEntries = historySlots
      ? allEntries.filter(([, task]) => !isCacheExportTaskActive(task)).slice(-historySlots)
      : []
    const entries = [...finishedEntries, ...activeEntries].map(([runId, task]) => [
      runId,
      {
        taskId: task.taskId,
        strategyName: task.strategyName,
      },
    ])
    window.sessionStorage.setItem(CACHE_EXPORT_TASK_STORAGE_KEY, JSON.stringify(Object.fromEntries(entries)))
  } catch {
    // Tracking in this session remains available if browser storage is disabled.
  }
}

function restoreTasks() {
  try {
    const saved: unknown = JSON.parse(window.sessionStorage.getItem(CACHE_EXPORT_TASK_STORAGE_KEY) || '{}')
    if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return
    for (const [runId, value] of Object.entries(saved)) {
      if (!value || typeof value !== 'object' || !runId) continue
      const { taskId, strategyName } = value as Record<string, unknown>
      if (typeof taskId !== 'string' || !taskId.trim() || typeof strategyName !== 'string' || !strategyName.trim())
        continue
      if (!tasks[runId]) tasks[runId] = { taskId, strategyName }
    }
  } catch {
    // Invalid saved records do not prevent new cache exports.
  }
}

function schedule(delay = 1000) {
  if (!enabled || timer != null || !Object.values(tasks).some(isCacheExportTaskActive)) return
  timer = setTimeout(async () => {
    timer = null
    await Promise.allSettled(
      Object.entries(tasks)
        .filter(([, task]) => isCacheExportTaskActive(task))
        .map(([runId]) => refreshCacheExportTask(runId)),
    )
    schedule()
  }, delay)
}

export function startCacheExportTracking() {
  if (enabled) return
  enabled = true
  restoreTasks()
  for (const task of Object.values(tasks)) recordExport(task)
  schedule(0)
}

export function trackCacheExportTask(runId: string, strategyName: string, progress: BacktestProgress) {
  const taskId = String(progress?.task_id || '').trim()
  if (!taskId) throw new Error('缓存导出任务未返回任务编号，请刷新任务状态后重试。')
  requests.get(runId)?.abort()
  requests.delete(runId)
  const task = { taskId, strategyName, progress }
  delete tasks[runId]
  tasks[runId] = task
  enabled = true
  persistTasks()
  recordExport(task)
  schedule()
}

async function readCacheExportTask(task: CacheExportTask, signal: AbortSignal): Promise<CacheExportTask> {
  try {
    const progress = await fetchBacktestStatus(task.taskId, signal)
    if (progress.task_id !== task.taskId)
      return { ...task, unavailable: true, syncError: '任务编号不匹配，无法确认本次缓存导出的结果。' }
    return { taskId: task.taskId, strategyName: task.strategyName, progress }
  } catch (error) {
    return {
      ...task,
      unavailable: error instanceof HttpError && error.status === 404,
      syncError:
        error instanceof HttpError && error.status === 404
          ? '缓存导出任务记录不可用，请重新查询或发起导出。'
          : error instanceof HttpError && error.status === 401
            ? '无法读取任务状态，请重新验证访问令牌。'
            : isCacheExportTaskActive(task)
              ? '任务状态同步失败，正在重试。'
              : '任务状态同步失败，请刷新任务状态。',
    }
  }
}

export async function refreshCacheExportTask(runId: string) {
  const task = tasks[runId]
  if (!enabled || !task || requests.has(runId)) return
  const requestEpoch = epoch
  const taskId = task.taskId
  const controller = new AbortController()
  requests.set(runId, controller)
  try {
    const updated = await readCacheExportTask(task, controller.signal)
    if (requestEpoch !== epoch || tasks[runId]?.taskId !== taskId || controller.signal.aborted) return
    tasks[runId] = updated
  } finally {
    if (requests.get(runId) === controller) requests.delete(runId)
    if (requestEpoch === epoch && tasks[runId]?.taskId === taskId && !controller.signal.aborted) {
      recordExport(tasks[runId]!)
      schedule()
    }
  }
}

export function stopCacheExportTracking() {
  enabled = false
  epoch += 1
  if (timer != null) clearTimeout(timer)
  timer = null
  for (const controller of requests.values()) controller.abort()
  requests.clear()
}

export async function refreshCacheExportTaskById(taskId: string) {
  const runId = Object.keys(tasks).find((id) => tasks[id]?.taskId === taskId)
  if (runId) return refreshCacheExportTask(runId)
  const task = cacheExportHistory.value.find((entry) => entry.task.taskId === taskId)?.task
  const requestKey = `history:${taskId}`
  if (!enabled || !task || requests.has(requestKey)) return
  const requestEpoch = epoch
  const controller = new AbortController()
  requests.set(requestKey, controller)
  try {
    const updated = await readCacheExportTask(task, controller.signal)
    if (
      requestEpoch === epoch &&
      !controller.signal.aborted &&
      cacheExportHistory.value.some((entry) => entry.task.taskId === taskId)
    )
      recordExport(updated)
  } finally {
    if (requests.get(requestKey) === controller) requests.delete(requestKey)
  }
}
