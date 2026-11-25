import { computed, ref, watch } from 'vue'
import {
  loadTrackedStrategyRunId,
  startBacktestRun,
  storeTrackedStrategyRunId,
  type BacktestRunPayload,
} from '../../api/backtest'
import {
  BACKTEST_IDENTITY_ERROR,
  findBacktestTask,
  refreshBacktestTask,
  trackBacktest,
} from '../../stores/workspaceTasks'
import type { BacktestProgress, BacktestRunResult } from '../../types/library'

interface UseCatalogBacktestOptions {
  refreshCatalog: () => Promise<boolean>
  resolveStrategyTitle: (name: string) => string
}

interface SubmitBacktestResult {
  accepted: boolean
  error?: string
}

function normalizeMessage(value: unknown): string {
  return String(value || '')
    .replace(/\s+/g, ' ')
    .trim()
}

function truncateMessage(value: string, maxLength: number): string {
  if (value.length <= maxLength) return value
  return `${value.slice(0, Math.max(1, maxLength - 1)).trimEnd()}…`
}

function isSuccessfulResult(result: BacktestRunResult): boolean {
  if (!result || typeof result !== 'object') return false
  const status = String(result.status || '')
    .trim()
    .toLowerCase()
  return !normalizeMessage(result.error) && (status === 'completed' || status === 'cached' || status === 'no_signal')
}

export function useCatalogBacktest(options: UseCatalogBacktestOptions) {
  const actionPending = ref(false)
  const trackedTaskId = ref(loadTrackedStrategyRunId())
  const task = computed(() => findBacktestTask(trackedTaskId.value))
  const progress = computed<BacktestProgress>(() => task.value?.backtestProgress ?? { running: false })
  const message = ref('')
  const messageTitle = ref('')

  const busy = computed(() => progress.value.running || actionPending.value)
  const percent = computed(() => {
    const total = Number(progress.value.total || 0)
    const completed = Number(progress.value.completed || 0)
    if (!total) return 0
    return Math.min(100, Math.max(0, (completed / total) * 100))
  })
  const statusText = computed(() => {
    if (!progress.value.running) return message.value
    const total = Number(progress.value.total || 0)
    const completed = Number(progress.value.completed || 0)
    const current = String(progress.value.current || '').trim()
    const elapsed = Number(progress.value.elapsed_sec || 0)
    const parts = [`${completed}/${total}`]
    if (current) parts.push(options.resolveStrategyTitle(current) || current)
    if (elapsed > 0) parts.push(`${elapsed.toFixed(0)} 秒`)
    return parts.join(' · ')
  })
  const statusTitle = computed(() =>
    progress.value.running ? statusText.value : messageTitle.value || statusText.value,
  )

  function setMessage(text: string, title = text) {
    message.value = text
    messageTitle.value = title
  }

  function completionMessage(value: BacktestProgress): { text: string; title: string } {
    if (value.error === BACKTEST_IDENTITY_ERROR) {
      const text = '回测失败：' + BACKTEST_IDENTITY_ERROR
      return { text, title: text }
    }
    if (value.cancelled) {
      const completed = Number(value.completed || 0)
      const total = Number(value.total || 0)
      const text = total > 0 ? `回测已取消，已完成 ${completed}/${total} 个策略。` : '回测已取消。'
      return { text, title: text }
    }

    const total = Number(value.total)
    const completed = Number(value.completed)
    const results = Array.isArray(value.results) ? value.results : []
    const progressError = normalizeMessage(value.error)
    if (
      !Number.isInteger(total) ||
      total <= 0 ||
      !Number.isInteger(completed) ||
      completed !== total ||
      results.length !== total
    ) {
      const detail = progressError ? `：${truncateMessage(progressError, 88)}` : ''
      const text = `回测失败：任务未完整结束（已完成 ${Number.isFinite(completed) ? completed : 0}/${Number.isFinite(total) ? total : 0}）。${detail}`
      return { text, title: text }
    }

    const failedResults = results.filter((result) => !isSuccessfulResult(result))
    if (value.failed && !failedResults.length) {
      const text = `回测失败：${progressError || '任务执行失败，未生成可用结果。'}`
      return { text, title: text }
    }
    if (!failedResults.length) {
      const text = '回测完成，结果已更新。'
      return { text, title: text }
    }

    const firstFailure = failedResults.find((result) => normalizeMessage(result.error)) || failedResults[0]
    const resultName = normalizeMessage(firstFailure?.name || firstFailure?.module)
    const title = options.resolveStrategyTitle(resultName)
    const strategyLabel =
      title && resultName && title !== resultName ? `${title}（${resultName}）` : title || resultName || '未知策略'
    const reason = normalizeMessage(firstFailure?.error) || normalizeMessage(firstFailure?.status) || '未返回错误详情'
    const prefix = `回测失败：${failedResults.length} 个策略失败：`
    return {
      text: `${prefix}${truncateMessage(strategyLabel, 36)}：${truncateMessage(reason, 88)}`,
      title: `${prefix}${strategyLabel}：${reason}`,
    }
  }

  watch(
    () => task.value?.backtestProgress,
    async (value, previous, onCleanup) => {
      if (!value || value.running) return
      let stale = false
      onCleanup(() => {
        stale = true
      })
      const completed = completionMessage(value)
      setMessage(completed.text, completed.title)
      if (value.error !== BACKTEST_IDENTITY_ERROR && (value.results?.length || previous?.running)) {
        const refreshed = await options.refreshCatalog()
        if (!stale && !refreshed) {
          const note = '结果刷新失败，请刷新页面重试。'
          setMessage(completed.text + ' ' + note, completed.title + '；' + note)
        }
      }
    },
    { immediate: true },
  )

  watch(
    () => task.value?.syncError,
    (error) => {
      if (error) setMessage('回测状态同步失败，正在重试。')
    },
  )

  function syncStatus() {
    return refreshBacktestTask(trackedTaskId.value)
  }

  async function submit(payload: BacktestRunPayload): Promise<SubmitBacktestResult> {
    if (busy.value) return { accepted: false, error: '已有回测任务正在运行。' }
    actionPending.value = true
    try {
      const response = await startBacktestRun(payload)
      const initial = response.data?.progress
      if (response.ok || (response.status === 409 && initial)) {
        if (!initial?.task_id) return { accepted: false, error: '服务未返回可跟踪的任务标识。' }
        trackedTaskId.value = initial.task_id
        storeTrackedStrategyRunId(initial.task_id)
        trackBacktest(initial)
        if (response.ok) setMessage('已提交 ' + payload.names.length + ' 个策略。')
        await syncStatus()
        return { accepted: true }
      }
      return {
        accepted: false,
        error: response.data?.error || '回测启动失败，请稍后重试。',
      }
    } catch (reason) {
      return {
        accepted: false,
        error: reason instanceof Error ? reason.message : '回测启动失败，请稍后重试。',
      }
    } finally {
      actionPending.value = false
    }
  }

  return {
    actionPending,
    progress,
    message,
    messageTitle,
    busy,
    percent,
    statusText,
    statusTitle,
    submit,
    syncStatus,
  }
}
