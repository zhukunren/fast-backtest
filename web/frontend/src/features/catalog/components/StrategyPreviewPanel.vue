<script setup lang="ts">
import UserFacingMessage from '../../../components/UserFacingMessage.vue'
import { ArrowUpRight, Check, Play, RefreshCw, TrendingUp, X } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchLibraryDetail, fetchLibraryNetValue } from '../../../api/strategies'
import type { LibraryDetailResponse, NetValuePayload, StrategyLibraryItem } from '../../../types/library'
import { catalogItemState, formatEvaluationWindow } from '../catalogModel'

const props = defineProps<{
  item: StrategyLibraryItem
  running?: boolean
  runDisabled?: boolean
  selectedForCompare?: boolean
  compareDisabled?: boolean
  detailHref: string
  embedded?: boolean
}>()

const emit = defineEmits<{
  close: []
  run: [name: string]
  toggleCompare: [name: string]
  openDetail: [name: string]
}>()

const netValueLoading = ref(false)
const netValueError = ref('')
const netValueData = ref<NetValuePayload | null>(null)
const definition = ref<LibraryDetailResponse | null>(null)
const definitionError = ref('')
const definitionLoading = ref(false)
let definitionToken = 0
const buyLogic = computed(() => definition.value?.catalog_entry?.buy_logic || props.item.buy_logic || '')
const sellLogic = computed(() => definition.value?.catalog_entry?.sell_logic || props.item.sell_logic || '')

async function loadDefinition() {
  const token = ++definitionToken
  definitionLoading.value = true
  definitionError.value = ''
  try {
    const payload = await fetchLibraryDetail(props.item.name)
    if (token === definitionToken) definition.value = payload
  } catch (error) {
    if (token === definitionToken) definitionError.value = error instanceof Error ? error.message : '策略规则加载失败'
  } finally {
    if (token === definitionToken) definitionLoading.value = false
  }
}

let abortController: AbortController | null = null

const title = computed(() => props.item.title || props.item.name)
const summary = computed(() => props.item.summary || '未提供策略描述')
const itemState = computed(() => catalogItemState(props.item))
const isRunning = computed(() => Boolean(props.running))
const evalWindowText = computed(() => formatEvaluationWindow(props.item))

const statusLabel = computed(() => {
  if (isRunning.value) return '回测中'
  const label = String(props.item.status_label || '').trim()
  if (itemState.value === 'stale') return label && label !== '已完成' ? label : '缓存不可用'
  if (itemState.value === 'failed') return label && label !== '已完成' ? label : '回测失败'
  if (itemState.value === 'ready') return label && label !== '待回测' ? label : '已完成'
  return label || '待回测'
})

const statusClass = computed(() => {
  if (isRunning.value) return 'is-running'
  if (itemState.value === 'ready') return 'is-ready'
  if (itemState.value === 'stale') return 'is-stale'
  if (itemState.value === 'failed') return 'is-failed'
  return 'is-idle'
})

const tags = computed(() =>
  [props.item.style_label, props.item.portfolio_label, props.item.family_label]
    .map((v) => String(v || '').trim())
    .filter((v, i, arr) => v && arr.indexOf(v) === i)
    .slice(0, 3),
)

