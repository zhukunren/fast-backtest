<script setup lang="ts">
import { ArrowUpRight, Play, Search, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchBacktestStatus, startBacktestRun } from '../../api/backtest'
import { fetchLibraryCatalog } from '../../api/library'
import type { BacktestProgress, BacktestRunResult, LibraryCatalogResponse, StrategyLibraryItem } from '../../types/library'
import CompareToolbar from './components/CompareToolbar.vue'
import StrategyCard from './components/StrategyCard.vue'

const DEFAULT_FAMILY_FILTER = 'all'
const DEFAULT_STATUS_FILTER = 'all'
const DEFAULT_SORT_MODE = 'return_desc'
const MAX_COMPARE_ITEMS = 4
const COMPARE_SELECTION_KEY = 'strategy-library:compare-selection'
const CATALOG_SCROLL_KEY = 'strategy-library:scroll-position'
const VALID_SORT_MODES = new Set([
  'return_desc',
  'drawdown_asc',
  'win_desc',
  'trades_desc',
  'updated_desc',
  'name',
])

const initialCatalogState = readCatalogState()
const loading = ref(true)
const actionPending = ref(false)
const error = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const searchQuery = ref(initialCatalogState.query)
const familyFilter = ref(initialCatalogState.family)
const statusFilter = ref(initialCatalogState.status)
const sortMode = ref(initialCatalogState.sort)
const selectedCompareNames = ref<string[]>(readCompareSelection())
const backtestProgress = ref<BacktestProgress>({ running: false })
const backtestMessage = ref('')
const backtestMessageTitle = ref('')
const runDialogOpen = ref(false)
const runTargets = ref<StrategyLibraryItem[]>([])
const runStartDate = ref('')
const runEndDate = ref('')
const runDialogError = ref('')
const runStartInput = ref<HTMLInputElement | null>(null)
const runDialogPanel = ref<HTMLElement | null>(null)

let backtestPollTimer: number | null = null
let backtestStatusRequestPending = false
let awaitingBacktestCompletion = false
let trackedBacktestTaskId = ''
let catalogRefreshedForBacktestTask = false
const handledBacktestResultKeys = new Set<string>()
let dialogReturnFocus: HTMLElement | null = null
let syncingCatalogStateFromHistory = false

const items = computed<StrategyLibraryItem[]>(() => catalog.value?.items ?? [])
const overview = computed(() => catalog.value?.overview)
const selectedCompareItems = computed<StrategyLibraryItem[]>(() => {
  const itemByName = new Map(items.value.map(item => [item.name, item]))
  return selectedCompareNames.value
    .map(name => itemByName.get(name))
    .filter((item): item is StrategyLibraryItem => Boolean(item))
})
const filteredItems = computed<StrategyLibraryItem[]>(() => {
  const query = searchQuery.value.trim().toLowerCase()
  const rows = items.value.filter((item) => {
    if (familyFilter.value !== 'all' && item.family !== familyFilter.value) return false
    if (statusFilter.value !== 'all' && item.status !== statusFilter.value) return false
    if (!query) return true
    return [item.name, item.title, item.summary, item.style_label, item.family_label, item.portfolio_label]
      .map(value => String(value || '').toLowerCase())
      .join(' ')
      .includes(query)
  })

  if (sortMode.value === 'return_desc') {
    return rows.slice().sort((left, right) => numberOr(right.cum_return, -Infinity) - numberOr(left.cum_return, -Infinity))
  }
  if (sortMode.value === 'drawdown_asc') {
    return rows.slice().sort((left, right) => Math.abs(numberOr(left.max_drawdown, Infinity)) - Math.abs(numberOr(right.max_drawdown, Infinity)))
  }
  if (sortMode.value === 'win_desc') {
    return rows.slice().sort((left, right) => numberOr(right.win_rate, -Infinity) - numberOr(left.win_rate, -Infinity))
  }
  if (sortMode.value === 'trades_desc') {
    return rows.slice().sort((left, right) => numberOr(right.trade_count, -Infinity) - numberOr(left.trade_count, -Infinity))
  }
  if (sortMode.value === 'updated_desc') {
    return rows.slice().sort((left, right) => String(right.timestamp || '').localeCompare(String(left.timestamp || '')))
  }
  return rows.slice().sort((left, right) => String(left.title || left.name).localeCompare(String(right.title || right.name), 'zh-CN'))
})

