<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchBacktestStatus, startBacktestRun } from '../../api/backtest'
import { fetchLibraryCatalog } from '../../api/library'
import type { BacktestProgress, LibraryCatalogResponse, StrategyLibraryItem } from '../../types/library'
import CompareToolbar from './components/CompareToolbar.vue'
import StrategyCard from './components/StrategyCard.vue'

const MAX_COMPARE_ITEMS = 4
const COMPARE_SELECTION_KEY = 'strategy-library:compare-selection'

const loading = ref(true)
const actionPending = ref(false)
const error = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const searchQuery = ref('')
const familyFilter = ref('all')
const statusFilter = ref('all')
const sortMode = ref('return_desc')
const selectedCompareNames = ref<string[]>(readCompareSelection())
const backtestProgress = ref<BacktestProgress>({ running: false })
const backtestMessage = ref('')
const runDialogOpen = ref(false)
const runTargets = ref<StrategyLibraryItem[]>([])
const runStartDate = ref('')
const runEndDate = ref('')
const runDialogError = ref('')
const runStartInput = ref<HTMLInputElement | null>(null)

let backtestPollTimer: number | null = null
let backtestStatusRequestPending = false
let awaitingBacktestCompletion = false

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
    // Selection persistence is optional in restricted browser contexts.
  }
}

function pruneCompareSelection() {
  const knownNames = new Set(items.value.map(item => item.name))
  selectedCompareNames.value = selectedCompareNames.value.filter(name => knownNames.has(name))
}

function toggleCompare(name: string) {
  if (selectedCompareNames.value.includes(name)) {
    selectedCompareNames.value = selectedCompareNames.value.filter(selected => selected !== name)
    return
  }
  if (selectedCompareNames.value.length >= MAX_COMPARE_ITEMS) return
  if (!items.value.some(item => item.name === name)) return
  selectedCompareNames.value = [...selectedCompareNames.value, name]
}

function removeCompareItem(name: string) {
  selectedCompareNames.value = selectedCompareNames.value.filter(selected => selected !== name)
}

function clearCompareSelection() {
  selectedCompareNames.value = []
}