function formatPercent(value?: number | null, showSign = false): string {
  if (itemState.value !== 'ready' || typeof value !== 'number' || !Number.isFinite(value)) return '—'
  const sign = showSign && value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}%`
}

function formatDrawdown(value?: number | null): string {
  return itemState.value === 'ready' && typeof value === 'number' && Number.isFinite(value)
    ? `-${(Math.abs(value) * 100).toFixed(2)}%`
    : '—'
}

function formatNumber(value?: number | null, digits = 2): string {
  return itemState.value === 'ready' && typeof value === 'number' && Number.isFinite(value)
    ? value.toFixed(digits)
    : '—'
}

function formatCount(value?: number | null): string {
  return itemState.value === 'ready' && typeof value === 'number' && Number.isFinite(value)
    ? Math.round(value).toLocaleString('zh-CN')
    : '—'
}

async function loadNetValue(name: string) {
  abortController?.abort()
  const controller = new AbortController()
  abortController = controller
  netValueLoading.value = true
  netValueError.value = ''
  netValueData.value = null

  try {
    const payload = await fetchLibraryNetValue(name, controller.signal)
    if (controller.signal.aborted) return
    const values = payload.net_value || []
    if (
      values.length &&
      (payload.dates?.length !== values.length ||
        values.some((value) => typeof value !== 'number' || !Number.isFinite(value) || value <= 0))
    ) {
      throw new Error('净值数据不完整，请刷新结果后重试。')
    }
    netValueData.value = payload
  } catch (err) {
    if (controller.signal.aborted) return
    netValueError.value = err instanceof Error ? err.message : '获取净值曲线失败'
  } finally {
    if (!controller.signal.aborted) {
      netValueLoading.value = false
    }
  }
}

watch(
  () => [props.item.name, props.item.cache_generation_id, props.item.timestamp, itemState.value],
  () => {
    abortController?.abort()
    netValueData.value = null
    netValueError.value = ''
    netValueLoading.value = false
    definition.value = null
    void loadDefinition()
    if (props.item.name && itemState.value === 'ready') void loadNetValue(props.item.name)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  definitionToken += 1
  abortController?.abort()
  abortController = null
})

// SVG curve calculation
const curveMetrics = computed(() => {
  if (itemState.value !== 'ready' || netValueError.value) return null
  const dates = netValueData.value?.dates || []
  const values = (netValueData.value?.net_value || []).filter(
    (value): value is number => typeof value === 'number' && Number.isFinite(value),
  )

  // Fallback to sparkline if net value data is empty
  const rawValues =
    values.length >= 2
      ? values
      : (props.item.sparkline || []).filter(
          (value): value is number => typeof value === 'number' && Number.isFinite(value),
        )

  if (rawValues.length < 2) return null

  const min = Math.min(...rawValues)
  const max = Math.max(...rawValues)
  const range = max - min || 1
  const first = rawValues[0] || 1
  const last = rawValues.at(-1) || 1
  const isPositive = last >= first

  const points = rawValues.map((val, idx) => {
    const x = (idx / (rawValues.length - 1)) * 320
    const y = 110 - ((val - min) / range) * 90
    return { x: Number(x.toFixed(1)), y: Number(y.toFixed(1)) }
  })

  const polylineStr = points.map((p) => `${p.x},${p.y}`).join(' ')
  const areaStr = `0,120 ${polylineStr} 320,120`

  return {
    polyline: polylineStr,
    area: areaStr,
    isPositive,
    min: min.toFixed(2),
    max: max.toFixed(2),
    startDate: dates[0] || props.item.start_time || '',
    endDate: dates.at(-1) || props.item.end_time || '',
  }
})
</script>

<template>
  <aside class="strategy-preview-panel" :class="{ 'is-embedded': embedded }" aria-label="策略研究摘要">
    <header v-if="!embedded" class="preview-panel-header">
      <div class="preview-header-main">
        <div class="preview-title-row">
          <h2 class="preview-title" :title="title">{{ title }}</h2>
          <span class="library-status" :class="statusClass">
            <span class="status-dot" aria-hidden="true"></span>
            {{ statusLabel }}
          </span>
        </div>
        <div class="preview-code-row">
          <code>{{ item.name }}</code>
          <span v-for="tag in tags" :key="tag" class="preview-tag">{{ tag }}</span>
        </div>
      </div>
      <button
        class="preview-close-button"
        type="button"
        title="关闭预览 (Esc)"
        aria-label="关闭预览"
        @click="emit('close')"
      >
        <X :size="16" aria-hidden="true" />
      </button>
    </header>

    <div class="preview-panel-actions">
      <a class="preview-primary-btn" :href="detailHref" @click="emit('openDetail', item.name)">
        <span>完整详情</span>
        <ArrowUpRight :size="14" aria-hidden="true" />
      </a>
      <button
        class="preview-action-btn"
        type="button"
        :disabled="runDisabled || running"
        @click="emit('run', item.name)"
      >
        <Play :size="13" fill="currentColor" aria-hidden="true" />
        <span>{{ running ? '回测中' : '重新回测' }}</span>
      </button>
      <button
        class="preview-action-btn"
        type="button"
        :class="{ 'is-selected': selectedForCompare }"
        :disabled="compareDisabled && !selectedForCompare"
        @click="emit('toggleCompare', item.name)"
      >
        <Check v-if="selectedForCompare" :size="13" aria-hidden="true" />
        <span>{{ selectedForCompare ? '已加入对比' : '加入对比' }}</span>
      </button>
    </div>

    <!-- 核心 KPI 矩阵 -->
    <section class="preview-kpi-grid" aria-label="核心表现">
      <div class="preview-kpi-card">
        <span class="preview-kpi-label">累计收益</span>
        <strong
          class="preview-kpi-value"
          :class="typeof item.cum_return === 'number' && item.cum_return >= 0 ? 'metric-up' : 'metric-down'"
        >
          {{ formatPercent(item.cum_return, true) }}
        </strong>
      </div>
      <div class="preview-kpi-card">
        <span class="preview-kpi-label">年化收益</span>
        <strong
          class="preview-kpi-value"
          :class="typeof item.ann_return === 'number' && item.ann_return >= 0 ? 'metric-up' : 'metric-down'"
        >
          {{ formatPercent(item.ann_return, true) }}
        </strong>
      </div>
      <div class="preview-kpi-card">
        <span class="preview-kpi-label">最大回撤</span>
        <strong class="preview-kpi-value metric-down">
          {{ formatDrawdown(item.max_drawdown) }}
        </strong>
      </div>
      <div class="preview-kpi-card">
        <span class="preview-kpi-label">Sharpe 比率</span>
        <strong class="preview-kpi-value">
          {{ formatNumber(item.sharpe) }}
        </strong>
      </div>
      <div class="preview-kpi-card">
        <span class="preview-kpi-label">胜率</span>
        <strong class="preview-kpi-value">
          {{ formatPercent(item.win_rate) }}
        </strong>
      </div>
      <div class="preview-kpi-card">
        <span class="preview-kpi-label">交易笔数</span>
        <strong class="preview-kpi-value">
          {{ formatCount(item.trade_count) }}
        </strong>
      </div>
    </section>

    <!-- 净值走势图 -->
    <section class="preview-chart-section" aria-label="净值走势图">
      <div class="preview-chart-head">
        <span class="preview-section-title"> <TrendingUp :size="14" aria-hidden="true" />净值走势 </span>
        <span v-if="curveMetrics?.endDate" class="preview-chart-meta">
          {{ curveMetrics.startDate }} ~ {{ curveMetrics.endDate }}
        </span>
      </div>

      <div class="preview-chart-body">
        <div v-if="netValueLoading" class="preview-chart-loading">
          <RefreshCw :size="18" class="is-spinning" aria-hidden="true" />
          <span>加载净值中...</span>
        </div>
        <div v-else-if="netValueError" class="preview-chart-error" role="alert">
          <UserFacingMessage :message="netValueError" />
          <button type="button" @click="loadNetValue(item.name)">重新加载净值</button>
        </div>
        <div v-else-if="!curveMetrics" class="preview-chart-empty">
          <span>暂无可用净值数据</span>
        </div>
        <div v-else class="preview-svg-wrap">
          <svg viewBox="0 0 320 120" class="preview-svg-chart" role="img" :aria-label="`${title}净值走势`">
            <polygon :points="curveMetrics.area" fill="var(--ui-chart-area)" />
            <polyline
              :points="curveMetrics.polyline"
              fill="none"
              stroke="var(--ui-chart-line)"
              stroke-width="2"
              stroke-linejoin="round"
              stroke-linecap="round"
            />
          </svg>
          <div class="preview-svg-axis-labels">
            <span>{{ curveMetrics.min }}</span>
            <span>{{ curveMetrics.max }}</span>
          </div>
        </div>
      </div>
    </section>

    <!-- 策略信息与规则 -->
    <section class="preview-details-section" aria-label="策略信息">
      <p v-if="definitionLoading" class="preview-definition-state" aria-live="polite">正在载入策略规则…</p>
      <div v-else-if="definitionError" class="preview-chart-error" role="alert">
        <UserFacingMessage :message="definitionError" /><button type="button" @click="loadDefinition">
          重新加载规则
        </button>
      </div>
      <div class="preview-detail-row">
        <span class="preview-detail-label">策略描述</span>
        <p class="preview-detail-text">{{ summary }}</p>
      </div>
      <div v-if="evalWindowText" class="preview-detail-row">
        <span class="preview-detail-label">评估区间</span>
        <span class="preview-detail-text">{{ evalWindowText }}</span>
      </div>
      <div v-if="buyLogic" class="preview-detail-row">
        <span class="preview-detail-label">买入逻辑</span>
        <p class="preview-detail-text mono">{{ buyLogic }}</p>
      </div>
      <div v-if="sellLogic" class="preview-detail-row">
        <span class="preview-detail-label">卖出逻辑</span>
        <p class="preview-detail-text mono">{{ sellLogic }}</p>
      </div>
    </section>

    <!-- 快捷键指南小贴士 -->
    <footer v-if="!embedded" class="preview-panel-footer">
      <span class="preview-shortcut-hint">
        <kbd>J</kbd>/<kbd>K</kbd> 切换 · <kbd>Space</kbd> 对比 · <kbd>Enter</kbd> 详情 · <kbd>Esc</kbd> 关闭
      </span>
    </footer>
  </aside>
</template>
