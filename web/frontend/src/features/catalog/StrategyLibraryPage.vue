<script setup lang="ts">
import SavedResearchViews from '../../components/SavedResearchViews.vue'
import { useResearchPreferences } from '../../stores/researchPreferences'
import UserFacingMessage from '../../components/UserFacingMessage.vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  CheckCheck,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  List,
  Play,
  PanelRight,
  RefreshCw,
  Rows3,
  Search,
  SlidersHorizontal,
  Star,
  X,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchLibraryCatalog, libraryExportUrl } from '../../api/strategies'
import type { LibraryCatalogResponse, StrategyLibraryItem } from '../../types/library'
import {
  analyzeEvaluationComparability,
  catalogItemState,
  deriveCatalogStatusCounts,
  hasEvaluationMetadata,
  hasMeaningfulFilter,
  matchesCatalogStatus,
  sortCatalogItems,
  type CatalogSortMode,
} from './catalogModel'
import CompareToolbar from './components/CompareToolbar.vue'
import StrategyCard from './components/StrategyCard.vue'
import StrategyIndexEntry from './components/StrategyIndexEntry.vue'
import StrategyResearchAside from './components/StrategyResearchAside.vue'
import StrategyCatalogOverview from './components/StrategyCatalogOverview.vue'
import { useCatalogBacktestPolling } from './useCatalogBacktestPolling'
import { useCatalogQueryState } from './useCatalogQueryState'
import { useCompareSelection } from './useCompareSelection'
import { useCatalogPreviewLayout } from './useCatalogPreviewLayout'

const props = withDefaults(
  defineProps<{
    showCompare?: boolean
  }>(),
  {
    showCompare: false,
  },
)

const { favorites, feedback: preferenceFeedback } = useResearchPreferences()
const favoritesOnly = ref(new URLSearchParams(window.location.search).get('favorites') === '1')
const MAX_COMPARE_ITEMS = 4
const CATALOG_SCROLL_KEY = 'strategy-library:scroll-position'

const loading = ref(true)
const compactRows = ref(false)
const filtersExpanded = ref(false)
const sortableColumns: { label: string; mode: CatalogSortMode }[] = [
  { label: '累计收益', mode: 'return_desc' },
  { label: '年化收益', mode: 'ann_return_desc' },
  { label: '最大回撤', mode: 'drawdown_asc' },
  { label: 'Sharpe', mode: 'sharpe_desc' },
  { label: '胜率', mode: 'win_desc' },
  { label: '交易数', mode: 'trades_desc' },
  { label: '最近回测', mode: 'updated_desc' },
]
const error = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const {
  searchQuery,
  familyFilter,
  statusFilter,
  styleFilter,
  portfolioFilter,
  evaluationWindowFilter,
  sortMode,
  normalizeLoadedFilters,
  resetFilters,
} = useCatalogQueryState()
const splitView = ref(false)
const activePreviewName = ref('')
const inlinePreviewMedia = window.matchMedia('(max-width: 1000px)')
const inlinePreview = ref(inlinePreviewMedia.matches)
function updateInlinePreview(event: MediaQueryListEvent) {
  inlinePreview.value = event.matches
}
const initialQuery = new URLSearchParams(window.location.search)
const pageSize = ref([8, 16, 32].includes(Number(initialQuery.get('size'))) ? Number(initialQuery.get('size')) : 8)
const page = ref(Math.max(1, Math.floor(Number(initialQuery.get('page')) || 1)))
const indexView = ref(initialQuery.get('view') !== 'table')
const catalogLayout = ref<HTMLElement | null>(null)
const previewLayout = useCatalogPreviewLayout(catalogLayout, inlinePreview, indexView)
const exportMenu = ref<HTMLDetailsElement | null>(null)
const runMenu = ref<HTMLDetailsElement | null>(null)
const searchInput = ref<HTMLInputElement | null>(null)

const runDialogOpen = ref(false)
const runTargets = ref<StrategyLibraryItem[]>([])
const runStartDate = ref('')
const runEndDate = ref('')
const runDialogError = ref('')
const runStartInput = ref<HTMLInputElement | null>(null)
const runDialogPanel = ref<HTMLElement | null>(null)

let dialogReturnFocus: HTMLElement | null = null
let catalogRequestId = 0
let catalogController: AbortController | null = null