function openComparePage() {
  if (!canOpenCompare.value) return
  const params = new URLSearchParams({ names: selectedCompareNames.value.join(',') })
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

function resetFilters() {
  searchQuery.value = ''
  familyFilter.value = 'all'
  statusFilter.value = 'all'
}

async function loadCatalog() {
  loading.value = true
  error.value = ''
  try {
    catalog.value = await fetchLibraryCatalog()
    pruneCompareSelection()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : String(reason)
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
  runDialogError.value = ''
  runDialogOpen.value = true
}

function closeBacktestDialog() {
  if (actionPending.value) return
  runDialogOpen.value = false
  runDialogError.value = ''
}

function handleDialogKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && runDialogOpen.value) closeBacktestDialog()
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
      backtestMessage.value = `已提交 ${names.length} 个策略。`
      runDialogOpen.value = false
      ensureBacktestPolling()
      await syncBacktestStatus()
      return
    }
    if (response.status === 409 && response.data?.progress) {
      awaitingBacktestCompletion = true
      backtestProgress.value = response.data.progress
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
    backtestProgress.value = await fetchBacktestStatus()
    if (backtestProgress.value.running) {
      awaitingBacktestCompletion = true
      ensureBacktestPolling()
      return
    }
    if (wasRunning || awaitingBacktestCompletion) {
      awaitingBacktestCompletion = false
      stopBacktestPolling()
      const failed = (backtestProgress.value.results ?? []).filter(result => String(result.status || '').includes('failed')).length
      backtestMessage.value = failed ? `回测完成，${failed} 个策略失败。` : '回测完成，结果已更新。'
      await loadCatalog()
    }
  } catch {
    if (wasRunning) backtestMessage.value = '回测状态同步失败，正在重试。'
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

watch(selectedCompareNames, persistCompareSelection, { deep: true })

watch(runDialogOpen, async (open) => {
  document.body.style.overflow = open ? 'hidden' : ''
  if (open) {
    await nextTick()
    runStartInput.value?.focus()
  }
})

onMounted(async () => {
  window.addEventListener('keydown', handleDialogKeydown)
  await Promise.all([loadCatalog(), syncBacktestStatus()])
})

onBeforeUnmount(() => {
  stopBacktestPolling()
  document.body.style.overflow = ''
  window.removeEventListener('keydown', handleDialogKeydown)
})
</script>

<template>
  <section class="strategy-index">
    <header class="strategy-hero">
      <div>
        <p class="strategy-kicker">STRATEGY RESEARCH / A-SHARE</p>
        <h1>策略库</h1>
        <p class="strategy-hero-meta">{{ countText }} · 最近回测 {{ latestUpdateText }}</p>
      </div>
      <button
        class="catalog-run-all"
        type="button"
        :disabled="loading || !items.length || backtestBusy"
        @click="openBacktestDialog()"
      >
        <span aria-hidden="true">&#9654;</span>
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
        <a v-if="overview?.best?.name" :href="`/strategy/${encodeURIComponent(overview.best.name)}`">
          <strong>{{ overview.best.title || overview.best.name }}</strong>
          <small :class="numberOr(overview.best.cum_return, 0) >= 0 ? 'metric-positive' : 'metric-negative'">
            {{ formatPercent(overview.best.cum_return, 2, true) }} <span aria-hidden="true">&#8594;</span>
          </small>
        </a>
        <strong v-else>-</strong>
      </div>
    </section>

    <section v-if="backtestProgress.running || backtestMessage" class="catalog-run-status" aria-live="polite">
      <div class="catalog-run-status-copy">
        <span class="run-status-indicator" :class="{ 'is-running': backtestProgress.running }" aria-hidden="true"></span>
        <strong>{{ backtestProgress.running ? '正在回测' : '回测状态' }}</strong>
        <span>{{ backtestStatusText }}</span>
      </div>
      <div v-if="backtestProgress.running" class="catalog-run-progress" aria-hidden="true">
        <span :style="{ width: `${backtestPercent}%` }"></span>
      </div>
    </section>

    <section class="catalog-toolbar" aria-label="筛选与排序">
      <div class="catalog-filter-grid">
        <label class="strategy-search">
          <span>搜索</span>
          <input v-model="searchQuery" type="search" placeholder="名称、代码或策略风格" />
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
          v-for="item in filteredItems"
          :key="item.name"
          :item="item"
          :running="backtestProgress.running && backtestProgress.current === item.name"
          :run-disabled="backtestBusy"
          :selected-for-compare="selectedCompareNames.includes(item.name)"
          :compare-disabled="selectedCompareNames.length >= MAX_COMPARE_ITEMS"
          @run="openBacktestDialog(item)"
          @toggle-compare="toggleCompare"
        />
      </div>
    </section>

    <Teleport to="body">
      <div v-if="runDialogOpen" class="backtest-dialog-backdrop" @mousedown.self="closeBacktestDialog">
        <section class="backtest-dialog" role="dialog" aria-modal="true" aria-labelledby="backtest-dialog-title">
          <header class="backtest-dialog-head">
            <div>
              <p>BACKTEST WINDOW</p>
              <h2 id="backtest-dialog-title">{{ runDialogTitle }}</h2>
              <span>{{ runDialogTargetText }}</span>
            </div>
            <button type="button" title="关闭" aria-label="关闭回测窗口" :disabled="actionPending" @click="closeBacktestDialog">&times;</button>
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
          <p v-if="runDialogError" class="backtest-dialog-error" role="alert">{{ runDialogError }}</p>

          <footer class="backtest-dialog-actions">
            <button class="dialog-secondary" type="button" :disabled="actionPending" @click="closeBacktestDialog">取消</button>
            <button class="dialog-primary" type="button" :disabled="actionPending" @click="submitBacktest">
              <span aria-hidden="true">&#9654;</span>
              {{ actionPending ? '提交中...' : '开始回测' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </section>
</template>