const countText = computed(() => {
  if (loading.value) return '正在同步策略目录'
  const total = items.value.length
  const visible = filteredItems.value.length
  return visible === total ? `${total} 个策略` : `显示 ${visible} / ${total} 个策略`
})
const hasActiveFilters = computed(() => Boolean(
  searchQuery.value.trim()
  || familyFilter.value !== 'all'
  || statusFilter.value !== 'all',
))
const latestUpdateText = computed(() => formatDate(overview.value?.latest_timestamp) || '暂无回测记录')
const completionRateText = computed(() => formatPercent(overview.value?.completion_rate, 0))
const positiveRateText = computed(() => {
  const total = Number(overview.value?.total || 0)
  const positive = Number(overview.value?.positive || 0)
  return total ? `${((positive / total) * 100).toFixed(0)}% 占比` : '暂无样本'
})
const backtestBusy = computed(() => backtestProgress.value.running || actionPending.value)
const backtestPercent = computed(() => {
  const total = Number(backtestProgress.value.total || 0)
  const completed = Number(backtestProgress.value.completed || 0)
  if (!total) return 0
  return Math.min(100, Math.max(0, (completed / total) * 100))
})
const backtestStatusText = computed(() => {
  if (!backtestProgress.value.running) return backtestMessage.value
  const total = Number(backtestProgress.value.total || 0)
  const completed = Number(backtestProgress.value.completed || 0)
  const current = String(backtestProgress.value.current || '').trim()
  const elapsed = Number(backtestProgress.value.elapsed_sec || 0)
  const parts = [`${completed}/${total}`]
  if (current) {
    const currentItem = items.value.find(item => item.name === current)
    parts.push(currentItem?.title || current)
  }
  if (elapsed > 0) parts.push(`${elapsed.toFixed(0)} 秒`)
  return parts.join(' · ')
})
const backtestStatusTitle = computed(() => (
  backtestProgress.value.running
    ? backtestStatusText.value
    : backtestMessageTitle.value || backtestStatusText.value
))
const compareStatusText = computed(() => {
  const count = selectedCompareItems.value.length
  return count < 2
    ? `已选 ${count} / ${MAX_COMPARE_ITEMS} · 至少选择 2 个`
    : `已选 ${count} / ${MAX_COMPARE_ITEMS} · 可以开始对比`
})
const compareBacktestStatusText = computed(() => {
  if (actionPending.value) return '正在提交回测'
  if (backtestProgress.value.running) return backtestStatusText.value || '回测运行中'
  return '回测空闲'
})
const canOpenCompare = computed(() => selectedCompareItems.value.length >= 2)
const canRunSelected = computed(() => selectedCompareItems.value.length > 0 && !backtestBusy.value)
const canRunAll = computed(() => !loading.value && items.value.length > 0 && !backtestBusy.value)
const runDialogTitle = computed(() => {
  if (runTargets.value.length === 1) return '回测策略'
  if (runTargets.value.length === items.value.length) return `回测全部 ${runTargets.value.length} 个策略`
  return `回测已选 ${runTargets.value.length} 个策略`
})
const runDialogTargetText = computed(() => {
  if (runTargets.value.length !== 1) return `本次任务包含 ${runTargets.value.length} 个策略。`
  const item = runTargets.value[0]
  return item?.title || item?.name || ''
})

function readCatalogState(): { query: string; family: string; status: string; sort: string } {
  const params = new URLSearchParams(window.location.search)
  const requestedSort = params.get('sort') || DEFAULT_SORT_MODE
  return {
    query: params.get('q') || '',
    family: params.get('family') || DEFAULT_FAMILY_FILTER,
    status: params.get('status') || DEFAULT_STATUS_FILTER,
    sort: VALID_SORT_MODES.has(requestedSort) ? requestedSort : DEFAULT_SORT_MODE,
  }
}

