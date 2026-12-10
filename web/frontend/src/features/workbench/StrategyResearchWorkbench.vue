<script setup lang="ts">
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  LayoutGrid,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Search,
  Star,
  X,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchLibraryCatalog } from '../../api/strategies'
import UserFacingMessage from '../../components/UserFacingMessage.vue'
import { useResearchPreferences } from '../../stores/researchPreferences'
import type { LibraryCatalogResponse, StrategyLibraryItem } from '../../types/library'
import StrategyLibraryPage from '../catalog/StrategyLibraryPage.vue'
import {
  catalogItemState,
  hasMeaningfulFilter,
  matchesCatalogStatus,
  sortCatalogItems,
  type CatalogSortMode,
} from '../catalog/catalogModel'
import StrategySparkline from '../catalog/components/StrategySparkline.vue'
import StrategyDetailPage from '../detail/StrategyDetailPage.vue'

const RAIL_COLLAPSED_KEY = 'strategy-workbench:rail-collapsed'

const props = withDefaults(
  defineProps<{
    strategyName?: string
    returnTo?: string | null
    initialMode?: 'workbench' | 'catalog'
  }>(),
  {
    strategyName: '',
    returnTo: null,
    initialMode: 'workbench',
  },
)

const emit = defineEmits<{
  'page-title': [page: { name: string; title: string }]
}>()

const { favorites } = useResearchPreferences()

const mode = ref<'workbench' | 'catalog'>(props.strategyName ? 'workbench' : props.initialMode)
const catalog = ref<LibraryCatalogResponse | null>(null)
const catalogLoading = ref(true)
const catalogError = ref('')
const searchQuery = ref('')
const styleFilter = ref('all')
const statusFilter = ref('all')
const favoritesOnly = ref(false)
const sortMode = ref<CatalogSortMode>('risk_adjusted')
const searchInput = ref<HTMLInputElement | null>(null)
const selectedFallbackName = ref('')
const mobileDrawerOpen = ref(false)

