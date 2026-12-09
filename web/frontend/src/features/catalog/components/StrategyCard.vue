<script setup lang="ts">
import FavoriteStrategyButton from '../../../components/FavoriteStrategyButton.vue'
import { ArrowUpRight, Play } from '@lucide/vue'
import { computed, ref } from 'vue'
import type { StrategyLibraryItem } from '../../../types/library'
import { catalogItemState, formatEvaluationWindow } from '../catalogModel'

const props = withDefaults(
  defineProps<{
    item: StrategyLibraryItem
    displayRank: number
    running: boolean
    runDisabled: boolean
    showCompare?: boolean
    selectedForCompare: boolean
    compareDisabled: boolean
    detailHref: string
    activeForPreview?: boolean
  }>(),
  {
    showCompare: true,
    activeForPreview: false,
  },
)

const emit = defineEmits<{
  run: [name: string]
  toggleCompare: [name: string]
  openDetail: [name: string]
  selectPreview: [name: string]
}>()

const title = computed(() => props.item.title || props.item.name)
const mobileMetricsOpen = ref(false)
const metricId = (key: string) => `record-${encodeURIComponent(props.item.name)}-${key}`
const secondaryMetricIds = computed(() => ['curve', 'sharpe', 'win', 'trades', 'meta'].map(metricId).join(' '))
const description = computed(() => props.item.summary || '未提供 LLM 策略描述')
const itemState = computed(() => catalogItemState(props.item))
const hasUsableResult = computed(() => props.running || itemState.value === 'ready')
const positive = computed(
  () => hasUsableResult.value && typeof props.item.cum_return === 'number' && props.item.cum_return >= 0,
)
const rankLabel = computed(() => `当前排序第 ${props.displayRank} 名`)
const latestAttemptFailed = computed(() => {
  const status = String(props.item.latest_attempt_status || '')
    .trim()
    .toLowerCase()
  return status === 'failed' || status === 'config_failed' || status === 'error' || status.includes('failed')
})
const latestAttemptTitle = computed(() => {
  if (!latestAttemptFailed.value) return ''
  const reason = String(props.item.latest_attempt_error || '')
    .replace(/\s+/g, ' ')
    .trim()
  return reason ? `最近一次回测失败：${reason}` : '最近一次回测失败。'
})
const statusLabel = computed(() => {
  if (props.running) return '回测中'
  const label = String(props.item.status_label || '').trim()
  if (itemState.value === 'stale') return label && label !== '已完成' ? label : '缓存不可用'
  if (itemState.value === 'failed') return label && label !== '已完成' ? label : '回测失败'
  if (itemState.value === 'ready') return label && label !== '待回测' ? label : '已完成'
  if (label) return label
  return '待回测'
})
const statusTitle = computed(() => {
  const itemError = String(props.item.error || '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!props.running && itemState.value === 'failed' && itemError) {
    return `${statusLabel.value}：${itemError}`
  }
  const windowText = formatEvaluationWindow(props.item)
  const currentResult = windowText ? `${statusLabel.value} · 评估区间 ${windowText}` : statusLabel.value
  return latestAttemptTitle.value ? `${currentResult}；${latestAttemptTitle.value}` : currentResult
})
const statusClass = computed(() => {
  if (props.running) return 'is-running'
  if (itemState.value === 'ready') return 'is-ready'
  if (itemState.value === 'stale') return 'is-stale'
  if (itemState.value === 'failed') return 'is-failed'
  return 'is-idle'
})
const tags = computed(() =>
  [props.item.style_label, props.item.portfolio_label]
    .map((value) => String(value || '').trim())
    .filter((value, index, values) => value && values.indexOf(value) === index)
    .slice(0, 3),
)
const sparkline = computed(() => {
  if (!hasUsableResult.value) return null
  const values = (Array.isArray(props.item.sparkline) ? props.item.sparkline : []).map(Number).filter(Number.isFinite)
  if (values.length < 2) return null

  const min = Math.min(...values, 1)
  const max = Math.max(...values, 1)
  const range = max - min || 1
  const coordinates = values.map((value, index) => ({
    x: (index / (values.length - 1)) * 100,
    y: 31 - ((value - min) / range) * 26,
  }))
  const points = coordinates.map((point) => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ')
  const areaPoints = `0,34 ${points} 100,34`
  const baselineY = 31 - ((1 - min) / range) * 26
  const lastPoint = coordinates.at(-1)
  return {
    points,
    areaPoints,
    baselineY: baselineY.toFixed(2),
    lastX: lastPoint?.x.toFixed(2) || '100',
    lastY: lastPoint?.y.toFixed(2) || '31',
  }
})

function formatPercent(value?: number | null, showSign = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  const sign = showSign && value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}%`
}

function formatDrawdown(value?: number | null): string {
  return typeof value === 'number' && Number.isFinite(value) ? `-${(Math.abs(value) * 100).toFixed(2)}%` : '-'
}

function formatDate(value?: string | null): string {
  const text = String(value || '').trim()
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return text ? text.replace('T', ' ').slice(0, 10) : '尚未回测'
}

function formatCount(value?: number | null): string {
  return typeof value === 'number' && Number.isFinite(value) ? Math.round(value).toLocaleString('zh-CN') : '-'
}

function requestBacktest() {
  emit('run', props.item.name)
}

function requestCompare() {
  emit('toggleCompare', props.item.name)
}

function recordDetailNavigation() {
  emit('openDetail', props.item.name)
}

function handleRecordClick(event: MouseEvent) {
  const target = event.target as HTMLElement | null
  if (!target) return
  if (target.closest('a, button, input, label')) return
  emit('selectPreview', props.item.name)
}

const cumulativeReturnText = computed(() => (hasUsableResult.value ? formatPercent(props.item.cum_return, true) : '-'))
const annualReturnText = computed(() => (hasUsableResult.value ? formatPercent(props.item.ann_return, true) : '-'))
const sharpeText = computed(() =>
  hasUsableResult.value && typeof props.item.sharpe === 'number' && Number.isFinite(props.item.sharpe)
    ? props.item.sharpe.toFixed(2)
    : '-',
)
const maxDrawdownText = computed(() => (hasUsableResult.value ? formatDrawdown(props.item.max_drawdown) : '-'))
const winRateText = computed(() => (hasUsableResult.value ? formatPercent(props.item.win_rate) : '-'))
const tradeCountText = computed(() => (hasUsableResult.value ? formatCount(props.item.trade_count) : '-'))
</script>

<template>
  <article
    class="strategy-record"
    role="row"
    :class="{
      'is-active': running,
      'is-selected': selectedForCompare,
      'is-preview-active': activeForPreview,
    }"
    tabindex="0"
    :data-mobile-metrics-open="mobileMetricsOpen"
    @click="handleRecordClick"
  >
    <div class="record-primary" role="cell">
      <label
        v-if="showCompare"
        class="record-compare-option"
        :class="{ 'is-selected': selectedForCompare }"
        :title="selectedForCompare ? `取消对比 ${title}` : `加入对比 ${title}`"
      >
        <input
          type="checkbox"
          :checked="selectedForCompare"
          :disabled="compareDisabled && !selectedForCompare"
          :aria-label="selectedForCompare ? `取消对比 ${title}` : `加入对比 ${title}`"
          @change="requestCompare"
        />
      </label>
      <div class="record-rank" role="note" :title="rankLabel" :aria-label="rankLabel">
        {{ String(displayRank).padStart(2, '0') }}
      </div>
      <div class="record-identity">
        <div class="record-title-line">
          <FavoriteStrategyButton :name="item.name" :title="item.title || item.name" />
          <a :href="detailHref" :title="title" @click="recordDetailNavigation">{{ title }}</a>
          <span class="library-status" :class="statusClass" :title="statusTitle">
            <span class="status-dot" aria-hidden="true"></span>
            {{ statusLabel }}
          </span>
          <span v-if="latestAttemptFailed && !running" class="record-attempt-warning" :title="latestAttemptTitle">
            最近运行失败
          </span>
        </div>
        <p :title="description">{{ description }}</p>
        <div class="record-tags" aria-label="策略属性">
          <code :title="item.name">{{ item.name }}</code>
          <span v-for="tag in tags" :key="tag">{{ tag }}</span>
        </div>
      </div>
    </div>

    <div :id="metricId('curve')" class="record-curve" role="cell">
      <span class="record-label">净值走势</span>
      <span v-if="!sparkline" class="sparkline-empty">暂无净值</span>
      <svg v-else viewBox="0 0 100 36" preserveAspectRatio="none" role="img" :aria-label="`${title}净值走势`">
        <line x1="0" :y1="sparkline.baselineY" x2="100" :y2="sparkline.baselineY" />
        <polygon :points="sparkline.areaPoints" :class="positive ? 'is-positive' : 'is-negative'" />
        <polyline :points="sparkline.points" :class="positive ? 'is-positive' : 'is-negative'" />
        <circle :cx="sparkline.lastX" :cy="sparkline.lastY" r="1.8" :class="positive ? 'is-positive' : 'is-negative'" />
      </svg>
    </div>

    <div class="record-metric record-return" role="cell">
      <span class="record-label">累计收益</span>
      <strong
        :class="cumulativeReturnText === '-' ? '' : positive ? 'metric-positive' : 'metric-negative'"
        :title="cumulativeReturnText"
      >
        {{ cumulativeReturnText }}
      </strong>
    </div>

    <div class="record-metric record-annual" role="cell">
      <span class="record-label">年化收益</span>
      <strong
        :class="annualReturnText === '-' ? '' : (item.ann_return ?? 0) >= 0 ? 'metric-positive' : 'metric-negative'"
        :title="annualReturnText"
        >{{ annualReturnText }}</strong
      >
    </div>

    <div class="record-metric record-drawdown" role="cell">
      <span class="record-label">最大回撤</span>
      <strong :class="maxDrawdownText === '-' ? '' : 'metric-negative'" :title="maxDrawdownText">{{
        maxDrawdownText
      }}</strong>
    </div>

    <div :id="metricId('sharpe')" class="record-metric record-sharpe" role="cell">
      <span class="record-label">Sharpe</span>
      <strong :title="sharpeText">{{ sharpeText }}</strong>
    </div>

    <div :id="metricId('win')" class="record-metric record-win" role="cell">
      <span class="record-label">胜率</span>
      <strong :title="winRateText">{{ winRateText }}</strong>
    </div>

    <div :id="metricId('trades')" class="record-metric record-trades" role="cell">
      <span class="record-label">交易数</span>
      <strong :title="tradeCountText">{{ tradeCountText }}</strong>
    </div>

    <div :id="metricId('meta')" class="record-meta" role="cell">
      <span class="record-label">最近回测</span>
      <time>{{ formatDate(item.timestamp) }}</time>
      <small v-if="formatEvaluationWindow(item)" :title="formatEvaluationWindow(item)">{{
        formatEvaluationWindow(item)
      }}</small>
    </div>

    <div class="record-more-metrics" role="cell">
      <button
        type="button"
        :aria-expanded="mobileMetricsOpen"
        :aria-controls="secondaryMetricIds"
        @click="mobileMetricsOpen = !mobileMetricsOpen"
      >
        {{ mobileMetricsOpen ? '收起指标' : '更多指标' }}
      </button>
    </div>
    <div class="record-actions" role="cell">
      <button
        class="library-run-button"
        type="button"
        :disabled="runDisabled"
        :aria-label="`回测 ${title}`"
        :title="running ? `正在回测 ${title}` : `回测 ${title}`"
        @click="requestBacktest"
      >
        <Play :size="12" fill="currentColor" aria-hidden="true" />
        <span class="mobile-command-label">{{ running ? '运行中' : '回测' }}</span>
      </button>
      <a
        class="library-result-link"
        :href="detailHref"
        :title="`查看 ${title} 详情`"
        :aria-label="`查看 ${title} 详情`"
        @click="recordDetailNavigation"
      >
        <ArrowUpRight :size="16" aria-hidden="true" /><span class="mobile-command-label">查看详情</span>
      </a>
    </div>
  </article>
</template>