function readCompareSelection(): string[] {
  try {
    const stored = JSON.parse(window.sessionStorage.getItem(COMPARE_SELECTION_KEY) || '[]')
    if (!Array.isArray(stored)) return []
    return stored
      .map(value => String(value || '').trim())
      .filter((value, index, values) => value && values.indexOf(value) === index)
      .slice(0, MAX_COMPARE_ITEMS)
  } catch {
    return []
  }
}

function persistCompareSelection() {
  try {
    window.sessionStorage.setItem(COMPARE_SELECTION_KEY, JSON.stringify(selectedCompareNames.value))
  } catch {
    // Session storage may be unavailable in restricted browser contexts.
  }
}

function currentCatalogPath(): string {
  if (window.location.pathname !== '/') return '/'
  return `${window.location.pathname}${window.location.search}`
}

function buildDetailHref(name: string): string {
  const params = new URLSearchParams({ returnTo: currentCatalogPath() })
  return `/strategy/${encodeURIComponent(name)}?${params.toString()}`
}

function syncCatalogUrlState() {
  if (syncingCatalogStateFromHistory || window.location.pathname !== '/') return
  const url = new URL(window.location.href)
  setOptionalUrlParam(url.searchParams, 'q', searchQuery.value.trim(), '')
  setOptionalUrlParam(url.searchParams, 'family', familyFilter.value, DEFAULT_FAMILY_FILTER)
  setOptionalUrlParam(url.searchParams, 'status', statusFilter.value, DEFAULT_STATUS_FILTER)
  setOptionalUrlParam(url.searchParams, 'sort', sortMode.value, DEFAULT_SORT_MODE)
  const nextPath = `${url.pathname}${url.search}${url.hash}`
  const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`
  if (nextPath !== currentPath) window.history.replaceState(window.history.state, '', nextPath)
}

function setOptionalUrlParam(params: URLSearchParams, key: string, value: string, defaultValue: string) {
  if (!value || value === defaultValue) params.delete(key)
  else params.set(key, value)
}

function applyCatalogStateFromHistory() {
  if (window.location.pathname !== '/') return
  const state = readCatalogState()
  syncingCatalogStateFromHistory = true
  searchQuery.value = state.query
  familyFilter.value = state.family
  statusFilter.value = state.status
  sortMode.value = state.sort
  void nextTick(() => {
    syncingCatalogStateFromHistory = false
  })
}

function normalizeLoadedFilters() {
  const familyValues = new Set((catalog.value?.filters.families ?? []).map(option => option.value))
  const statusValues = new Set((catalog.value?.filters.statuses ?? []).map(option => option.value))
  if (!familyValues.has(familyFilter.value)) familyFilter.value = DEFAULT_FAMILY_FILTER
  if (!statusValues.has(statusFilter.value)) statusFilter.value = DEFAULT_STATUS_FILTER
}

function pruneCompareSelection() {
  const knownNames = new Set(items.value.map(item => item.name))
  selectedCompareNames.value = selectedCompareNames.value.filter(name => knownNames.has(name))
}

function toggleCompare(name: string) {
  const selectedIndex = selectedCompareNames.value.indexOf(name)
  if (selectedIndex >= 0) {
    selectedCompareNames.value = selectedCompareNames.value.filter(selectedName => selectedName !== name)
    return
  }
  if (selectedCompareNames.value.length >= MAX_COMPARE_ITEMS || !items.value.some(item => item.name === name)) return
  selectedCompareNames.value = [...selectedCompareNames.value, name]
}

function removeCompareItem(name: string) {
  selectedCompareNames.value = selectedCompareNames.value.filter(selectedName => selectedName !== name)
}

function clearCompareSelection() {
  selectedCompareNames.value = []
}

function recordCatalogScroll() {
  if (window.location.pathname !== '/') return
  try {
    window.sessionStorage.setItem(CATALOG_SCROLL_KEY, JSON.stringify({
      path: currentCatalogPath(),
      scrollY: window.scrollY,
      timestamp: Date.now(),
    }))
  } catch {
    // Navigation should continue even when session storage is unavailable.
  }
}

async function restoreCatalogScroll() {
  try {
    const stored = JSON.parse(window.sessionStorage.getItem(CATALOG_SCROLL_KEY) || 'null') as {
      path?: unknown
      scrollY?: unknown
      timestamp?: unknown
    } | null
    if (!stored) return
    const timestamp = Number(stored.timestamp)
    const scrollY = Number(stored.scrollY)
    const isFresh = Number.isFinite(timestamp) && Date.now() - timestamp < 2 * 60 * 60 * 1000
    if (stored.path !== currentCatalogPath() || !Number.isFinite(scrollY) || scrollY < 0 || !isFresh) {
      window.sessionStorage.removeItem(CATALOG_SCROLL_KEY)
      return
    }
    await nextTick()
    await new Promise<void>(resolve => {
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => resolve()))
    })
    window.scrollTo({ top: scrollY, behavior: 'auto' })
    window.sessionStorage.removeItem(CATALOG_SCROLL_KEY)
  } catch {
    // Invalid or unavailable session state is safe to ignore.
  }
}

function openComparePage() {
  if (!canOpenCompare.value) return
  recordCatalogScroll()
  const params = new URLSearchParams({
    names: selectedCompareNames.value.join(','),
    returnTo: currentCatalogPath(),
  })
  window.history.pushState(window.history.state, '', `/compare?${params.toString()}`)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function numberOr(value: number | null | undefined, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function formatPercent(value?: number | null, digits = 2, showSign = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  const sign = showSign && value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(digits)}%`
}