const items = computed<StrategyLibraryItem[]>(() => catalog.value?.items ?? [])
const overview = computed(() => catalog.value?.overview)
const {
  selectedNames: selectedCompareNames,
  selectedItems: selectedCompareItems,
  prune: pruneCompareSelection,
  toggle: toggleCompare,
  remove: removeCompareItem,
  clear: clearCompareSelection,
} = useCompareSelection(items, MAX_COMPARE_ITEMS)
const {
  actionPending,
  progress: backtestProgress,
  message: backtestMessage,
  busy: backtestBusy,
  percent: backtestPercent,
  statusText: backtestStatusText,
  submit: submitBacktestRun,
  syncStatus: syncBacktestStatus,
} = useCatalogBacktestPolling({
  refreshCatalog: loadCatalog,
  resolveStrategyTitle: (name) => items.value.find((item) => item.name === name)?.title || name,
})
const filteredItems = computed<StrategyLibraryItem[]>(() => {
  const query = searchQuery.value.trim().toLowerCase()
  const rows = items.value.filter((item) => {
    if (favoritesOnly.value && !favorites.value.includes(item.name)) return false
    if (familyFilter.value !== 'all' && item.family !== familyFilter.value) return false
    if (!matchesCatalogStatus(item, statusFilter.value)) return false
    if (styleFilter.value !== 'all' && item.style !== styleFilter.value && item.style_label !== styleFilter.value)
      return false
    if (
      portfolioFilter.value !== 'all' &&
      item.portfolio !== portfolioFilter.value &&
      item.portfolio_label !== portfolioFilter.value
    )
      return false
    if (evaluationWindowFilter.value !== 'all' && item.evaluation_window_label !== evaluationWindowFilter.value)
      return false
    if (!query) return true
    return [item.name, item.title, item.summary, item.style_label, item.family_label, item.portfolio_label]
      .map((value) => String(value || '').toLowerCase())
      .join(' ')
      .includes(query)
  })
  return sortCatalogItems(rows, sortMode.value)
})

