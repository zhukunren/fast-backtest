import { beforeEach, describe, expect, it } from 'vitest'
import {
  clearFinishedTask,
  currentBacktestTask,
  isBacktestRunning,
  isTaskDrawerOpen,
  registerTaskCompleted,
  registerTaskStarted,
  setTaskDrawerOpen,
  taskHistoryList,
  toggleTaskDrawer,
  updateTaskProgress,
} from './taskStore'

describe('taskStore', () => {
  beforeEach(() => {
    setTaskDrawerOpen(false)
  })

  it('manages task drawer open/close/toggle', () => {
    expect(isTaskDrawerOpen.value).toBe(false)
    setTaskDrawerOpen(true)
    expect(isTaskDrawerOpen.value).toBe(true)
    toggleTaskDrawer()
    expect(isTaskDrawerOpen.value).toBe(false)
    toggleTaskDrawer()
    expect(isTaskDrawerOpen.value).toBe(true)
  })

  it('registers, updates, and finishes a backtest task', () => {
    registerTaskStarted('test-task-1', '测试动量策略回测')
    expect(currentBacktestTask.value?.id).toBe('test-task-1')
    expect(currentBacktestTask.value?.status).toBe('running')
    expect(isBacktestRunning.value).toBe(true)
    expect(taskHistoryList.value).toHaveLength(1)

    updateTaskProgress('test-task-1', 50, '回测计算中 50%')
    expect(currentBacktestTask.value?.percent).toBe(50)
    expect(currentBacktestTask.value?.message).toBe('回测计算中 50%')

    registerTaskCompleted('test-task-1', true, '回测完成')
    expect(currentBacktestTask.value?.status).toBe('completed')
    expect(isBacktestRunning.value).toBe(false)

    clearFinishedTask()
    expect(currentBacktestTask.value).toBeNull()
  })
})
