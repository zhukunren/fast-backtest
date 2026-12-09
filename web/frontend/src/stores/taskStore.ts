import { computed, reactive } from 'vue'
import {
  cacheExportTaskMessage,
  cacheExportTaskPercent,
  cacheExportTaskStatus,
  type CacheExportTask,
} from '../utils/cacheExportTask'

export interface BacktestTaskInfo {
  id: string
  title: string
  status: 'idle' | 'running' | 'completed' | 'failed' | 'cancelled'
  percent: number | null
  message: string
  startedAt: number
  finishedAt?: number
  cacheExport?: CacheExportTask
}

interface TaskState {
  currentTask: BacktestTaskInfo | null
  taskHistory: BacktestTaskInfo[]
  drawerOpen: boolean
}

const state = reactive<TaskState>({
  currentTask: null,
  taskHistory: [],
  drawerOpen: false,
})

export const currentBacktestTask = computed(() => state.currentTask)
export const isBacktestRunning = computed(() => state.currentTask?.status === 'running')
export const taskHistoryList = computed(() => state.taskHistory)
export const isTaskDrawerOpen = computed(() => state.drawerOpen)

export function setTaskDrawerOpen(open: boolean): void {
  state.drawerOpen = open
}

export function toggleTaskDrawer(): void {
  state.drawerOpen = !state.drawerOpen
}

function trimTaskHistory(): void {
  const activeCount = state.taskHistory.filter((task) => task.status === 'running').length
  const finishedLimit = Math.max(0, 20 - activeCount)
  let finishedCount = 0
  state.taskHistory = state.taskHistory.filter((task) => {
    if (task.status === 'running') return true
    finishedCount += 1
    return finishedCount <= finishedLimit
  })
}

export function registerTaskStarted(id: string, title = '策略回测'): void {
  const task: BacktestTaskInfo = {
    id,
    title,
    status: 'running',
    percent: 0,
    message: '任务初始化中...',
    startedAt: Date.now(),
  }
  state.currentTask = task
  const existingIdx = state.taskHistory.findIndex((item) => item.id === id)
  if (existingIdx >= 0) {
    state.taskHistory[existingIdx] = task
  } else {
    state.taskHistory.unshift(task)
  }
  trimTaskHistory()
}

export function updateTaskProgress(id: string, percent: number | null, message: string): void {
  if (state.currentTask && state.currentTask.id === id) {
    state.currentTask.percent = percent
    state.currentTask.message = message
  }
  const inHistory = state.taskHistory.find((item) => item.id === id)
  if (inHistory) {
    inHistory.percent = percent
    inHistory.message = message
  }
}

export function registerTaskCompleted(id: string, success: boolean, message: string): void {
  const status = success ? 'completed' : 'failed'
  if (state.currentTask && state.currentTask.id === id) {
    state.currentTask.status = status
    state.currentTask.percent = success ? 100 : state.currentTask.percent
    state.currentTask.message = message
    state.currentTask.finishedAt = Date.now()
  }
  const inHistory = state.taskHistory.find((item) => item.id === id)
  if (inHistory) {
    inHistory.status = status
    inHistory.percent = success ? 100 : inHistory.percent
    inHistory.message = message
    inHistory.finishedAt = Date.now()
  }
  trimTaskHistory()
  promoteActiveTask()
}

function promoteActiveTask(): void {
  if (state.currentTask?.status === 'running') return
  const activeTask = state.taskHistory.find((task) => task.status === 'running')
  if (activeTask) state.currentTask = activeTask
}

export function clearFinishedTask(): void {
  if (state.currentTask && state.currentTask.status !== 'running') {
    state.currentTask = null
  }
}

export function syncCacheExportTask(cacheExport: CacheExportTask): void {
  const taskStatus = cacheExportTaskStatus(cacheExport)
  const status = ['pending', 'queued', 'running', 'cancelling'].includes(taskStatus)
    ? 'running'
    : taskStatus === 'completed'
      ? 'completed'
      : taskStatus === 'cancelled'
        ? 'cancelled'
        : 'failed'
  const existing = state.taskHistory.find((task) => task.id === cacheExport.taskId)
  const startTime = cacheExport.progress?.start_time || cacheExport.progress?.queued_at
  const task: BacktestTaskInfo = {
    id: cacheExport.taskId,
    title: `${cacheExport.strategyName} · 缓存导出`,
    status,
    percent: cacheExportTaskPercent(cacheExport),
    message: cacheExportTaskMessage(cacheExport),
    startedAt: startTime ? startTime * 1000 : existing?.startedAt || Date.now(),
    finishedAt: status === 'running' ? undefined : existing?.finishedAt || Date.now(),
    cacheExport,
  }
  if (existing) Object.assign(existing, task)
  else {
    state.taskHistory.unshift(task)
  }
  trimTaskHistory()
  if (!state.currentTask || !existing || state.currentTask.id === task.id) state.currentTask = existing || task
  promoteActiveTask()
}