const savedFilterValues = computed(() => ({
  q: searchQuery.value,
  family: familyFilter.value,
  status: statusFilter.value,
  style: styleFilter.value,
  portfolio: portfolioFilter.value,
  evaluation_window: evaluationWindowFilter.value,
  sort: sortMode.value,
  favorites: String(favoritesOnly.value),
  view: indexView.value ? 'index' : 'table',
}))
function clearAllCatalogFilters() {
  resetFilters()
  favoritesOnly.value = false
}
function restoreSavedFilters(values: Record<string, string>) {
  searchQuery.value = values.q || ''
  familyFilter.value = values.family || 'all'
  statusFilter.value = values.status || 'all'
  styleFilter.value = values.style || 'all'
  portfolioFilter.value = values.portfolio || 'all'
  evaluationWindowFilter.value = values.evaluation_window || 'all'
  if (
    [
      'risk_adjusted',
      'return_desc',
      'ann_return_desc',
      'drawdown_asc',
      'sharpe_desc',
      'calmar_desc',
      'win_desc',
      'trades_desc',
      'updated_desc',
      'name',
    ].includes(values.sort || '')
  )
    sortMode.value = values.sort as CatalogSortMode
  favoritesOnly.value = values.favorites === 'true'
  indexView.value = values.view !== 'table'
  if (catalog.value) normalizeLoadedFilters(catalog.value.filters)
  page.value = 1
}
function restoreFavoriteFilter() {
  favoritesOnly.value = new URLSearchParams(window.location.search).get('favorites') === '1'
}
watch(favoritesOnly, (value) => {
  page.value = 1
  const url = new URL(window.location.href)
  if (!['/', '/strategies'].includes(url.pathname)) return
  if (value) url.searchParams.set('favorites', '1')
  else url.searchParams.delete('favorites')
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`)
})
const pageCount = computed(() => Math.max(1, Math.ceil(filteredItems.value.length / pageSize.value)))
const pageItems = computed(() =>
  filteredItems.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value),
)
watch(pageCount, (value) => {
  page.value = Math.min(page.value, value)
})
watch([searchQuery, familyFilter, statusFilter, styleFilter, portfolioFilter, evaluationWindowFilter, sortMode], () => {
  page.value = 1
  splitView.value = false
  activePreviewName.value = ''
})
watch([page, pageSize, indexView], () => {
  const url = new URL(window.location.href)
  if (!['/', '/strategies'].includes(url.pathname)) return
  for (const [key, value, fallback] of [
    ['page', String(page.value), '1'],
    ['size', String(pageSize.value), '8'],
    ['view', indexView.value ? 'index' : 'table', 'index'],
  ]) {
    if (value === fallback) url.searchParams.delete(key)
    else url.searchParams.set(key, value)
  }
  window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash)
})
function clearPreview() {
  splitView.value = false
  activePreviewName.value = ''
}
async function togglePreviewSidebar() {
  previewLayout.toggle()
  await nextTick()
  document.querySelector<HTMLButtonElement>('.catalog-preview-toggle')?.focus()
}
function selectPreview(name: string) {
  const index = filteredItems.value.findIndex((item) => item.name === name)
  if (index < 0) return
  splitView.value = true
  activePreviewName.value = name
  page.value = Math.floor(index / pageSize.value) + 1
  indexView.value = true
  previewLayout.show()
}
function handleSelectPreview(name: string) {
  if (splitView.value && activePreviewName.value === name) clearPreview()
  else selectPreview(name)
}
watch(filteredItems, (rows) => {
  if (!rows.some((item) => item.name === activePreviewName.value)) clearPreview()
})
function closeExportMenu() {
  if (exportMenu.value) exportMenu.value.open = false
}

const familyOptions = computed(() => catalog.value?.filters.families ?? [])
const statusOptions = computed(() => catalog.value?.filters.statuses ?? [])
const styleOptions = computed(() => catalog.value?.filters.styles ?? [])
const portfolioOptions = computed(() => catalog.value?.filters.portfolios ?? [])
const evaluationWindowOptions = computed(() => catalog.value?.filters.evaluation_windows ?? [])
const showFamilyFilter = computed(() => hasMeaningfulFilter(familyOptions.value))
const showStatusFilter = computed(() => hasMeaningfulFilter(statusOptions.value))
const showStyleFilter = computed(() => hasMeaningfulFilter(styleOptions.value))
const showPortfolioFilter = computed(() => hasMeaningfulFilter(portfolioOptions.value))
const showEvaluationWindowFilter = computed(() => hasMeaningfulFilter(evaluationWindowOptions.value))
const activeFilters = computed(() =>
  [
    { key: 'search', label: '搜索', state: searchQuery, options: [], fallback: '' },
    { key: 'style', label: '风格', state: styleFilter, options: styleOptions.value, fallback: 'all' },
    { key: 'portfolio', label: '持仓', state: portfolioFilter, options: portfolioOptions.value, fallback: 'all' },
    { key: 'status', label: '状态', state: statusFilter, options: statusOptions.value, fallback: 'all' },
    { key: 'family', label: '来源', state: familyFilter, options: familyOptions.value, fallback: 'all' },
    {
      key: 'window',
      label: '区间',
      state: evaluationWindowFilter,
      options: evaluationWindowOptions.value,
      fallback: 'all',
    },
  ]
    .filter((filter) => filter.state.value.trim() !== filter.fallback)
    .map((filter) => ({
      key: filter.key,
      label: `${filter.label}：${filter.options.find((option) => option.value === filter.state.value)?.label || filter.state.value.trim()}`,
      clear: () => {
        filter.state.value = filter.fallback
      },
    })),
)

const countText = computed(() => {
  if (loading.value) return '正在同步策略目录'
  const total = items.value.length
  const visible = filteredItems.value.length
  return visible === total ? `${total} 个策略` : `显示 ${visible} / ${total} 个策略`
})
const latestUpdateText = computed(() => formatDate(overview.value?.latest_timestamp) || '暂无回测记录')
const statusCounts = computed(() => {
  const derived = deriveCatalogStatusCounts(items.value)
  return {
    valid: numberOr(overview.value?.valid, derived.valid),
    failed: numberOr(overview.value?.failed, derived.failed),
    stale: numberOr(overview.value?.stale, derived.stale),
    idle: numberOr(overview.value?.idle ?? overview.value?.waiting, derived.idle),
  }
})
const featuredStrategies = computed(() =>
  filteredItems.value.map((item) => ({ item, detailHref: buildDetailHref(item.name) })),
)
const focusFilterSummary = computed(() => activeFilters.value.map((filter) => filter.label))
const hasEvaluationSummary = computed(() =>
  Boolean(catalog.value?.evaluation || items.value.some(hasEvaluationMetadata)),
)
const catalogEvaluation = computed(() =>
  analyzeEvaluationComparability(
    items.value.filter((item) => catalogItemState(item) === 'ready'),
    catalog.value?.evaluation,
  ),
)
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

function currentCatalogPath(): string {
  if (!['/', '/strategies'].includes(window.location.pathname)) return '/strategies'
  return `${window.location.pathname}${window.location.search}`
}

function buildDetailHref(name: string): string {
  const params = new URLSearchParams({ returnTo: currentCatalogPath() })
  return `/strategies/${encodeURIComponent(name)}?${params.toString()}`
}

function recordCatalogScroll() {
  if (!['/', '/strategies'].includes(window.location.pathname)) return
  try {
    window.sessionStorage.setItem(
      CATALOG_SCROLL_KEY,
      JSON.stringify({
        path: currentCatalogPath(),
        scrollY: window.scrollY,
        timestamp: Date.now(),
      }),
    )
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
    await new Promise<void>((resolve) => {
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
  window.history.pushState(window.history.state, '', `/strategies/compare?${params.toString()}`)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function numberOr(value: number | null | undefined, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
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

async function loadCatalog(): Promise<boolean> {
  const requestId = ++catalogRequestId
  catalogController?.abort()
  const controller = new AbortController()
  catalogController = controller
  loading.value = true
  error.value = ''
  try {
    const nextCatalog = await fetchLibraryCatalog(controller.signal)
    if (requestId !== catalogRequestId) return false
    catalog.value = nextCatalog
    normalizeLoadedFilters(nextCatalog.filters)
    pruneCompareSelection()
    return true
  } catch (reason) {
    if (requestId !== catalogRequestId || controller.signal.aborted) return false
    error.value = reason instanceof Error ? reason.message : String(reason)
    return false
  } finally {
    if (requestId === catalogRequestId) {
      loading.value = false
      if (catalogController === controller) catalogController = null
    }
  }
}

function openBacktestDialog(target?: StrategyLibraryItem | StrategyLibraryItem[]) {
  if (backtestBusy.value) return
  if (runMenu.value) runMenu.value.open = false
  const targets = Array.isArray(target) ? target.slice() : target ? [target] : items.value.slice()
  if (!targets.length) return
  runTargets.value = targets
  const item = targets.length === 1 ? targets[0] : undefined
  runStartDate.value = item ? normalizeDateInput(item.start_time) : ''
  runEndDate.value = item ? normalizeDateInput(item.end_time) : ''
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
  const focusable = Array.from(
    runDialogPanel.value.querySelectorAll<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
    ),
  ).filter((element) => !element.hasAttribute('hidden'))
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

function isInputElement(element: EventTarget | null): boolean {
  if (!(element instanceof HTMLElement)) return false
  const tag = element.tagName.toLowerCase()
  return tag === 'input' || tag === 'textarea' || tag === 'select' || element.isContentEditable
}

function navigateStrategySelection(direction: 1 | -1) {
  const currentList = filteredItems.value
  if (!currentList.length) return
  const currentIndex = currentList.findIndex((item) => item.name === activePreviewName.value)
  let targetIndex = 0
  if (currentIndex === -1) {
    targetIndex = direction === 1 ? 0 : currentList.length - 1
  } else {
    targetIndex = currentIndex + direction
    if (targetIndex < 0) targetIndex = 0
    if (targetIndex >= currentList.length) targetIndex = currentList.length - 1
  }
  const targetItem = currentList[targetIndex]
  if (targetItem) {
    previewLayout.show()
    activePreviewName.value = targetItem.name
    splitView.value = true
    indexView.value = true
    page.value = Math.floor(targetIndex / pageSize.value) + 1
    nextTick(() => {
      const activeEl = document.querySelector('.repository-index-entry.is-expanded')
      if (activeEl instanceof HTMLElement && typeof activeEl.scrollIntoView === 'function') {
        activeEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
      }
    })
  }
}

function handleGlobalKeydown(event: KeyboardEvent) {
  if (runDialogOpen.value) {
    handleDialogKeydown(event)
    return
  }
  if (isInputElement(event.target)) return
  if (document.querySelector('[role="dialog"][aria-modal="true"]')) return
  if (event.target instanceof Element && event.target.closest('a, button') && ['Enter', ' '].includes(event.key)) return
  if (event.ctrlKey || event.metaKey || event.altKey) return

  const key = event.key.toLowerCase()

  if (key === 'j' || event.key === 'ArrowDown') {
    event.preventDefault()
    navigateStrategySelection(1)
  } else if (key === 'k' || event.key === 'ArrowUp') {
    event.preventDefault()
    navigateStrategySelection(-1)
  } else if (event.key === ' ' || key === 'space') {
    if (props.showCompare && activePreviewName.value) {
      event.preventDefault()
      toggleCompare(activePreviewName.value)
    }
  } else if (event.key === 'Enter') {
    if (activePreviewName.value) {
      event.preventDefault()
      recordCatalogScroll()
      const targetHref = buildDetailHref(activePreviewName.value)
      window.history.pushState(window.history.state, '', targetHref)
      window.dispatchEvent(new PopStateEvent('popstate'))
    }
  } else if (event.key === '/') {
    event.preventDefault()
    searchInput.value?.focus()
    searchInput.value?.select()
  } else if (event.key === 'Escape') {
    if (splitView.value) {
      event.preventDefault()
      clearPreview()
    }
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

  const names = runTargets.value.map((item) => item.name)
  const dateOverrides: Record<string, { start_time?: string; end_time?: string }> = {}
  if (start || end) {
    for (const name of names) {
      dateOverrides[name] = {}
      if (start) dateOverrides[name].start_time = start
      if (end) dateOverrides[name].end_time = end
    }
  }

  runDialogError.value = ''
  const result = await submitBacktestRun({
    names,
    ...(Object.keys(dateOverrides).length ? { date_overrides: dateOverrides } : {}),
  })
  if (result.accepted) {
    runDialogOpen.value = false
  } else {
    runDialogError.value = result.error || '回测启动失败，请稍后重试。'
  }
}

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
  window.addEventListener('keydown', handleGlobalKeydown)
  window.addEventListener('popstate', restoreFavoriteFilter)
  inlinePreviewMedia.addEventListener('change', updateInlinePreview)
  await Promise.all([loadCatalog(), syncBacktestStatus()])
  await restoreCatalogScroll()
})

onBeforeUnmount(() => {
  catalogRequestId += 1
  catalogController?.abort()
  catalogController = null
  document.body.style.overflow = ''
  window.removeEventListener('keydown', handleGlobalKeydown)
  window.removeEventListener('popstate', restoreFavoriteFilter)
  inlinePreviewMedia.removeEventListener('change', updateInlinePreview)
})
</script>

<template>
  <section
    class="strategy-index repository-index"
    :class="{
      'has-compare-selection': props.showCompare && selectedCompareItems.length > 0,
      'is-compact': compactRows,
      'is-table-view': !indexView,
    }"
  >
    <header class="strategy-hero">
      <div class="strategy-hero-main">
        <p class="strategy-kicker"><span></span>STRATEGY RESEARCH</p>
        <div class="strategy-hero-title-row">
          <h1>策略库<span class="strategy-title-mark">.</span></h1>
          <StrategyCatalogOverview
            :total="items.length"
            :valid="statusCounts.valid"
            :idle="statusCounts.idle"
            :attention="statusCounts.failed + statusCounts.stale"
            :latest-update="latestUpdateText"
            :loading="loading"
            :unavailable="Boolean(error)"
          />
        </div>
      </div>
      <div class="catalog-page-actions">
        <button
          class="catalog-icon-button"
          title="刷新策略目录"
          aria-label="刷新策略目录"
          :disabled="loading"
          @click="loadCatalog"
        >
          <RefreshCw :size="16" :class="{ 'is-spinning': loading }" />
        </button>
        <details ref="exportMenu" class="repository-menu">
          <summary><Download :size="14" />导出目录<ChevronDown :size="12" /></summary>
          <div>
            <a :href="libraryExportUrl('csv')" download @click="closeExportMenu">导出 CSV</a
            ><a :href="libraryExportUrl('json')" download @click="closeExportMenu">导出 JSON</a>
          </div>
        </details>
        <details v-if="props.showCompare" ref="runMenu" class="repository-menu repository-run-menu">
          <summary><Play :size="13" />回测<ChevronDown :size="12" /></summary>
          <div>
            <button :disabled="!canRunSelected" @click="openBacktestDialog(selectedCompareItems)">回测已选策略</button
            ><button class="catalog-run-all" :disabled="!canRunAll" @click="openBacktestDialog()">
              {{ backtestBusy ? '回测运行中' : '回测全部' }}
            </button>
          </div>
        </details>
        <button
          v-else
          type="button"
          class="catalog-run-all catalog-primary-run-btn"
          :disabled="!canRunAll"
          @click="openBacktestDialog()"
        >
          <Play :size="13" aria-hidden="true" />
          <span>{{ backtestBusy ? '回测运行中' : '回测全部' }}</span>
        </button>
      </div>
    </header>
    <section v-if="backtestProgress.running || backtestMessage" class="catalog-run-status" aria-live="polite">
      <div class="catalog-run-status-copy">
        <span class="run-status-indicator" :class="{ 'is-running': backtestProgress.running }"></span
        ><strong>{{ backtestProgress.running ? '正在回测' : '回测状态' }}</strong
        ><span
          ><UserFacingMessage :message="backtestStatusText" fallback="回测未能完成，请重试；若仍失败，请联系维护人员。"
        /></span>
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
        <span :style="{ width: backtestPercent + '%' }"></span>
      </div>
    </section>

    <section
      class="catalog-toolbar catalog-workspace-toolbar"
      :class="{ 'is-expanded': filtersExpanded }"
      aria-label="筛选与排序"
    >
      <div id="catalog-filter-grid" class="catalog-filter-grid">
        <label class="strategy-search"
          ><span class="sr-only">搜索策略</span>
          <div class="search-control">
            <Search :size="16" /><input
              ref="searchInput"
              v-model="searchQuery"
              type="search"
              placeholder="搜索策略名称、标识或摘要"
            /><kbd v-if="!searchQuery" class="ui-kbd search-shortcut" aria-hidden="true">/</kbd>
          </div></label
        >
        <button
          class="catalog-filter-toggle"
          :aria-expanded="filtersExpanded"
          aria-controls="repository-more-filters"
          @click="filtersExpanded = !filtersExpanded"
        >
          <SlidersHorizontal :size="15" />{{ filtersExpanded ? '收起筛选' : '筛选'
          }}<span v-if="activeFilters.length"> · {{ activeFilters.length }}</span>
        </button>
        <button
          type="button"
          class="catalog-favorites-toggle"
          :aria-pressed="favoritesOnly"
          @click="favoritesOnly = !favoritesOnly"
        >
          <Star :size="14" :fill="favoritesOnly ? 'currentColor' : 'none'" aria-hidden="true" />我的关注 ·
          {{ favorites.length }}
        </button>
        <SavedResearchViews compact kind="filters" :values="savedFilterValues" @select="restoreSavedFilters" />
      </div>
      <div v-if="showStyleFilter" class="catalog-style-pills" role="group" aria-label="按策略风格筛选">
        <button
          type="button"
          class="catalog-style-pill"
          :class="{ active: styleFilter === 'all' }"
          :aria-pressed="styleFilter === 'all'"
          @click="styleFilter = 'all'"
        >
          全部风格
        </button>
        <button
          v-for="option in styleOptions.filter((opt) => opt.value !== 'all')"
          :key="option.value"
          type="button"
          class="catalog-style-pill"
          :class="{ active: styleFilter === option.value }"
          :aria-pressed="styleFilter === option.value"
          @click="styleFilter = styleFilter === option.value ? 'all' : option.value"
        >
          <span>{{ option.label }}</span
          ><b v-if="option.count != null">{{ option.count }}</b>
        </button>
      </div>
      <div class="repository-index-tools">
        <span class="catalog-result-count"><span class="catalog-section-marker"></span>{{ countText }}</span>
        <div class="catalog-display-controls">
          <label class="repository-sort-filter"
            ><span class="sr-only">策略排序</span
            ><select v-model="sortMode" aria-label="策略排序">
              <option value="risk_adjusted">风险调整优先</option>
              <option value="return_desc">累计收益</option>
              <option value="ann_return_desc">年化收益</option>
              <option value="drawdown_asc">最大回撤</option>
              <option value="sharpe_desc">Sharpe</option>
              <option value="calmar_desc">Calmar</option>
              <option value="win_desc">胜率</option>
              <option value="trades_desc">交易数</option>
              <option value="updated_desc">最近回测</option>
              <option value="name">策略名称</option>
            </select></label
          >
          <div class="repository-view-control" role="group" aria-label="目录展示方式">
            <button :aria-pressed="indexView" @click="indexView = true">
              <List :size="14" aria-hidden="true" />策略索引</button
            ><button :aria-pressed="!indexView" @click="indexView = false">
              <Rows3 :size="14" aria-hidden="true" />指标表
            </button>
          </div>
          <button
            v-if="indexView && !inlinePreview"
            class="catalog-preview-toggle"
            type="button"
            :aria-expanded="previewLayout.visible.value"
            aria-controls="catalog-research-preview"
            @click="togglePreviewSidebar"
          >
            <PanelRight :size="15" />{{ previewLayout.visible.value ? '收起侧栏' : '展开侧栏' }}
          </button>
          <div class="catalog-density-control" role="group" aria-label="列表密度">
            <button title="舒适视图" aria-label="舒适视图" :aria-pressed="!compactRows" @click="compactRows = false">
              <Rows3 :size="15" /></button
            ><button title="紧凑视图" aria-label="紧凑视图" :aria-pressed="compactRows" @click="compactRows = true">
              <List :size="15" />
            </button>
          </div>
        </div>
      </div>
      <p v-if="preferenceFeedback" class="catalog-preference-feedback" role="status">{{ preferenceFeedback }}</p>
      <div v-show="filtersExpanded" id="repository-more-filters" class="repository-more-filters">
        <label v-if="showStyleFilter"
          >策略风格<select v-model="styleFilter" aria-label="策略风格">
            <option v-for="option in styleOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select></label
        >
        <label v-if="showPortfolioFilter"
          >持仓方式<select v-model="portfolioFilter" aria-label="持仓方式">
            <option v-for="option in portfolioOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select></label
        >
        <label v-if="showStatusFilter"
          >结果状态<select v-model="statusFilter" aria-label="结果状态">
            <option v-for="option in statusOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select></label
        >
        <label v-if="showFamilyFilter"
          >策略来源<select v-model="familyFilter" aria-label="策略来源">
            <option v-for="option in familyOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select></label
        >
        <label v-if="showEvaluationWindowFilter"
          >评估区间<select v-model="evaluationWindowFilter" aria-label="评估区间">
            <option v-for="option in evaluationWindowOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select></label
        >
        <span
          v-if="
            !showStyleFilter &&
            !showPortfolioFilter &&
            !showStatusFilter &&
            !showFamilyFilter &&
            !showEvaluationWindowFilter
          "
          >当前目录没有更多可筛选的分类。</span
        >
      </div>
      <div v-if="activeFilters.length" class="catalog-active-filters" aria-label="当前筛选条件">
        <span>已筛选</span>
        <button
          v-for="filter in activeFilters"
          :key="filter.key"
          type="button"
          :aria-label="`移除${filter.label}`"
          @click="filter.clear"
        >
          <span>{{ filter.label }}</span
          ><X :size="12" aria-hidden="true" />
        </button>
        <button class="repository-reset" type="button" @click="clearAllCatalogFilters">清除筛选</button>
      </div>
    </section>
    <div
      ref="catalogLayout"
      class="repository-catalog-layout catalog-resizable-layout"
      :class="{ 'has-preview': previewLayout.visible.value }"
      :style="{ '--catalog-preview-width': `${previewLayout.effectiveWidth.value}px` }"
    >
      <div class="repository-catalog-content">
        <div v-if="loading" class="repository-index-loading" aria-label="正在加载策略">
          <div v-for="index in 5" :key="index" class="skeleton-row"><span></span><span></span><span></span></div>
        </div>
        <div v-else-if="error" class="catalog-state catalog-state-error" role="alert">
          <strong>策略目录加载失败</strong>
          <p><UserFacingMessage :message="error" /></p>
          <button @click="loadCatalog">重新加载</button>
        </div>
        <div v-else-if="!items.length" class="catalog-state">
          <strong>策略库为空</strong>
          <p>可在管理后台导入项目支持的策略。</p>
          <a href="/admin">打开管理后台</a>
        </div>
        <div v-else-if="!filteredItems.length" class="catalog-state">
          <strong>没有匹配的策略</strong>
          <p>调整关键词或筛选条件后重试。</p>
          <button @click="clearAllCatalogFilters">清除筛选</button>
        </div>
        <section v-else-if="indexView" class="repository-index-list" aria-label="策略研究索引">
          <div class="repository-index-head">
            <span>策略研究索引</span
            ><span>{{
              props.showCompare ? '点击名称预览 · J / K 切换 · 空格对比' : '点击名称预览 · J / K 切换 · Enter 档案'
            }}</span>
          </div>
          <StrategyIndexEntry
            v-for="(item, index) in pageItems"
            :key="item.name"
            :item="item"
            :display-rank="(page - 1) * pageSize + index + 1"
            :expanded="splitView && activePreviewName === item.name"
            :inline-preview="inlinePreview"
            :running="backtestProgress.running && backtestProgress.current === item.name"
            :run-disabled="backtestBusy"
            :show-compare="props.showCompare"
            :selected-for-compare="selectedCompareNames.includes(item.name)"
            :compare-disabled="selectedCompareNames.length >= MAX_COMPARE_ITEMS"
            :detail-href="buildDetailHref(item.name)"
            @toggle-preview="handleSelectPreview"
            @toggle-compare="toggleCompare"
            @run="openBacktestDialog(item)"
            @open-detail="recordCatalogScroll"
          />
        </section>
        <section v-else class="strategy-table-shell" role="table" aria-label="策略回测结果">
          <div class="strategy-table-head" role="row">
            <span role="columnheader" :aria-sort="sortMode === 'name' ? 'ascending' : 'none'">
              <button type="button" @click="sortMode = 'name'">
                策略名称<ArrowUpDown :size="12" aria-hidden="true" />
              </button>
            </span>
            <span role="columnheader">净值走势</span>
            <span
              v-for="column in sortableColumns"
              :key="column.mode"
              role="columnheader"
              :aria-sort="
                sortMode === column.mode ? (column.mode === 'drawdown_asc' ? 'ascending' : 'descending') : 'none'
              "
            >
              <button type="button" :class="{ 'is-sorted': sortMode === column.mode }" @click="sortMode = column.mode">
                {{ column.label }}
                <ArrowUp
                  v-if="sortMode === column.mode && column.mode === 'drawdown_asc'"
                  :size="12"
                  aria-hidden="true"
                />
                <ArrowDown v-else-if="sortMode === column.mode" :size="12" aria-hidden="true" />
                <ArrowUpDown v-else :size="12" aria-hidden="true" />
              </button>
            </span>
            <span role="columnheader" class="sr-only">操作</span>
          </div>
          <div class="strategy-table-body" role="rowgroup">
            <StrategyCard
              v-for="(item, index) in pageItems"
              :key="item.name"
              :item="item"
              :display-rank="(page - 1) * pageSize + index + 1"
              :running="backtestProgress.running && backtestProgress.current === item.name"
              :run-disabled="backtestBusy"
              :show-compare="props.showCompare"
              :selected-for-compare="selectedCompareNames.includes(item.name)"
              :compare-disabled="selectedCompareNames.length >= MAX_COMPARE_ITEMS"
              :detail-href="buildDetailHref(item.name)"
              :active-for-preview="splitView && activePreviewName === item.name"
              @run="openBacktestDialog(item)"
              @toggle-compare="toggleCompare"
              @open-detail="recordCatalogScroll"
              @select-preview="handleSelectPreview"
            />
          </div>
        </section>

        <footer v-if="!loading && !error && filteredItems.length" class="repository-pagination">
          <span
            >显示 {{ (page - 1) * pageSize + 1 }}–{{ Math.min(page * pageSize, filteredItems.length) }} /
            {{ filteredItems.length }}</span
          >
          <div>
            <select v-model.number="pageSize" aria-label="每页条数" @change="page = 1">
              <option :value="8">8 条 / 页</option>
              <option :value="16">16 条 / 页</option>
              <option :value="32">32 条 / 页</option></select
            ><button :disabled="page <= 1" aria-label="上一页" @click="page--"><ChevronLeft :size="15" /></button
            ><button
              v-for="number in pageCount"
              :key="number"
              :aria-current="number === page ? 'page' : undefined"
              :aria-label="'第 ' + number + ' 页'"
              @click="page = number"
            >
              {{ number }}</button
            ><button :disabled="page >= pageCount" aria-label="下一页" @click="page++">
              <ChevronRight :size="15" />
            </button>
          </div>
        </footer>
        <div v-if="hasEvaluationSummary" class="catalog-evaluation-notice" :class="'is-' + catalogEvaluation.status">
          <CheckCheck v-if="catalogEvaluation.status === 'comparable'" :size="15" /><span
            >{{ catalogEvaluation.label }} · {{ catalogEvaluation.windowText || catalogEvaluation.detail }}</span
          >
        </div>
      </div>
      <div
        v-if="previewLayout.visible.value"
        class="catalog-preview-resizer"
        role="separator"
        tabindex="0"
        aria-orientation="vertical"
        aria-label="调整预览侧栏宽度"
        aria-controls="catalog-research-preview"
        :aria-valuemin="previewLayout.minWidth"
        :aria-valuemax="previewLayout.maxWidth.value"
        :aria-valuenow="previewLayout.effectiveWidth.value"
        :aria-valuetext="`${previewLayout.effectiveWidth.value} 像素`"
        title="拖动调整宽度；左右方向键微调，Home / End 调整至最窄 / 最宽"
        @pointerdown="previewLayout.startResize"
        @keydown.stop="previewLayout.resizeKeydown"
      >
        <span></span>
      </div>
      <StrategyResearchAside
        v-if="previewLayout.visible.value"
        id="catalog-research-preview"
        :strategies="featuredStrategies"
        :active-name="splitView ? activePreviewName : ''"
        :filter-summary="focusFilterSummary"
        :styles="styleOptions"
        :style-filter="styleFilter"
        :loading="loading"
        :show-compare="props.showCompare"
        @style="styleFilter = $event"
        @select="selectPreview"
        @clear="clearPreview"
        @collapse="togglePreviewSidebar"
      />
    </div>
    <CompareToolbar
      v-if="props.showCompare && selectedCompareItems.length"
      :items="selectedCompareItems"
      :status-text="compareStatusText"
      :backtest-status-text="compareBacktestStatusText"
      :can-open-compare="canOpenCompare"
      :can-run-selected="canRunSelected"
      @remove="removeCompareItem"
      @clear="clearCompareSelection"
      @open-compare="openComparePage"
      @run-selected="openBacktestDialog(selectedCompareItems)"
    />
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
            <button
              type="button"
              title="关闭"
              aria-label="关闭回测窗口"
              :disabled="actionPending"
              @click="closeBacktestDialog"
            >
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
          <p v-if="runDialogError" id="backtest-dialog-error" class="backtest-dialog-error" role="alert">
            <UserFacingMessage :message="runDialogError" fallback="回测提交失败，请重试；若仍失败，请联系维护人员。" />
          </p>

          <footer class="backtest-dialog-actions">
            <button class="dialog-secondary" type="button" :disabled="actionPending" @click="closeBacktestDialog">
              取消
            </button>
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

<style src="./strategy-index.css"></style>

<style scoped>
.research-saved-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 10px;
  margin: 12px 0;
}
.catalog-favorites-toggle {
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  padding: 8px 12px;
  border-radius: 6px;
  border: 1px solid var(--ui-border);
  background: var(--ui-surface);
  color: var(--ui-text);
  cursor: pointer;
  font: inherit;
  font-size: 13px;
}
.catalog-favorites-toggle[aria-pressed='true'] {
  color: var(--ui-primary);
  background: var(--ui-primary-soft);
  border-color: var(--ui-primary-border);
}
@media (pointer: coarse) {
  .catalog-favorites-toggle {
    min-height: 44px;
  }
}
.research-saved-toolbar > button {
  margin-top: 10px;
}
.research-saved-toolbar .saved-research {
  flex: 1;
  min-width: min(280px, 100%);
}
</style>

<style src="./catalog-workspace.css"></style>
