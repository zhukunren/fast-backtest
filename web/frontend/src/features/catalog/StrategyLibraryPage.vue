<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { startBacktestRun, fetchBacktestStatus } from '../../api/backtest'
import { fetchLibraryCatalog, fetchLibraryHealth, libraryExportUrl } from '../../api/library'
import { fetchLogTail } from '../../api/logs'
import type {
  BacktestProgress,
  BacktestRunResult,
  BacktestWindow,
  LibraryCatalogResponse,
  LibraryHealthResponse,
  StrategyLibraryItem,
  WebLogEntry,
} from '../../types/library'
import CompareToolbar from './components/CompareToolbar.vue'
import StrategyCard from './components/StrategyCard.vue'

const COMPARE_STORAGE_KEY = 'web-frontend-compare-selection'
const WINDOW_STORAGE_KEY = 'web-frontend-backtest-window'

const loading = ref(true)
const actionPending = ref(false)
const error = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const health = ref<LibraryHealthResponse | null>(null)
const compareSelection = ref<string[]>(restoreCompareSelection())
const backtestWindows = ref<Record<string, BacktestWindow>>(restoreBacktestWindows())
const backtestProgress = ref<BacktestProgress>({
  running: false,
})
const logsVisible = ref(false)
const logsLoading = ref(false)
const logsError = ref('')
const logEntries = ref<WebLogEntry[]>([])
const activeLogFile = ref('')
const logFocusName = ref('')

let backtestPollTimer: number | null = null

interface LogViewRow {
  key: string
  timestamp: string
  level: string
  levelClass: string
  tag: string
  message: string
  detail: string
}

interface CatalogSummaryCard {
  label: string
  value: string
  note: string
  tone: 'primary' | 'positive' | 'risk' | 'neutral'
}

const items = computed<StrategyLibraryItem[]>(() => catalog.value?.items ?? [])
const libraryExportCsvUrl = libraryExportUrl('csv')
const libraryExportJsonUrl = libraryExportUrl('json')

const selectedItems = computed(() => {
  const byName = new Map(items.value.map(item => [item.name, item]))
  return compareSelection.value
    .map(name => byName.get(name))
    .filter((item): item is StrategyLibraryItem => Boolean(item))
})

const pageCountText = computed(() => {
  if (loading.value && !catalog.value) return '正在加载...'
  return `共 ${items.value.length} 个策略`
})

const statusText = computed(() => `已选 ${selectedItems.value.length} / 4`)

const backtestStatusText = computed(() => {
  if (!backtestProgress.value.running) return '回测空闲'
  const total = Number(backtestProgress.value.total || 0)
  const completed = Number(backtestProgress.value.completed || 0)
  const current = String(backtestProgress.value.current || '').trim()
  const elapsed = Number(backtestProgress.value.elapsed_sec || 0)
  const parts = [`回测中 ${completed}/${total}`]
  if (current) parts.push(`当前 ${current}`)
  if (elapsed > 0) parts.push(`${elapsed.toFixed(1)}s`)
  return parts.join(' · ')
})

const catalogSummaryCards = computed<CatalogSummaryCard[]>(() => {
  const overview = catalog.value?.overview
  if (!overview) return []

  const total = Number(overview.total || 0)
  const completed = Number(overview.completed || 0)
  const cached = Number(overview.cached || 0)
  const positive = Number(overview.positive || 0)
  const highRisk = Number(overview.high_risk || 0)
  const completionRate = typeof overview.completion_rate === 'number'
    ? overview.completion_rate
    : (total ? cached / total : 0)
  const best = overview.best
  const bestName = String(best?.title || best?.name || '').trim()
  const bestReturn = formatPercentValue(best?.cum_return)

  return [
    {
      label: '策略总数',
      value: String(total),
      note: `${completed} 个已回测`,
      tone: 'primary',
    },
    {
      label: '缓存覆盖',
      value: formatPercentValue(completionRate),
      note: `${cached} 个缓存记录`,
      tone: 'neutral',
    },
    {
      label: '正收益策略',
      value: String(positive),
      note: `平均收益 ${formatPercentValue(overview.avg_return)}`,
      tone: 'positive',
    },
    {
      label: '高回撤策略',
      value: String(highRisk),
      note: '最大回撤不低于 25%',
      tone: highRisk ? 'risk' : 'neutral',
    },
    {
      label: '最佳策略',
      value: bestName || '-',
      note: bestName ? `${bestReturn} · ${formatCatalogTimestamp(overview.latest_timestamp)}` : '暂无完成记录',
      tone: 'primary',
    },
  ]
})