function loadRailCollapsed(): boolean {
  try {
    return window.localStorage.getItem(RAIL_COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}

const railCollapsed = ref(typeof window !== 'undefined' ? loadRailCollapsed() : false)
let catalogRequestId = 0
let catalogController: AbortController | null = null

const items = computed<StrategyLibraryItem[]>(() => catalog.value?.items ?? [])
const styleOptions = computed(() => catalog.value?.filters?.styles ?? [])
const statusOptions = computed(() => catalog.value?.filters?.statuses ?? [])
const showStyleFilter = computed(() => hasMeaningfulFilter(styleOptions.value))
const showStatusFilter = computed(() => hasMeaningfulFilter(statusOptions.value))

const filteredItems = computed<StrategyLibraryItem[]>(() => {
  const query = searchQuery.value.trim().toLowerCase()
  const rows = items.value.filter((item) => {
    if (favoritesOnly.value && !favorites.value.includes(item.name)) return false
    if (styleFilter.value !== 'all' && item.style !== styleFilter.value && item.style_label !== styleFilter.value)
      return false
    if (!matchesCatalogStatus(item, statusFilter.value)) return false
    if (!query) return true
    return [item.name, item.title, item.summary, item.style_label, item.family_label, item.portfolio_label]
      .map((value) => String(value || '').toLowerCase())
      .join(' ')
      .includes(query)
  })
  return sortCatalogItems(rows, sortMode.value)
})

const hasActiveFilters = computed(
  () =>
    Boolean(searchQuery.value.trim()) ||
    styleFilter.value !== 'all' ||
    statusFilter.value !== 'all' ||
    favoritesOnly.value,
)

const defaultRankedName = computed(() => {
  const ready = filteredItems.value.find((item) => catalogItemState(item) === 'ready')
  return ready?.name || filteredItems.value[0]?.name || items.value[0]?.name || ''
})

const effectiveStrategyName = computed(
  () => props.strategyName || selectedFallbackName.value || defaultRankedName.value,
)

const activeIndex = computed(() => filteredItems.value.findIndex((item) => item.name === effectiveStrategyName.value))

const activeCatalogItem = computed(
  () =>
    filteredItems.value[activeIndex.value] ||
    items.value.find((item) => item.name === effectiveStrategyName.value) ||
    null,
)

const countSummary = computed(() => {
  if (catalogLoading.value && !items.value.length) return '...'
  if (filteredItems.value.length === items.value.length) return String(items.value.length)
  return `${filteredItems.value.length}/${items.value.length}`
})

function clearRailSearch() {
  searchQuery.value = ''
  void nextTick(() => {
    searchInput.value?.focus()
  })
}

function resetRailFilters() {
  searchQuery.value = ''
  styleFilter.value = 'all'
  statusFilter.value = 'all'
  favoritesOnly.value = false
}

function toggleRailCollapsed() {
  railCollapsed.value = !railCollapsed.value
  try {
    window.localStorage.setItem(RAIL_COLLAPSED_KEY, railCollapsed.value ? '1' : '0')
  } catch {
    // Ignore unavailable storage.
  }
}

function selectStrategy(name: string) {
  if (!name) return
  selectedFallbackName.value = name
  mode.value = 'workbench'
  mobileDrawerOpen.value = false
  const targetPath = `/strategies/${encodeURIComponent(name)}`
  if (window.location.pathname !== targetPath || window.location.search) {
    window.history.pushState(window.history.state, '', targetPath)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
}

function scrollActiveRailIntoView() {
  void nextTick(() => {
    const activeEl = document.querySelector('.workbench-rail-item.is-active')
    if (activeEl instanceof HTMLElement && typeof activeEl.scrollIntoView === 'function') {
      activeEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  })
}

function stepStrategy(delta: -1 | 1) {
  const list = filteredItems.value
  if (list.length < 2) return
  const currentIdx = activeIndex.value
  const nextIdx = currentIdx < 0 ? 0 : (currentIdx + delta + list.length) % list.length
  const nextItem = list[nextIdx]
  if (nextItem) {
    selectStrategy(nextItem.name)
    scrollActiveRailIntoView()
  }
}

function openFullCatalog() {
  mode.value = 'catalog'
  mobileDrawerOpen.value = false
  const target = '/strategies?view=catalog'
  if (`${window.location.pathname}${window.location.search}` !== target) {
    window.history.pushState(window.history.state, '', target)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
}

function returnToWorkbench() {
  mode.value = 'workbench'
  const name = effectiveStrategyName.value
  const target = name ? `/strategies/${encodeURIComponent(name)}` : '/strategies'
  if (`${window.location.pathname}${window.location.search}` !== target) {
    window.history.pushState(window.history.state, '', target)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
}

function handleDetailTitle(payload: { name: string; title: string }) {
  emit('page-title', payload)
}

function formatReturn(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}%`
}

function formatDrawdown(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return `-${(Math.abs(value) * 100).toFixed(1)}%`
}

function railStatusLabel(item: StrategyLibraryItem): string {
  const state = catalogItemState(item)
  if (state === 'failed') return '回测失败'
  if (state === 'stale') return '结果过期'
  return '待回测'
}

async function loadCatalog() {
  const requestId = ++catalogRequestId
  catalogController?.abort()
  const controller = new AbortController()
  catalogController = controller
  catalogLoading.value = true
  catalogError.value = ''
  try {
    const response = await fetchLibraryCatalog(controller.signal)
    if (requestId !== catalogRequestId) return
    catalog.value = response
    if (!props.strategyName && !selectedFallbackName.value && defaultRankedName.value) {
      selectedFallbackName.value = defaultRankedName.value
    }
  } catch (reason) {
    if (requestId !== catalogRequestId || controller.signal.aborted) return
    catalogError.value = reason instanceof Error ? reason.message : String(reason)
  } finally {
    if (requestId === catalogRequestId) {
      catalogLoading.value = false
      if (catalogController === controller) catalogController = null
    }
  }
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName.toLowerCase()
  return tag === 'input' || tag === 'textarea' || tag === 'select' || target.isContentEditable
}

function handleKeydown(event: KeyboardEvent) {
  if (mode.value !== 'workbench') return
  if (event.key === 'Escape' && mobileDrawerOpen.value) {
    event.preventDefault()
    mobileDrawerOpen.value = false
    return
  }
  if (event.target === searchInput.value && event.key === 'Escape') {
    event.preventDefault()
    if (searchQuery.value) {
      searchQuery.value = ''
    } else {
      searchInput.value?.blur()
    }
    return
  }
  if (isEditableElement(event.target)) return
  if (document.querySelector('[role="dialog"][aria-modal="true"]')) return
  if (event.ctrlKey || event.metaKey || event.altKey) return

  const key = event.key.toLowerCase()
  if (event.key === '/') {
    event.preventDefault()
    if (railCollapsed.value) {
      railCollapsed.value = false
    }
    void nextTick(() => {
      searchInput.value?.focus()
      searchInput.value?.select()
    })
  } else if (key === 'j') {
    event.preventDefault()
    stepStrategy(1)
  } else if (key === 'k') {
    event.preventDefault()
    stepStrategy(-1)
  }
}

watch(
  () => props.strategyName,
  (nextName) => {
    if (nextName) {
      selectedFallbackName.value = nextName
      mode.value = 'workbench'
      mobileDrawerOpen.value = false
    }
  },
)

watch(
  () => props.initialMode,
  (nextMode) => {
    if (!props.strategyName) {
      mode.value = nextMode
    }
  },
)

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
  void loadCatalog()
})

onBeforeUnmount(() => {
  catalogRequestId += 1
  catalogController?.abort()
  catalogController = null
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <section
    class="strategy-workbench"
    :class="{
      'is-catalog-mode': mode === 'catalog',
      'is-rail-collapsed': railCollapsed,
      'is-drawer-open': mobileDrawerOpen,
    }"
    aria-label="策略研究工作台"
  >
    <template v-if="mode === 'catalog'">
      <div class="workbench-catalog-banner">
        <button type="button" class="workbench-back-btn" @click="returnToWorkbench">
          <ArrowLeft :size="14" aria-hidden="true" />
          <span>返回详情工作台</span>
        </button>
        <span class="workbench-catalog-caption">全库策略检索 · 指标表对比 · 批量回测与目录导出</span>
      </div>
      <StrategyLibraryPage :show-compare="false" />
    </template>

    <div v-else class="workbench-split-shell">
      <div
        v-if="mobileDrawerOpen"
        class="workbench-drawer-backdrop"
        aria-hidden="true"
        @click="mobileDrawerOpen = false"
      ></div>

      <aside
        id="workbench-strategy-rail"
        class="workbench-strategy-rail"
        :class="{ 'is-open': mobileDrawerOpen }"
        aria-label="策略导航列表"
      >
        <header class="workbench-rail-header">
          <div class="workbench-rail-title">
            <h2>策略列表</h2>
            <span class="workbench-rail-count">{{ countSummary }}</span>
          </div>
          <div class="workbench-rail-actions">
            <button
              type="button"
              class="workbench-rail-catalog-btn"
              title="切换全库列表、指标表与批量回测"
              @click="openFullCatalog"
            >
              <LayoutGrid :size="13" aria-hidden="true" />
              <span>全库</span>
            </button>
            <button
              type="button"
              class="workbench-rail-icon-btn"
              title="刷新策略目录"
              aria-label="刷新策略目录"
              :disabled="catalogLoading"
              @click="loadCatalog"
            >
              <RefreshCw :size="14" :class="{ 'is-spinning': catalogLoading }" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="workbench-rail-icon-btn workbench-desktop-only"
              title="收起策略列表"
              aria-label="收起策略列表"
              @click="toggleRailCollapsed"
            >
              <PanelLeftClose :size="15" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="workbench-rail-icon-btn workbench-mobile-only"
              title="关闭策略列表"
              aria-label="关闭策略列表"
              @click="mobileDrawerOpen = false"
            >
              <X :size="15" aria-hidden="true" />
            </button>
          </div>
        </header>

        <div class="workbench-rail-controls">
          <label class="workbench-rail-search">
            <span class="sr-only">搜索策略</span>
            <Search :size="14" aria-hidden="true" />
            <input ref="searchInput" v-model="searchQuery" type="search" placeholder="搜索策略名称、标识或摘要" />
            <button
              v-if="searchQuery"
              type="button"
              class="workbench-rail-search-clear"
              aria-label="清空搜索"
              title="清空搜索"
              @click="clearRailSearch"
            >
              <X :size="12" aria-hidden="true" />
            </button>
            <kbd v-else class="ui-kbd" aria-hidden="true">/</kbd>
          </label>

          <div class="workbench-rail-filter-row">
            <select v-model="sortMode" class="workbench-rail-select" aria-label="侧栏策略排序">
              <option value="risk_adjusted">风险调整</option>
              <option value="return_desc">累计收益</option>
              <option value="ann_return_desc">年化收益</option>
              <option value="drawdown_asc">最小回撤</option>
              <option value="sharpe_desc">Sharpe</option>
              <option value="win_desc">交易胜率</option>
              <option value="updated_desc">最近回测</option>
              <option value="name">策略名称</option>
            </select>

            <button
              type="button"
              class="workbench-rail-fav-btn"
              :aria-pressed="favoritesOnly"
              :title="favoritesOnly ? '显示全部策略' : '仅看已关注策略'"
              @click="favoritesOnly = !favoritesOnly"
            >
              <Star :size="13" :fill="favoritesOnly ? 'currentColor' : 'none'" aria-hidden="true" />
              <span>{{ favorites.length }}</span>
            </button>
          </div>

          <div v-if="showStyleFilter || showStatusFilter || hasActiveFilters" class="workbench-rail-subfilters">
            <select
              v-if="showStyleFilter"
              v-model="styleFilter"
              class="workbench-rail-select"
              aria-label="侧栏策略风格"
            >
              <option v-for="option in styleOptions" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
            <select
              v-if="showStatusFilter"
              v-model="statusFilter"
              class="workbench-rail-select"
              aria-label="侧栏结果状态"
            >
              <option v-for="option in statusOptions" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
            <button v-if="hasActiveFilters" type="button" class="workbench-rail-clear" @click="resetRailFilters">
              清除
            </button>
          </div>
        </div>

        <div class="workbench-rail-body">
          <div v-if="catalogLoading && !items.length" class="workbench-rail-skeleton" aria-label="正在载入策略列表">
            <div v-for="index in 7" :key="index" class="workbench-skeleton-item">
              <span></span>
              <span></span>
            </div>
          </div>

          <div v-else-if="catalogError && !items.length" class="workbench-rail-empty" role="alert">
            <strong>策略目录加载失败</strong>
            <p><UserFacingMessage :message="catalogError" /></p>
            <button type="button" class="workbench-rail-retry" @click="loadCatalog">重新加载</button>
          </div>

          <div v-else-if="!items.length" class="workbench-rail-empty">
            <strong>策略库为空</strong>
            <p>可在管理后台或策略生产中新增策略。</p>
            <a class="workbench-rail-retry" href="/admin">打开管理后台</a>
          </div>

          <div v-else-if="!filteredItems.length" class="workbench-rail-empty">
            <strong>没有匹配的策略</strong>
            <p>调整关键词或筛选条件后再试。</p>
            <button type="button" class="workbench-rail-retry" @click="resetRailFilters">清除筛选</button>
          </div>

          <ul v-else class="workbench-rail-list" role="list">
            <li v-for="(item, index) in filteredItems" :key="item.name">
              <button
                type="button"
                class="workbench-rail-item"
                :class="{
                  'is-active': item.name === effectiveStrategyName,
                  [`is-${catalogItemState(item)}`]: true,
                }"
                :data-strategy="item.name"
                :aria-current="item.name === effectiveStrategyName ? 'true' : undefined"
                @click="selectStrategy(item.name)"
              >
                <div class="rail-item-top">
                  <span class="rail-item-rank">{{ String(index + 1).padStart(2, '0') }}</span>
                  <span class="rail-item-title" :title="item.title || item.name">{{ item.title || item.name }}</span>
                  <Star
                    v-if="favorites.includes(item.name)"
                    :size="12"
                    fill="currentColor"
                    class="rail-item-fav"
                    aria-hidden="true"
                  />
                  <span class="rail-item-dot" :class="`is-${catalogItemState(item)}`" aria-hidden="true"></span>
                </div>

                <div class="rail-item-bottom">
                  <div class="rail-item-metrics">
                    <span v-if="item.style_label" class="rail-item-tag">{{ item.style_label }}</span>
                    <template v-if="catalogItemState(item) === 'ready'">
                      <strong
                        class="rail-item-return"
                        :class="(item.cum_return ?? 0) >= 0 ? 'metric-positive' : 'metric-negative'"
                      >
                        {{ formatReturn(item.cum_return) }}
                      </strong>
                      <span class="rail-item-dd">{{ formatDrawdown(item.max_drawdown) }}</span>
                    </template>
                    <span v-else class="rail-item-status">{{ railStatusLabel(item) }}</span>
                  </div>
                  <div v-if="catalogItemState(item) === 'ready' && item.sparkline?.length" class="rail-item-spark">
                    <StrategySparkline :values="item.sparkline" :label="`${item.title || item.name}净值缩略图`" />
                  </div>
                </div>
              </button>
            </li>
          </ul>
        </div>

        <footer v-if="filteredItems.length" class="workbench-rail-footer">
          <span class="workbench-rail-footer-status">
            <span>{{
              activeIndex >= 0 ? `${activeIndex + 1} / ${filteredItems.length}` : `${filteredItems.length} 项`
            }}</span>
            <span v-if="filteredItems.length > 1" class="workbench-rail-hint">
              <kbd class="ui-kbd">J</kbd>/<kbd class="ui-kbd">K</kbd> 切换
            </span>
          </span>
          <div class="workbench-rail-stepper">
            <button
              type="button"
              aria-label="上一个策略"
              title="上一个策略"
              :disabled="filteredItems.length < 2"
              @click="stepStrategy(-1)"
            >
              <ChevronLeft :size="14" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="下一个策略"
              title="下一个策略"
              :disabled="filteredItems.length < 2"
              @click="stepStrategy(1)"
            >
              <ChevronRight :size="14" aria-hidden="true" />
            </button>
          </div>
        </footer>
      </aside>

      <div class="workbench-detail-stage">
        <div class="workbench-stage-bar" :class="{ 'is-visible-desktop': railCollapsed }">
          <button
            type="button"
            class="workbench-stage-toggle workbench-desktop-only"
            aria-controls="workbench-strategy-rail"
            :aria-expanded="!railCollapsed"
            @click="toggleRailCollapsed"
          >
            <PanelLeftOpen :size="15" aria-hidden="true" />
            <span>展开策略列表</span>
            <em>{{ countSummary }}</em>
          </button>
          <button
            type="button"
            class="workbench-stage-toggle workbench-mobile-only"
            aria-controls="workbench-strategy-rail"
            :aria-expanded="mobileDrawerOpen"
            @click="mobileDrawerOpen = true"
          >
            <PanelLeftOpen :size="15" aria-hidden="true" />
            <span>切换策略</span>
            <em>{{ activeCatalogItem?.title || effectiveStrategyName || countSummary }}</em>
          </button>

          <div class="workbench-stage-right">
            <div v-if="filteredItems.length > 1" class="workbench-rail-stepper">
              <button type="button" aria-label="切换上一策略" title="上一策略" @click="stepStrategy(-1)">
                <ChevronLeft :size="14" aria-hidden="true" />
              </button>
              <span>{{ activeIndex >= 0 ? `${activeIndex + 1}/${filteredItems.length}` : filteredItems.length }}</span>
              <button type="button" aria-label="切换下一策略" title="下一策略" @click="stepStrategy(1)">
                <ChevronRight :size="14" aria-hidden="true" />
              </button>
            </div>
            <button type="button" class="workbench-stage-catalog-btn" @click="openFullCatalog">
              <LayoutGrid :size="14" aria-hidden="true" />
              <span>全库列表</span>
            </button>
          </div>
        </div>

        <StrategyDetailPage
          v-if="effectiveStrategyName"
          :name="effectiveStrategyName"
          :return-to="returnTo"
          workbench-mode
          @page-title="handleDetailTitle"
        />

        <section v-else-if="catalogLoading" class="workbench-stage-state" aria-live="polite" aria-busy="true">
          <strong>正在进入策略研究工作台…</strong>
          <span>正在同步策略目录与默认策略详情</span>
        </section>

        <section v-else-if="catalogError" class="workbench-stage-state is-error" role="alert">
          <strong>策略目录加载失败</strong>
          <p><UserFacingMessage :message="catalogError" /></p>
          <button type="button" class="workbench-rail-retry" @click="loadCatalog">重新加载</button>
        </section>

        <section v-else class="workbench-stage-state">
          <strong>当前暂无可研究的策略</strong>
          <p>请先在管理后台导入策略，或前往策略生产生成新策略。</p>
          <div class="workbench-stage-state-actions">
            <a href="/strategy-production" class="workbench-stage-primary">进入策略生产</a>
            <a href="/admin" class="workbench-rail-retry">管理后台</a>
          </div>
        </section>
      </div>
    </div>
  </section>
</template>

<style src="./strategy-workbench.css"></style>
