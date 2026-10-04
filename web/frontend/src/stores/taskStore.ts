import { computed, reactive } from 'vue'

export interface BacktestTaskInfo {
  id: string
  title: string
  status: 'idle' | 'running' | 'completed' | 'failed'
  percent: number | null
  message: string
  startedAt: number
  finishedAt?: number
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
  if (state.taskHistory.length > 20) {
    state.taskHistory.pop()
  }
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
}

export function clearFinishedTask(): void {
  if (state.currentTask && state.currentTask.status !== 'running') {
    state.currentTask = null
  }
}