const governanceCards = computed(() => {
  const overview = health.value?.overview
  if (!overview) return []
  return [
    { label: '策略目录', value: `${overview.total} 个`, valueClass: '' },
    { label: '健康', value: `${overview.ok} 个`, valueClass: 'metric-ok' },
    { label: '需关注', value: `${overview.warning} 个`, valueClass: overview.warning ? 'metric-risk' : '' },
    { label: '错误', value: `${overview.error} 个`, valueClass: overview.error ? 'metric-risk' : '' },
    { label: '有效缓存', value: `${overview.valid_cache} 个`, valueClass: '' },
    { label: '失效缓存', value: `${overview.invalid_cache + overview.failed_cache} 个`, valueClass: overview.invalid_cache + overview.failed_cache ? 'metric-risk' : '' },
  ]
})

const governanceNote = computed(() => {
  const overview = health.value?.overview
  if (!overview) return '正在读取 `/api/library/health`，用于跟踪配置、模块与缓存状态。'
  if (overview.error) return `发现 ${overview.error} 个工程配置错误，请优先修复模块路径或 config.ini。`
  if (overview.warning) return `发现 ${overview.warning} 个缓存治理提醒，可按需清理或重新回测。`
  return '策略库配置、模块路径与缓存状态均通过当前健康检查。'
})

const canOpenCompare = computed(() => selectedItems.value.length >= 2 && selectedItems.value.length <= 4)
const canRunSelected = computed(() => !backtestProgress.value.running && selectedItems.value.length > 0 && !actionPending.value)
const canRunAll = computed(() => !backtestProgress.value.running && items.value.length > 0 && !actionPending.value)
const latestBacktestResultMap = computed(() => {
  const resultMap = new Map<string, BacktestRunResult>()
  const results = Array.isArray(backtestProgress.value.results) ? backtestProgress.value.results : []
  for (const result of results) {
    const name = String(result?.name || '').trim()
    if (name) resultMap.set(name, result)
  }
  return resultMap
})

const logRows = computed<LogViewRow[]>(() => (
  logEntries.value
    .slice()
    .reverse()
    .map((entry, index) => ({
      key: `${String(entry.timestamp || '')}-${String(entry.tag || '')}-${index}`,
      timestamp: formatLogTimestamp(entry.timestamp),
      level: normalizeLogLevel(entry.level),
      levelClass: logLevelClass(entry.level),
      tag: String(entry.tag || 'web'),
      message: String(entry.message || '(empty)'),
      detail: logEntryDetail(entry),
    }))
))

