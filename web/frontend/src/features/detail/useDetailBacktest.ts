import { computed, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { loadTrackedStrategyRunId, startBacktestRun, storeTrackedStrategyRunId } from '../../api/backtest'
import {
  BACKTEST_IDENTITY_ERROR,
  findBacktestTask,
  refreshBacktestTask,
  trackBacktest,
} from '../../stores/workspaceTasks'
import type { BacktestProgress, BacktestRunResult } from '../../types/library'

export function useDetailBacktest(strategyName: MaybeRefOrGetter<string>) {
  const backtestActionPending = ref(false)
  const backtestActionMessage = ref('')

  const trackedTaskId = ref('')
  const task = computed(() => findBacktestTask(trackedTaskId.value))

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

  function currentResult(results: BacktestRunResult[]) {
    return results.find((result) => String(result.name || '').trim() === toValue(strategyName))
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
      ? '回测完成，新结果未产生交易信号。刷新详情可查看本次结果。'
      : '回测完成，刷新详情可查看最新结果。'
  }

  function finish(progress: BacktestProgress) {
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
    setResultMessage(current)
  }

  watch(
    () => task.value?.backtestProgress,
    (progress) => {
      if (!progress) return
      backtestActionPending.value = Boolean(progress.running)
      if (!progress.running) {
        finish(progress)
        return
      }
      const result = currentResult(progress.results || [])
      if (result && (isFailedResult(result) || isSuccessfulResult(result))) {
        setResultMessage(result)
        return
      }
      const count = '回测中 ' + Number(progress.completed || 0) + '/' + Number(progress.total || 0)
      const current = String(progress.current || '').trim()
      backtestActionMessage.value = current ? count + '，当前 ' + current : count
    },
  )

  watch(
    () => task.value?.syncError,
    (error) => {
      if (error) backtestActionMessage.value = '回测状态同步失败，正在重试。'
    },
  )

  function reset() {
    trackedTaskId.value = loadTrackedStrategyRunId()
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
      const name = toValue(strategyName)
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
        trackedTaskId.value = progress.task_id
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

  return {
    backtestActionPending,
    backtestActionMessage,
    rerunCurrentStrategy,
    reset,
  }
}