function formatDate(value?: string | null): string {
  const text = String(value || '').trim()
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return text ? text.replace('T', ' ').slice(0, 10) : ''
}

function normalizeDateInput(value: string | null | undefined): string {
  const text = String(value || '').trim()
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return /^\d{4}-\d{2}-\d{2}$/.test(text) ? text : ''
}

function compactDate(value: string): string {
  return normalizeDateInput(value).replaceAll('-', '')
}

function normalizeMessage(value: unknown): string {
  return String(value || '').replace(/\s+/g, ' ').trim()
}

function truncateMessage(value: string, maxLength: number): string {
  if (value.length <= maxLength) return value
  return `${value.slice(0, Math.max(1, maxLength - 1)).trimEnd()}…`
}

function setBacktestMessage(message: string, title = message) {
  backtestMessage.value = message
  backtestMessageTitle.value = title
}

function completedBacktestMessage(progress: BacktestProgress): { text: string; title: string } {
  if (progress.cancelled) {
    const completed = Number(progress.completed || 0)
    const total = Number(progress.total || 0)
    const message = total > 0
      ? `回测已取消，已完成 ${completed}/${total} 个策略。`
      : '回测已取消。'
    return { text: message, title: message }
  }

  const failedResults = (progress.results ?? []).filter((result) => {
    const status = String(result.status || '').trim().toLowerCase()
    return status.includes('failed') || status === 'error' || Boolean(normalizeMessage(result.error))
  })
  if (!failedResults.length) {
    const message = '回测完成，结果已更新。'
    return { text: message, title: message }
  }

  const firstFailure = failedResults.find(result => normalizeMessage(result.error)) || failedResults[0]
  const resultName = normalizeMessage(firstFailure?.name || firstFailure?.module)
  const catalogItem = items.value.find(item => item.name === resultName)
  const itemTitle = normalizeMessage(catalogItem?.title)
  const strategyLabel = itemTitle && resultName && itemTitle !== resultName
    ? `${itemTitle}（${resultName}）`
    : itemTitle || resultName || '未知策略'
  const reason = normalizeMessage(firstFailure?.error) || '未返回错误详情'
  const prefix = `回测完成，${failedResults.length} 个策略失败：`
  const fullMessage = `${prefix}${strategyLabel}：${reason}`
  const visibleMessage = `${prefix}${truncateMessage(strategyLabel, 36)}：${truncateMessage(reason, 88)}`
  return { text: visibleMessage, title: fullMessage }
}

function backtestResultKey(result: BacktestRunResult, index: number): string {
  return [
    index,
    String(result.name || result.module || '').trim(),
    String(result.status || '').trim().toLowerCase(),
    String(result.duration_sec ?? ''),
    String(result.error || '').trim(),
  ].join('|')
}

function beginBacktestResultTracking(progress?: BacktestProgress | null) {
  trackedBacktestTaskId = String(progress?.task_id || '').trim()
  catalogRefreshedForBacktestTask = false
  handledBacktestResultKeys.clear()
}