function restoreCompareSelection(): string[] {
  try {
    const raw = sessionStorage.getItem(COMPARE_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? normalizeNameList(parsed) : []
  } catch {
    return []
  }
}

function saveCompareSelection() {
  sessionStorage.setItem(COMPARE_STORAGE_KEY, JSON.stringify(compareSelection.value))
}

function restoreBacktestWindows(): Record<string, BacktestWindow> {
  try {
    const raw = sessionStorage.getItem(WINDOW_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return {}
    const result: Record<string, BacktestWindow> = {}
    for (const [name, value] of Object.entries(parsed as Record<string, Partial<BacktestWindow>>)) {
      result[name] = {
        start_time: normalizeDateInputValue(value?.start_time || ''),
        end_time: normalizeDateInputValue(value?.end_time || ''),
      }
    }
    return result
  } catch {
    return {}
  }
}

function saveBacktestWindows() {
  sessionStorage.setItem(WINDOW_STORAGE_KEY, JSON.stringify(backtestWindows.value))
}

function normalizeNameList(names: unknown[], limit = Number.MAX_SAFE_INTEGER): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  for (const raw of names) {
    const name = String(raw || '').trim()
    if (!name || seen.has(name)) continue
    seen.add(name)
    out.push(name)
    if (out.length >= limit) break
  }
  return out
}

function normalizeDateInputValue(value: string): string {
  const text = String(value || '').trim()
  if (!text) return ''
  if (/^\d{8}$/.test(text)) {
    return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text
  return ''
}

function toCompactDate(value: string): string {
  return normalizeDateInputValue(value).replaceAll('-', '')
}

function syncBacktestWindowsWithCatalog() {
  const next: Record<string, BacktestWindow> = {}
  for (const item of items.value) {
    const existing = backtestWindows.value[item.name]
    next[item.name] = {
      start_time: normalizeDateInputValue(existing?.start_time || item.start_time || ''),
      end_time: normalizeDateInputValue(existing?.end_time || item.end_time || ''),
    }
  }
  backtestWindows.value = next
  saveBacktestWindows()
}

function windowForStrategy(name: string): BacktestWindow {
  return backtestWindows.value[name] || {
    start_time: '',
    end_time: '',
  }
}

async function loadCatalog() {
  loading.value = true
  error.value = ''
  try {
    catalog.value = await fetchLibraryCatalog()
    syncBacktestWindowsWithCatalog()
    compareSelection.value = normalizeNameList(
      compareSelection.value.filter(name => items.value.some(item => item.name === name)),
      4,
    )
    saveCompareSelection()
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'unknown_error'
  } finally {
    loading.value = false
  }
}

async function loadHealth() {
  try {
    health.value = await fetchLibraryHealth()
  } catch {
    health.value = null
  }
}

async function refreshCatalog() {
  await Promise.all([loadCatalog(), loadHealth()])
}

async function loadBacktestStatus() {
  try {
    backtestProgress.value = await fetchBacktestStatus()
  } catch {
    backtestProgress.value = { running: false }
  }
}

function formatLogTimestamp(value: unknown): string {
  const text = String(value || '').trim()
  return text ? text.replace('T', ' ').slice(0, 19) : '-'
}

function formatCatalogTimestamp(value: unknown): string {
  const text = String(value || '').trim()
  return text ? text.replace('T', ' ').slice(0, 16) : '-'
}

function formatPercentValue(value?: number | null): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `${(value * 100).toFixed(1)}%`
}

function normalizeLogLevel(value: unknown): string {
  const text = String(value || 'INFO').trim().toUpperCase()
  return ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'].includes(text) ? text : 'INFO'
}

function logLevelClass(value: unknown): string {
  return `log-level-${normalizeLogLevel(value).toLowerCase()}`
}

function logEntryDetail(entry: WebLogEntry): string {
  const hiddenKeys = new Set(['timestamp', 'level', 'tag', 'message', 'pid', 'logger'])
  const detail: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(entry)) {
    if (!hiddenKeys.has(key)) detail[key] = value
  }
  const text = JSON.stringify(detail)
  return text && text !== '{}' ? text : ''
}

async function loadLogTail(lines = 120) {
  logsLoading.value = true
  logsError.value = ''
  try {
    const payload = await fetchLogTail(lines)
    activeLogFile.value = payload.file || ''
    logEntries.value = Array.isArray(payload.entries) ? payload.entries : []
  } catch (err) {
    logsError.value = err instanceof Error ? err.message : 'unknown_error'
  } finally {
    logsLoading.value = false
  }
}

async function openLogsPanel(name = '') {
  logFocusName.value = String(name || '').trim()
  logsVisible.value = true
  await loadLogTail()
}

async function toggleLogsPanel() {
  if (logsVisible.value) {
    logsVisible.value = false
    logFocusName.value = ''
    return
  }
  await openLogsPanel()
}

function ensureBacktestPolling() {
  if (backtestPollTimer != null) return
  backtestPollTimer = window.setInterval(async () => {
    const wasRunning = backtestProgress.value.running
    await loadBacktestStatus()
    if (wasRunning && !backtestProgress.value.running) {
      await loadCatalog()
      await loadHealth()
      stopBacktestPolling()
    }
  }, 2000)
}

function stopBacktestPolling() {
  if (backtestPollTimer == null) return
  window.clearInterval(backtestPollTimer)
  backtestPollTimer = null
}

function toggleCompareSelection(name: string) {
  if (compareSelection.value.includes(name)) {
    compareSelection.value = compareSelection.value.filter(item => item !== name)
  } else {
    if (compareSelection.value.length >= 4) {
      window.alert('最多同时对比 4 个策略。')
      return
    }
    compareSelection.value = [...compareSelection.value, name]
  }
  saveCompareSelection()
}

