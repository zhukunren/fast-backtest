import type { BacktestProgress, BacktestRunResult } from '../types/library'

export interface CacheExportTask {
  taskId: string
  strategyName: string
  progress?: BacktestProgress
  syncError?: string
  unavailable?: boolean
}

export type CacheExportTaskStatus =
  'pending' | 'queued' | 'running' | 'cancelling' | 'completed' | 'failed' | 'cancelled' | 'unavailable'

function successfulResult(result: BacktestRunResult): boolean {
  return (
    !!result &&
    typeof result === 'object' &&
    ['completed', 'cached', 'no_signal'].includes(
      String(result.status || '')
        .trim()
        .toLowerCase(),
    ) &&
    !String(result.error || '').trim()
  )
}

function completeWorkCount(progress: BacktestProgress): boolean {
  const { total, completed, results } = progress
  return (
    Number.isInteger(total) &&
    Number(total) > 0 &&
    completed === total &&
    Array.isArray(results) &&
    results.length === total
  )
}

function completeResults(progress: BacktestProgress): boolean {
  return completeWorkCount(progress) && !!progress.results?.every(successfulResult)
}

export function cacheExportTaskStatus(task: CacheExportTask): CacheExportTaskStatus {
  if (task.unavailable) return 'unavailable'
  const progress = task.progress
  if (!progress) return 'pending'
  if (progress.task_id && progress.task_id !== task.taskId) return 'failed'
  const status = String(progress.status || '')
    .trim()
    .toLowerCase()
  if (progress.running) {
    if (status === 'cancelling' || progress.cancellation_requested) return 'cancelling'
    return status === 'queued' ? 'queued' : 'running'
  }
  if (progress.cancelled || status === 'cancelled') return 'cancelled'
  if (progress.failed || status === 'failed' || String(progress.error || '').trim()) return 'failed'
  return completeResults(progress) ? 'completed' : 'failed'
}

export function cacheExportTaskPercent(task: CacheExportTask): number | null {
  const status = cacheExportTaskStatus(task)
  if (status === 'completed') return 100
  if (status === 'pending' || status === 'unavailable') return null
  const { total, completed } = task.progress || {}
  if (!Number.isInteger(total) || Number(total) <= 0 || !Number.isInteger(completed) || Number(completed) < 0)
    return null
  if (task.progress?.running && total === 1) return null
  return Math.min(100, (Number(completed) / Number(total)) * 100)
}

export function cacheExportTaskMessage(task: CacheExportTask): string {
  const status = cacheExportTaskStatus(task)
  if (status === 'pending') return '任务已提交，正在获取进度。'
  if (status === 'unavailable') return '无法找到任务记录，请刷新任务状态。'
  if (status === 'queued') return '任务已进入队列，等待执行。'
  if (status === 'running') {
    const current = String(task.progress?.current || '').trim()
    return current ? `正在回测并导出缓存：${current}` : '正在回测并导出缓存。'
  }
  if (status === 'cancelling') return '正在取消任务，等待运行中的任务结束。'
  if (status === 'completed') return '缓存导出完成，可在策略详情查看结果。'
  if (status === 'cancelled') return '缓存导出已取消。'
  if (task.progress?.task_id && task.progress.task_id !== task.taskId) return '任务标识不一致，未确认缓存导出结果。'
  if (task.progress && !task.progress.failed && !task.progress.error && !completeWorkCount(task.progress))
    return '任务未完整结束，未确认缓存导出成功。'
  return '回测或缓存导出失败，请查看任务详情。'
}
