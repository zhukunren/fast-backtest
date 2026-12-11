import { registerLocalTaskPolling, trackBacktest } from '../../stores/workspaceTasks'
import { onBeforeUnmount, ref, toValue, type MaybeRefOrGetter } from 'vue'
import {
  fetchBacktestStatus,
  loadTrackedStrategyRunId,
  startBacktestRun,
  storeTrackedStrategyRunId,
} from '../../api/backtest'
import type { BacktestProgress, BacktestRunResult } from '../../types/library'

interface UseDetailBacktestPollingOptions {
  name: MaybeRefOrGetter<string>
  loadPage: () => Promise<void>
  hasError: () => boolean
}

export function useDetailBacktestPolling(options: UseDetailBacktestPollingOptions) {
  const backtestActionPending = ref(false)
  const backtestActionMessage = ref('')

  let pollTimer: number | null = null
  let statusRequestPending = false
  let statusSyncQueued = false
  let trackedTaskId = loadTrackedStrategyRunId()
  let trackingActive = Boolean(trackedTaskId)
  let trackingEpoch = 0
  let disposed = false
  const releaseTaskPolling = registerLocalTaskPolling(
    (task) => trackingActive && task.kind === 'backtest' && task.id === trackedTaskId,
  )
  onBeforeUnmount(releaseTaskPolling)
  const handledResultKeys = new Set<string>()
  const loadedResultKeys = new Set<string>()

  function isFailedResult(result: BacktestRunResult): boolean {
    if (!result || typeof result !== 'object') return true
    const status = String(result.status || '')
      .trim()
      .toLowerCase()
    return (
      status === 'failed' ||
      status === 'config_failed' ||
      status === 'error' ||
      status.includes('failed') ||
      Boolean(String(result.error || '').trim())
    )
  }

  function isSuccessfulResult(result: BacktestRunResult): boolean {
    if (!result || typeof result !== 'object') return false
    const status = String(result.status || '')
      .trim()
      .toLowerCase()
    return (
      !String(result.error || '').trim() && (status === 'completed' || status === 'cached' || status === 'no_signal')
    )
  }

  function hasSettledTask(progress: BacktestProgress): boolean {
    return Boolean(
      String(progress.task_id || '').trim() &&
      !progress.running &&
      ((Array.isArray(progress.results) && progress.results.length > 0) ||
        Boolean(progress.failed) ||
        Boolean(String(progress.error || '').trim())),
    )
  }

  function resultKey(result: BacktestRunResult, index: number): string {
    return [
      index,
      String(result.name || result.module || '').trim(),
      String(result.status || '')
        .trim()
        .toLowerCase(),
      String(result.duration_sec ?? ''),
      String(result.error || '').trim(),
    ].join('|')
  }

  function beginTracking(progress?: BacktestProgress | null) {
    trackingEpoch += 1
    trackingActive = true
    trackedTaskId = String(progress?.task_id || '').trim()
    storeTrackedStrategyRunId(trackedTaskId)
    if (progress?.task_id)
      trackBacktest(progress, '策略回测', `/strategies/${encodeURIComponent(toValue(options.name))}`)
    handledResultKeys.clear()
    loadedResultKeys.clear()
  }

  function collectNewResults(progress: BacktestProgress): Array<{ result: BacktestRunResult; key: string }> {
    const taskId = String(progress.task_id || '').trim()
    if (taskId && trackedTaskId && taskId !== trackedTaskId) {
      return []
    } else if (taskId && !trackedTaskId) {
      trackedTaskId = taskId
    }

    const results = Array.isArray(progress.results) ? progress.results : []
    const fresh: Array<{ result: BacktestRunResult; key: string }> = []
    results.forEach((result, index) => {
      const key = resultKey(result, index)
      if (handledResultKeys.has(key)) return
      handledResultKeys.add(key)
      fresh.push({ result, key })
    })
    return fresh
  }

  function errorMessage(result: BacktestRunResult): string {
    const errorText = String(result.error || '').trim()
    if (errorText) return errorText
    return String(result.status || '')
      .trim()
      .toLowerCase() === 'config_failed'
      ? '策略配置校验失败。'
      : '回测执行失败，任务未生成可用结果。'
  }

  function setResultMessage(result: BacktestRunResult) {
    if (isFailedResult(result)) {
      backtestActionMessage.value = `回测失败：${errorMessage(result)}`
      return
    }

    if (!isSuccessfulResult(result)) {
      const status = String(result.status || '').trim() || '未知状态'
      backtestActionMessage.value = `回测任务已结束，但未确认成功：${status}`
      return
    }

    const noSignal =
      String(result.status || '')
        .trim()
        .toLowerCase() === 'no_signal'
    backtestActionMessage.value = noSignal
      ? options.hasError()
        ? '回测完成，但未产生交易信号，因此没有可展示的新结果。'
        : '回测完成，当前区间未产生交易信号。'
      : options.hasError()
        ? '回测已完成，但最新结果加载失败，请使用“重新加载”重试。'
        : '已加载最新回测结果。'
  }

  async function refreshResult(result: BacktestRunResult, key: string, epoch = trackingEpoch) {
    if (!isFailedResult(result) && !isSuccessfulResult(result)) return
    if (disposed || epoch !== trackingEpoch) return
    backtestActionMessage.value = '回测已完成，正在刷新结果。'
    await options.loadPage()
    if (disposed || epoch !== trackingEpoch) return
    if (!options.hasError()) loadedResultKeys.add(key)
    setResultMessage(result)
  }

  async function finish(progress: BacktestProgress, epoch = trackingEpoch) {
    if (disposed || epoch !== trackingEpoch) return
    stopPolling()
    trackingActive = false
    storeTrackedStrategyRunId('')

    if (progress.cancelled) {
      const reason = String((progress as BacktestProgress & { error?: string }).error || '').trim()
      backtestActionMessage.value =
        reason && reason !== 'cancelled' ? `回测已取消：${reason}` : '回测已取消，未生成新的结果。'
      backtestActionPending.value = false
      return
    }

    const total = Number(progress.total)
    const completed = Number(progress.completed)
    const results = Array.isArray(progress.results) ? progress.results : []
    if (
      !Number.isInteger(total) ||
      total <= 0 ||
      !Number.isInteger(completed) ||
      completed !== total ||
      results.length !== total
    ) {
      const reason = String(progress.error || '').trim()
      const detail = reason ? `：${reason}` : ''
      backtestActionMessage.value = `回测失败：任务未完整结束（已完成 ${Number.isFinite(completed) ? completed : 0}/${Number.isFinite(total) ? total : 0}）。${detail}`
      backtestActionPending.value = false
      return
    }

    if (progress.failed && !results.some(isFailedResult)) {
      backtestActionMessage.value = `回测失败：${String(progress.error || '').trim() || '任务执行失败，未生成可用结果。'}`
      backtestActionPending.value = false
      return
    }

    const currentName = toValue(options.name)
    const currentIndex = results.findIndex((result) => String(result.name || '').trim() === currentName)
    const currentResult = currentIndex >= 0 ? results[currentIndex] : undefined
    if (!currentResult) {
      backtestActionMessage.value = results.length
        ? '运行中的回测任务已结束，但该任务不包含当前策略。'
        : '回测任务已结束，但未返回当前策略的执行结果。'
      backtestActionPending.value = false
      return
    }

    const key = resultKey(currentResult, currentIndex)
    if (!loadedResultKeys.has(key)) {
      await refreshResult(currentResult, key, epoch)
      if (disposed || epoch !== trackingEpoch) return
      backtestActionPending.value = false
      return
    }
    setResultMessage(currentResult)
    backtestActionPending.value = false
  }

  async function pollStatus() {
    if (!trackedTaskId) return
    if (statusRequestPending) {
      statusSyncQueued = true
      return
    }
    statusRequestPending = true
    const requestEpoch = trackingEpoch
    try {
      const progress = await fetchBacktestStatus(trackedTaskId)
      if (disposed || requestEpoch !== trackingEpoch) return
      const nextTaskId = String(progress.task_id || '').trim()
      if (nextTaskId === trackedTaskId) trackBacktest(progress)
      if (trackingActive && trackedTaskId && nextTaskId !== trackedTaskId) {
        trackingActive = false
        storeTrackedStrategyRunId('')
        stopPolling()
        backtestActionPending.value = false
        backtestActionMessage.value = '回测失败：任务身份已变化，未确认原任务结果。'
        return
      }
      if (progress.running) {
        if (!trackingActive) beginTracking(progress)
        const freshResults = collectNewResults(progress)
        const completed = Number(progress.completed || 0)
        const total = Number(progress.total || 0)
        const current = String(progress.current || '').trim()
        backtestActionPending.value = true
        ensurePolling()
        backtestActionMessage.value = current
          ? `回测中 ${completed}/${total}，当前 ${current}`
          : `回测中 ${completed}/${total}`
        const currentName = toValue(options.name)
        const currentResult = freshResults.find(({ result }) => String(result.name || '').trim() === currentName)
        if (currentResult) await refreshResult(currentResult.result, currentResult.key)
        return
      }
      if (!trackingActive) {
        if (hasSettledTask(progress)) await options.loadPage()
        return
      }
      collectNewResults(progress)
      await finish(progress, trackingEpoch)
    } catch {
      backtestActionMessage.value = '回测状态同步失败，正在重试。'
    } finally {
      statusRequestPending = false
      if (statusSyncQueued && !disposed) {
        statusSyncQueued = false
        void pollStatus()
      }
    }
  }

  function ensurePolling() {
    if (pollTimer != null) return
    pollTimer = window.setInterval(() => {
      void pollStatus()
    }, 2000)
  }

  function stopPolling() {
    if (pollTimer == null) return
    window.clearInterval(pollTimer)
    pollTimer = null
  }

  function reset() {
    trackingEpoch += 1
    statusSyncQueued = false
    stopPolling()
    trackedTaskId = loadTrackedStrategyRunId()
    trackingActive = Boolean(trackedTaskId)
    handledResultKeys.clear()
    loadedResultKeys.clear()
    backtestActionPending.value = false
    backtestActionMessage.value = ''
    if (trackedTaskId && !disposed) void pollStatus()
  }

  async function rerunCurrentStrategy(dates?: { start_time?: string; end_time?: string }): Promise<boolean> {
    if (backtestActionPending.value) return false
    backtestActionPending.value = true
    backtestActionMessage.value = ''
    let accepted = false
    try {
      const name = toValue(options.name)
      const response = await startBacktestRun({
        names: [name],
        ...(dates && Object.keys(dates).length ? { date_overrides: { [name]: dates } } : {}),
      })
      if (response.ok) {
        if (!String(response.data?.progress?.task_id || '').trim()) {
          backtestActionMessage.value = '启动失败：服务未返回可跟踪的任务标识。'
          return false
        }
        accepted = true
        beginTracking(response.data?.progress)
        backtestActionMessage.value = '回测任务已提交，正在等待执行结果。'
        ensurePolling()
        await pollStatus()
        return true
      }
      if (response.status === 409 && response.data?.progress) {
        accepted = true
        const progress = response.data.progress
        beginTracking(progress)
        const current = String(progress.current || '').trim()
        backtestActionMessage.value = current
          ? `已有回测任务在运行，正在跟踪：${current}`
          : '已有回测任务在运行，正在跟踪任务进度。'
        ensurePolling()
        await pollStatus()
        return true
      }
      if (response.status === 409) {
        backtestActionMessage.value = '已有回测任务在运行，但未返回可跟踪的任务进度。'
        return false
      }
      backtestActionMessage.value = response.data?.error
        ? `启动失败：${response.data.error}`
        : '启动回测失败，请稍后重试。'
    } catch (error) {
      backtestActionMessage.value = error instanceof Error ? `启动失败：${error.message}` : '启动回测失败，请稍后重试。'
    } finally {
      if (!accepted) backtestActionPending.value = false
    }
    return false
  }

  onBeforeUnmount(() => {
    disposed = true
    trackingEpoch += 1
    statusSyncQueued = false
    stopPolling()
  })

  return {
    backtestActionPending,
    backtestActionMessage,
    rerunCurrentStrategy,
    reset,
  }
}