function removeCompareSelection(name: string) {
  compareSelection.value = compareSelection.value.filter(item => item !== name)
  saveCompareSelection()
}

function clearCompareSelection() {
  compareSelection.value = []
  saveCompareSelection()
}

function updateBacktestWindow(payload: { name: string; field: 'start_time' | 'end_time'; value: string }) {
  backtestWindows.value = {
    ...backtestWindows.value,
    [payload.name]: {
      ...windowForStrategy(payload.name),
      [payload.field]: normalizeDateInputValue(payload.value),
    },
  }
  saveBacktestWindows()
}

function collectDateOverrides(names: string[]) {
  const overrides: Record<string, { start_time?: string; end_time?: string }> = {}
  for (const name of normalizeNameList(names)) {
    const windowValue = windowForStrategy(name)
    const start = toCompactDate(windowValue.start_time)
    const end = toCompactDate(windowValue.end_time)
    if (start && end && start > end) {
      throw new Error(`${name} 的起始时间不能晚于截止时间`)
    }
    if (!start && !end) continue
    overrides[name] = {}
    if (start) overrides[name].start_time = start
    if (end) overrides[name].end_time = end
  }
  return overrides
}

async function startBacktest(names: string[]) {
  const normalized = normalizeNameList(names)
  if (!normalized.length) {
    window.alert('没有可回测的策略。')
    return
  }
  if (backtestProgress.value.running || actionPending.value) {
    window.alert('已有回测任务在运行，请稍候。')
    return
  }

  let dateOverrides: Record<string, { start_time?: string; end_time?: string }> = {}
  try {
    dateOverrides = collectDateOverrides(normalized)
  } catch (err) {
    window.alert(err instanceof Error ? err.message : '回测区间无效。')
    return
  }

  actionPending.value = true
  try {
    const response = await startBacktestRun({
      names: normalized,
      date_overrides: dateOverrides,
    })
    if (response.ok) {
      backtestProgress.value = response.data?.progress || {
        running: true,
        total: normalized.length,
        completed: 0,
      }
      ensureBacktestPolling()
      await loadBacktestStatus()
      return
    }
    if (response.status === 409 && response.data?.progress) {
      backtestProgress.value = response.data.progress
      ensureBacktestPolling()
      window.alert('已有回测任务在运行，请稍候。')
      return
    }
    const errorMessage = response.data?.error ? `启动回测失败：${response.data.error}` : '启动回测失败，请稍后重试。'
    window.alert(errorMessage)
  } finally {
    actionPending.value = false
  }
}

function openComparePage() {
  if (!canOpenCompare.value) return
  const raw = selectedItems.value.map(item => item.name).join(',')
  window.location.assign(`/compare?names=${encodeURIComponent(raw)}`)
}

onMounted(async () => {
  await Promise.all([loadCatalog(), loadBacktestStatus(), loadHealth()])
  if (backtestProgress.value.running) {
    ensureBacktestPolling()
  }
})

onBeforeUnmount(() => {
  stopBacktestPolling()
})
</script>