function collectNewBacktestResults(progress: BacktestProgress): BacktestRunResult[] {
  const taskId = String(progress.task_id || '').trim()
  if (taskId && trackedBacktestTaskId && taskId !== trackedBacktestTaskId) {
    trackedBacktestTaskId = taskId
    catalogRefreshedForBacktestTask = false
    handledBacktestResultKeys.clear()
  } else if (taskId && !trackedBacktestTaskId) {
    trackedBacktestTaskId = taskId
  }

  const results = Array.isArray(progress.results) ? progress.results : []
  const fresh: BacktestRunResult[] = []
  results.forEach((result, index) => {
    const key = backtestResultKey(result, index)
    if (handledBacktestResultKeys.has(key)) return
    handledBacktestResultKeys.add(key)
    fresh.push(result)
  })
  return fresh
}

function resetFilters() {
  searchQuery.value = ''
  familyFilter.value = DEFAULT_FAMILY_FILTER
  statusFilter.value = DEFAULT_STATUS_FILTER
}

async function loadCatalog(): Promise<boolean> {
  loading.value = true
  error.value = ''
  try {
    catalog.value = await fetchLibraryCatalog()
    normalizeLoadedFilters()
    pruneCompareSelection()
    return true
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : String(reason)
    return false
  } finally {
    loading.value = false
  }
}

function openBacktestDialog(target?: StrategyLibraryItem | StrategyLibraryItem[]) {
  if (backtestBusy.value) return
  const targets = Array.isArray(target) ? target.slice() : target ? [target] : items.value.slice()
  if (!targets.length) return
  runTargets.value = targets
  const item = targets.length === 1 ? targets[0] : undefined
  const useActualWindow = item?.cache_date_source === 'override'
  runStartDate.value = item
    ? normalizeDateInput(useActualWindow ? item.cache_actual_start_time : item.start_time)
    : ''
  runEndDate.value = item
    ? normalizeDateInput(useActualWindow ? item.cache_actual_end_time : item.end_time)
    : ''
  dialogReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  runDialogError.value = ''
  runDialogOpen.value = true
}

function closeBacktestDialog() {
  if (actionPending.value) return
  runDialogOpen.value = false
  runDialogError.value = ''
}

