import { computed, onBeforeUnmount, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { loadTrackedStrategyRunId, startBacktestRun, storeTrackedStrategyRunId } from '../../api/backtest'
import {
  BACKTEST_IDENTITY_ERROR,
  findBacktestTask,
  refreshBacktestTask,
  trackBacktest,
} from '../../stores/workspaceTasks'
import type { BacktestProgress, BacktestRunResult } from '../../types/library'

interface UseDetailBacktestOptions {
  name: MaybeRefOrGetter<string>
  loadPage: () => Promise<void>
  hasError: () => boolean
}

export function useDetailBacktest(options: UseDetailBacktestOptions) {
  const backtestActionPending = ref(false)
  const backtestActionMessage = ref('')

  const trackedTaskId = ref('')
  const task = computed(() => findBacktestTask(trackedTaskId.value))
  let trackingEpoch = 0
  let disposed = false
  let seenResultKey: string | undefined
  let loadedResultKey: string | undefined
  let pendingResult: { key: string; load: Promise<void> } | undefined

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

  function selectTask(taskId: string) {
    trackingEpoch += 1
    trackedTaskId.value = taskId
    seenResultKey = undefined
    loadedResultKey = undefined
    pendingResult = undefined
  }

  function currentResult(results: BacktestRunResult[]) {
    const name = toValue(options.name)
    const index = results.findIndex((result) => String(result.name || '').trim() === name)
    if (index < 0) return
    const result = results[index]
    return { result, key: resultKey(result, index) }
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

  async function refreshResult(result: BacktestRunResult, key: string, epoch: number) {
    if (disposed || epoch !== trackingEpoch) return
    if (pendingResult?.key !== key) {
      backtestActionMessage.value = '回测已完成，正在刷新结果。'
      pendingResult = { key, load: options.loadPage() }
    }
    const pending = pendingResult
    try {
      await pending.load
      if (disposed || epoch !== trackingEpoch || pendingResult !== pending) return
      if (!options.hasError()) loadedResultKey = key
      setResultMessage(result)
    } finally {
      if (pendingResult === pending) pendingResult = undefined
    }
  }

  async function finish(progress: BacktestProgress, epoch: number) {
    if (progress.error === BACKTEST_IDENTITY_ERROR) {
      backtestActionMessage.value = '回测失败：' + BACKTEST_IDENTITY_ERROR
      return
    }
    if (progress.cancelled) {
      const reason = String(progress.error || '').trim()
      backtestActionMessage.value =
        reason && reason !== 'cancelled' ? `回测已取消：${reason}` : '回测已取消，未生成新的结果。'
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
      return
    }

    if (progress.failed && !results.some(isFailedResult)) {
      backtestActionMessage.value = `回测失败：${String(progress.error || '').trim() || '任务执行失败，未生成可用结果。'}`
      return
    }

    const current = currentResult(results)
    if (!current) {
      backtestActionMessage.value = results.length
        ? '运行中的回测任务已结束，但该任务不包含当前策略。'
        : '回测任务已结束，但未返回当前策略的执行结果。'
      return
    }
    if (loadedResultKey === current.key) setResultMessage(current.result)
    else await refreshResult(current.result, current.key, epoch)
  }

  watch(
    () => task.value?.backtestProgress,
    async (progress) => {
      if (!progress) return
      const epoch = trackingEpoch
      backtestActionPending.value = true
      try {
        if (!progress.running) {
          await finish(progress, epoch)
          return
        }
        const completed = Number(progress.completed || 0)
        const total = Number(progress.total || 0)
        const current = String(progress.current || '').trim()
        const count = '回测中 ' + completed + '/' + total
        backtestActionMessage.value = current ? count + '，当前 ' + current : count
        const result = currentResult(progress.results || [])
        if (
          result &&
          result.key !== seenResultKey &&
          (isFailedResult(result.result) || isSuccessfulResult(result.result))
        ) {
          seenResultKey = result.key
          await refreshResult(result.result, result.key, epoch)
        }
      } catch {
        if (!disposed && epoch === trackingEpoch) backtestActionMessage.value = '回测结果刷新失败，请重新加载。'
      } finally {
        if (!disposed && epoch === trackingEpoch && !progress.running) backtestActionPending.value = false
      }
    },
  )

  watch(
    () => task.value?.syncError,
    (error) => {
      if (error) backtestActionMessage.value = '回测状态同步失败，正在重试。'
    },
  )

  function reset() {
    selectTask(loadTrackedStrategyRunId())
    backtestActionPending.value = false
    backtestActionMessage.value = ''
    void refreshBacktestTask(trackedTaskId.value)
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
      const progress = response.data?.progress
      if (response.ok || (response.status === 409 && progress)) {
        if (!progress?.task_id) {
          backtestActionMessage.value = '启动失败：服务未返回可跟踪的任务标识。'
          return false
        }
        accepted = true
        storeTrackedStrategyRunId(progress.task_id)
        selectTask(progress.task_id)
        trackBacktest(progress, '策略回测', '/strategies/' + encodeURIComponent(name))
        const current = String(progress.current || '').trim()
        backtestActionMessage.value = response.ok
          ? '回测任务已提交，正在等待执行结果。'
          : current
            ? '已有回测任务在运行，正在跟踪：' + current
            : '已有回测任务在运行，正在跟踪任务进度。'
        await refreshBacktestTask(progress.task_id)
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
  })

  return {
    backtestActionPending,
    backtestActionMessage,
    rerunCurrentStrategy,
    reset,
  }
}