<template>
  <section class="catalog-layout">
    <header class="page-head">
      <div class="page-head-main">
        <p class="eyebrow">Strategy Library</p>
        <h1>策略库</h1>
        <p class="intro">
          集中查看策略回测结果、设置单卡回测区间，并发起批量回测或多策略对比。
        </p>
      </div>
      <div class="page-side">
        <div class="page-count">{{ pageCountText }}</div>
        <div class="page-side-actions">
          <button class="secondary-btn" type="button" :disabled="loading || actionPending" @click="refreshCatalog">
            {{ loading ? '加载中...' : '刷新目录' }}
          </button>
        </div>
      </div>
    </header>

    <section v-if="catalogSummaryCards.length" class="catalog-summary-strip" aria-label="策略库概览">
      <article
        v-for="card in catalogSummaryCards"
        :key="card.label"
        class="catalog-summary-item"
        :class="`catalog-summary-${card.tone}`"
      >
        <span class="catalog-summary-label">{{ card.label }}</span>
        <strong class="catalog-summary-value">{{ card.value }}</strong>
        <span class="catalog-summary-note">{{ card.note }}</span>
      </article>
    </section>

    <CompareToolbar
      :items="selectedItems"
      :status-text="statusText"
      :backtest-status-text="backtestStatusText"
      :can-open-compare="canOpenCompare"
      :can-run-selected="canRunSelected"
      :can-run-all="canRunAll"
      @remove="removeCompareSelection"
      @clear="clearCompareSelection"
      @open-compare="openComparePage"
      @run-selected="startBacktest(compareSelection)"
      @run-all="startBacktest(items.map(item => item.name))"
    />

    <section class="log-service-card" :class="{ 'log-service-card-open': logsVisible }">
      <div class="log-service-head">
        <div>
          <p class="eyebrow">WEB Logs</p>
          <h2>日志服务</h2>
          <p class="log-service-note">
            记录回测启动、执行完成、失败原因与 API 错误{{ logFocusName ? `；当前关注 ${logFocusName}` : '' }}。
          </p>
        </div>
        <div class="log-service-actions">
          <span v-if="activeLogFile" class="log-file-pill">{{ activeLogFile }}</span>
          <button class="secondary-btn" type="button" :disabled="logsLoading" @click="toggleLogsPanel">
            {{ logsVisible ? '收起日志' : '查看日志' }}
          </button>
          <button v-if="logsVisible" class="secondary-btn" type="button" :disabled="logsLoading" @click="loadLogTail()">
            {{ logsLoading ? '读取中...' : '刷新日志' }}
          </button>
        </div>
      </div>
      <div v-if="logsVisible" class="log-service-body">
        <div v-if="logsLoading" class="log-empty">正在读取 `/api/logs/tail` ...</div>
        <div v-else-if="logsError" class="log-error">日志读取失败：{{ logsError }}</div>
        <div v-else-if="!logRows.length" class="log-empty">暂无 WEB 日志。</div>
        <div v-else class="log-list">
          <article v-for="row in logRows" :key="row.key" class="log-row">
            <div class="log-row-meta">
              <time>{{ row.timestamp }}</time>
              <span class="log-level" :class="row.levelClass">{{ row.level }}</span>
              <span class="log-tag">{{ row.tag }}</span>
            </div>
            <p class="log-message">{{ row.message }}</p>
            <pre v-if="row.detail" class="log-detail">{{ row.detail }}</pre>
          </article>
        </div>
      </div>
    </section>

    <section class="log-service-card governance-card">
      <div class="log-service-head">
        <div>
          <p class="eyebrow">Governance</p>
          <h2>策略库健康与导出</h2>
          <p class="log-service-note">{{ governanceNote }}</p>
        </div>
        <div class="log-service-actions">
          <a class="secondary-btn" :href="libraryExportCsvUrl" target="_blank" rel="noreferrer">导出目录 CSV</a>
          <a class="secondary-btn" :href="libraryExportJsonUrl" target="_blank" rel="noreferrer">导出 JSON</a>
        </div>
      </div>
      <div v-if="governanceCards.length" class="metric-list governance-metrics">
        <div v-for="card in governanceCards" :key="card.label" class="metric-tile">
          <span class="metric-tile-label">{{ card.label }}</span>
          <span class="metric-tile-value" :class="card.valueClass">{{ card.value }}</span>
        </div>
      </div>
      <div v-else class="log-empty">暂无健康检查结果。</div>
    </section>

    <div v-if="loading" class="empty-state">正在加载 `/api/library` ...</div>
    <div v-else-if="error" class="error-state">
      加载目录失败：{{ error }}。请确认 Flask 服务已启动且 `/api/library` 可访问。
    </div>
    <div v-else-if="!items.length" class="empty-state">当前策略库为空。</div>
    <div v-else class="strategy-grid">
      <StrategyCard
        v-for="item in items"
        :key="item.name"
        :item="item"
        :selected="compareSelection.includes(item.name)"
        :running="backtestProgress.running && backtestProgress.current === item.name"
        :run-disabled="backtestProgress.running || actionPending"
        :window-value="windowForStrategy(item.name)"
        :latest-run-result="latestBacktestResultMap.get(item.name) || null"
        @run="startBacktest([item.name])"
        @toggle-compare="toggleCompareSelection"
        @update-window="updateBacktestWindow"
        @open-logs="openLogsPanel"
      />
    </div>
  </section>
</template>