function handleDialogKeydown(event: KeyboardEvent) {
  if (!runDialogOpen.value) return
  if (event.key === 'Escape') {
    closeBacktestDialog()
    return
  }
  if (event.key !== 'Tab' || !runDialogPanel.value) return
  const focusable = Array.from(runDialogPanel.value.querySelectorAll<HTMLElement>(
    'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
  )).filter(element => !element.hasAttribute('hidden'))
  if (!focusable.length) return
  const first = focusable[0]
  const last = focusable.at(-1)
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last?.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

async function submitBacktest() {
  if (backtestBusy.value || !runTargets.value.length) return
  const start = compactDate(runStartDate.value)
  const end = compactDate(runEndDate.value)
  if (start && end && start > end) {
    runDialogError.value = '起始日期不能晚于截止日期。'
    return
  }

  for (const item of runTargets.value) {
    const effectiveStart = start || compactDate(normalizeDateInput(item.start_time))
    const effectiveEnd = end || compactDate(normalizeDateInput(item.end_time))
    if (effectiveStart && effectiveEnd && effectiveStart > effectiveEnd) {
      runDialogError.value = `${item.title || item.name} 的回测区间无效。`
      return
    }
  }

  const names = runTargets.value.map(item => item.name)
  const dateOverrides: Record<string, { start_time?: string; end_time?: string }> = {}
  if (start || end) {
    for (const name of names) {
      dateOverrides[name] = {}
      if (start) dateOverrides[name].start_time = start
      if (end) dateOverrides[name].end_time = end
    }
  }

  actionPending.value = true
  runDialogError.value = ''
  try {
    const response = await startBacktestRun({
      names,
      ...(Object.keys(dateOverrides).length ? { date_overrides: dateOverrides } : {}),
    })
    if (response.ok) {
      awaitingBacktestCompletion = true
      backtestProgress.value = response.data?.progress || {
        running: true,
        total: names.length,
        completed: 0,
      }
      beginBacktestResultTracking(backtestProgress.value)
      setBacktestMessage(`已提交 ${names.length} 个策略。`)
      runDialogOpen.value = false
      ensureBacktestPolling()
      await syncBacktestStatus()
      return
    }
    if (response.status === 409 && response.data?.progress) {
      awaitingBacktestCompletion = true
      backtestProgress.value = response.data.progress
      beginBacktestResultTracking(backtestProgress.value)
      runDialogOpen.value = false
      ensureBacktestPolling()
      return
    }
    runDialogError.value = response.data?.error || '回测启动失败，请稍后重试。'
  } catch (reason) {
    runDialogError.value = reason instanceof Error ? reason.message : '回测启动失败，请稍后重试。'
  } finally {
    actionPending.value = false
  }
}

async function syncBacktestStatus() {
  if (backtestStatusRequestPending) return
  backtestStatusRequestPending = true
  const wasRunning = backtestProgress.value.running
  try {
    const progress = await fetchBacktestStatus()
    const shouldTrackResults = Boolean(progress.running || wasRunning || awaitingBacktestCompletion)
    const freshResults = shouldTrackResults ? collectNewBacktestResults(progress) : []
    backtestProgress.value = progress
    if (backtestProgress.value.running) {
      awaitingBacktestCompletion = true
      ensureBacktestPolling()
      if (freshResults.length) {
        catalogRefreshedForBacktestTask = (await loadCatalog()) || catalogRefreshedForBacktestTask
      }
      return
    }
    if (wasRunning || awaitingBacktestCompletion) {
      awaitingBacktestCompletion = false
      stopBacktestPolling()
      const completionMessage = completedBacktestMessage(backtestProgress.value)
      setBacktestMessage(completionMessage.text, completionMessage.title)
      if (freshResults.length || !catalogRefreshedForBacktestTask) {
        catalogRefreshedForBacktestTask = (await loadCatalog()) || catalogRefreshedForBacktestTask
      }
    }
  } catch {
    if (wasRunning) setBacktestMessage('回测状态同步失败，正在重试。')
  } finally {
    backtestStatusRequestPending = false
  }
}

function ensureBacktestPolling() {
  if (backtestPollTimer != null) return
  backtestPollTimer = window.setInterval(() => {
    void syncBacktestStatus()
  }, 2000)
}

function stopBacktestPolling() {
  if (backtestPollTimer == null) return
  window.clearInterval(backtestPollTimer)
  backtestPollTimer = null
}

watch([searchQuery, familyFilter, statusFilter, sortMode], () => syncCatalogUrlState())
watch(selectedCompareNames, () => persistCompareSelection(), { deep: true })

watch(runDialogOpen, async (open) => {
  document.body.style.overflow = open ? 'hidden' : ''
  if (open) {
    await nextTick()
    runStartInput.value?.focus()
  } else if (dialogReturnFocus?.isConnected) {
    await nextTick()
    dialogReturnFocus.focus()
    dialogReturnFocus = null
  }
})

onMounted(async () => {
  window.addEventListener('keydown', handleDialogKeydown)
  window.addEventListener('popstate', applyCatalogStateFromHistory)
  await Promise.all([loadCatalog(), syncBacktestStatus()])
  await restoreCatalogScroll()
})

onBeforeUnmount(() => {
  stopBacktestPolling()
  document.body.style.overflow = ''
  window.removeEventListener('keydown', handleDialogKeydown)
  window.removeEventListener('popstate', applyCatalogStateFromHistory)
})
</script>

<template>
  <section class="strategy-index" :class="{ 'has-compare-selection': selectedCompareItems.length > 0 }">
    <header class="strategy-hero">
      <div>
        <p class="strategy-kicker">策略研究 / A股</p>
        <h1>策略库</h1>
        <p class="strategy-hero-meta">{{ countText }} · 最近回测 {{ latestUpdateText }}</p>
      </div>
      <button
        class="catalog-run-all"
        type="button"
        :disabled="loading || !items.length || backtestBusy"
        @click="openBacktestDialog()"
      >
        <Play :size="15" fill="currentColor" aria-hidden="true" />
        {{ backtestBusy ? '回测运行中' : '回测全部' }}
      </button>
    </header>

    <section class="strategy-overview" aria-label="策略库概览">
      <div class="overview-metric">
        <span>策略总数</span>
        <strong>{{ overview?.total ?? '-' }}</strong>
        <small>{{ overview?.waiting ?? 0 }} 个待回测</small>
      </div>
      <div class="overview-metric">
        <span>已有结果</span>
        <strong>{{ overview?.completed ?? overview?.cached ?? '-' }}</strong>
        <small>{{ completionRateText }} 覆盖</small>
      </div>
      <div class="overview-metric">
        <span>正收益</span>
        <strong class="metric-positive">{{ overview?.positive ?? '-' }}</strong>
        <small>{{ positiveRateText }}</small>
      </div>
      <div class="overview-metric">
        <span>平均累计收益</span>
        <strong :class="numberOr(overview?.avg_return, 0) >= 0 ? 'metric-positive' : 'metric-negative'">
          {{ formatPercent(overview?.avg_return, 2, true) }}
        </strong>
        <small>策略简单平均</small>
      </div>
      <div class="overview-leader">
        <span>领先策略</span>
        <a v-if="overview?.best?.name" :href="buildDetailHref(overview.best.name)" @click="recordCatalogScroll">
          <strong>{{ overview.best.title || overview.best.name }}</strong>
          <small :class="numberOr(overview.best.cum_return, 0) >= 0 ? 'metric-positive' : 'metric-negative'">
            {{ formatPercent(overview.best.cum_return, 2, true) }}
            <ArrowUpRight :size="14" aria-hidden="true" />
          </small>
        </a>
        <strong v-else>-</strong>
      </div>
    </section>

    <section v-if="backtestProgress.running || backtestMessage" class="catalog-run-status" aria-live="polite">
      <div class="catalog-run-status-copy">
        <span class="run-status-indicator" :class="{ 'is-running': backtestProgress.running }" aria-hidden="true"></span>
        <strong>{{ backtestProgress.running ? '正在回测' : '回测状态' }}</strong>
        <span :title="backtestStatusTitle || undefined">{{ backtestStatusText }}</span>
      </div>
      <div
        v-if="backtestProgress.running"
        class="catalog-run-progress"
        role="progressbar"
        aria-label="回测进度"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="Math.round(backtestPercent)"
      >
        <span :style="{ width: `${backtestPercent}%` }"></span>
      </div>
    </section>

    <section class="catalog-toolbar" aria-label="筛选与排序">
      <div class="catalog-filter-grid">
        <label class="strategy-search">
          <span>搜索</span>
          <div class="search-control">
            <Search :size="15" aria-hidden="true" />
            <input v-model="searchQuery" type="search" placeholder="名称、代码或策略风格" />
          </div>
        </label>
        <label>
          <span>来源</span>
          <select v-model="familyFilter">
            <option v-for="option in catalog?.filters.families ?? []" :key="option.value" :value="option.value">
              {{ option.label }}{{ typeof option.count === 'number' ? ` (${option.count})` : '' }}
            </option>
          </select>
        </label>
        <label>
          <span>状态</span>
          <select v-model="statusFilter">
            <option v-for="option in catalog?.filters.statuses ?? []" :key="option.value" :value="option.value">
              {{ option.label }}{{ typeof option.count === 'number' ? ` (${option.count})` : '' }}
            </option>
          </select>
        </label>
        <label>
          <span>排序</span>
          <select v-model="sortMode">
            <option value="return_desc">累计收益从高到低</option>
            <option value="drawdown_asc">最大回撤从低到高</option>
            <option value="win_desc">胜率从高到低</option>
            <option value="trades_desc">交易数从高到低</option>
            <option value="updated_desc">最近回测优先</option>
            <option value="name">策略名称</option>
          </select>
        </label>
      </div>
      <div class="catalog-toolbar-meta">
        <span>{{ countText }}</span>
        <button v-if="hasActiveFilters" type="button" @click="resetFilters">清除筛选</button>
      </div>
    </section>

    <CompareToolbar
      v-if="selectedCompareItems.length"
      :items="selectedCompareItems"
      :status-text="compareStatusText"
      :backtest-status-text="compareBacktestStatusText"
      :can-open-compare="canOpenCompare"
      :can-run-selected="canRunSelected"
      :can-run-all="canRunAll"
      @remove="removeCompareItem"
      @clear="clearCompareSelection"
      @open-compare="openComparePage"
      @run-selected="openBacktestDialog(selectedCompareItems)"
      @run-all="openBacktestDialog()"
    />

    <div v-if="loading" class="strategy-table-shell strategy-skeleton" aria-label="正在加载策略">
      <div v-for="index in 6" :key="index" class="skeleton-row"><span></span><span></span><span></span></div>
    </div>
    <div v-else-if="error" class="catalog-state catalog-state-error" role="alert">
      <strong>策略目录加载失败</strong>
      <p>{{ error }}</p>
      <button type="button" @click="loadCatalog">重新加载</button>
    </div>
    <div v-else-if="!items.length" class="catalog-state">
      <strong>策略库为空</strong>
      <p>当前没有可展示的策略记录。</p>
    </div>
    <div v-else-if="!filteredItems.length" class="catalog-state">
      <strong>没有匹配的策略</strong>
      <p>当前筛选条件未返回结果。</p>
      <button type="button" @click="resetFilters">清除筛选</button>
    </div>
    <section v-else class="strategy-table-shell" role="table" aria-label="策略回测结果">
      <div class="strategy-table-head" role="row">
        <span role="columnheader">策略 / 核心逻辑</span>
        <span role="columnheader">净值走势</span>
        <span role="columnheader">累计收益</span>
        <span role="columnheader">最大回撤</span>
        <span role="columnheader">胜率</span>
        <span role="columnheader">交易数</span>
        <span role="columnheader">最近回测</span>
        <span role="columnheader" class="sr-only">操作</span>
      </div>
      <div class="strategy-table-body" role="rowgroup">
        <StrategyCard
          v-for="(item, index) in filteredItems"
          :key="item.name"
          :item="item"
          :display-rank="index + 1"
          :running="backtestProgress.running && backtestProgress.current === item.name"
          :run-disabled="backtestBusy"
          :selected-for-compare="selectedCompareNames.includes(item.name)"
          :compare-disabled="selectedCompareNames.length >= MAX_COMPARE_ITEMS"
          :detail-href="buildDetailHref(item.name)"
          @run="openBacktestDialog(item)"
          @toggle-compare="toggleCompare"
          @open-detail="recordCatalogScroll"
        />
      </div>
    </section>

    <Teleport to="body">
      <div v-if="runDialogOpen" class="backtest-dialog-backdrop" @mousedown.self="closeBacktestDialog">
        <section
          ref="runDialogPanel"
          class="backtest-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="backtest-dialog-title"
          :aria-describedby="runDialogError ? 'backtest-dialog-error' : 'backtest-dialog-description'"
        >
          <header class="backtest-dialog-head">
            <div>
              <p>回测区间</p>
              <h2 id="backtest-dialog-title">{{ runDialogTitle }}</h2>
              <span id="backtest-dialog-description">{{ runDialogTargetText }}</span>
            </div>
            <button type="button" title="关闭" aria-label="关闭回测窗口" :disabled="actionPending" @click="closeBacktestDialog">
              <X :size="18" aria-hidden="true" />
            </button>
          </header>

          <div class="backtest-dialog-fields">
            <label>
              <span>起始日期</span>
              <input ref="runStartInput" v-model="runStartDate" type="date" :disabled="actionPending" />
            </label>
            <label>
              <span>截止日期</span>
              <input v-model="runEndDate" type="date" :disabled="actionPending" />
            </label>
          </div>
          <p v-if="runDialogError" id="backtest-dialog-error" class="backtest-dialog-error" role="alert">{{ runDialogError }}</p>

          <footer class="backtest-dialog-actions">
            <button class="dialog-secondary" type="button" :disabled="actionPending" @click="closeBacktestDialog">取消</button>
            <button class="dialog-primary" type="button" :disabled="actionPending" @click="submitBacktest">
              <Play :size="14" fill="currentColor" aria-hidden="true" />
              {{ actionPending ? '提交中...' : '开始回测' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </section>
</template>
