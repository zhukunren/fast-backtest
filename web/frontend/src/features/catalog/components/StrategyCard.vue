<script setup lang="ts">
import { computed } from 'vue'
import type { BacktestRunResult, BacktestWindow, StrategyLibraryItem } from '../../../types/library'

const props = defineProps<{
  item: StrategyLibraryItem
  selected: boolean
  running: boolean
  runDisabled: boolean
  windowValue: BacktestWindow
  latestRunResult: BacktestRunResult | null
}>()

const emit = defineEmits<{
  run: [name: string]
  toggleCompare: [name: string]
  updateWindow: [payload: { name: string; field: 'start_time' | 'end_time'; value: string }]
  openLogs: [name: string]
}>()

const title = computed(() => props.item.title || props.item.name)
const positive = computed(() => (props.item.cum_return ?? 0) >= 0)
const effectiveStatus = computed(() => {
  const runStatus = String(props.latestRunResult?.status || '').trim().toLowerCase()
  if (runStatus === 'failed' || runStatus === 'config_failed') return runStatus
  return String(props.item.status || '').trim().toLowerCase()
})

const isFailed = computed(() => effectiveStatus.value === 'failed' || effectiveStatus.value === 'config_failed')

const statusClass = computed(() => {
  const normalized = effectiveStatus.value
  if (normalized === 'completed' || normalized === 'cached') return 'status-completed'
  if (normalized === 'failed' || normalized === 'config_failed') return 'status-failed'
  if (normalized === 'no_signal') return 'status-no-signal'
  return 'status-idle'
})

const statusLabel = computed(() => {
  if (isFailed.value) return '回测失败'
  return props.item.status_label || '待回测'
})

const failureTitle = computed(() => (
  effectiveStatus.value === 'config_failed' ? '配置校验失败' : '回测执行失败'
))

const failureMessage = computed(() => {
  if (!isFailed.value) return ''
  const message = String(props.latestRunResult?.error || props.item.error || '').trim()
  return message || '未返回具体错误，请查看后端日志或重新运行该策略。'
})

const cacheWarningMessage = computed(() => {
  if (String(props.item.cache_status || '').toLowerCase() !== 'invalid') return ''
  const reason = String(props.item.cache_reason || '').trim()
  return reason ? `缓存已失效：${reason}` : '缓存已失效，请重新回测生成匹配当前配置的数据。'
})

const strategyTags = computed(() => {
  const raw = [
    props.item.family_label,
    props.item.style_label,
    props.item.portfolio_label,
    props.item.timeframe,
    props.item.holding_period,
    props.item.market,
  ]
  const tags: string[] = []
  const seen = new Set<string>()
  for (const value of raw) {
    const label = String(value || '').trim()
    const key = label.toLowerCase()
    if (!label || seen.has(key)) continue
    seen.add(key)
    tags.push(label)
    if (tags.length >= 4) break
  }
  if (typeof props.item.trade_count === 'number' && Number.isFinite(props.item.trade_count)) {
    tags.push(`交易 ${props.item.trade_count}`)
  }
  return tags.slice(0, 5)
})

const windowLabel = computed(() => {
  const start = props.windowValue.start_time
  const end = props.windowValue.end_time
  if (start && end) return `${start} ~ ${end}`
  if (start) return `${start} ~ 默认截止`
  if (end) return `默认起始 ~ ${end}`
  return '使用策略默认区间'
})

const sparklineValues = computed(() => {
  const raw = Array.isArray(props.item.sparkline) ? props.item.sparkline : []
  return raw
    .map(value => Number(value))
    .filter(value => Number.isFinite(value))
})

const sparklineViewBox = '0 0 100 36'

const sparklineState = computed(() => {
  const values = sparklineValues.value
  if (!values.length) {
    return null
  }

  const width = 100
  const height = 36
  const minValue = Math.min(...values)
  const maxValue = Math.max(...values, 1)
  const minBound = minValue >= 0.8 ? 0.8 : minValue
  const range = maxValue - minBound || 1
  const coords = values.map((value, index) => {
    const x = values.length === 1 ? width / 2 : (index / (values.length - 1)) * width
    const y = height - ((value - minBound) / range) * (height - 8) - 4
    return {
      x,
      y,
    }
  })
  const baselineY = height - ((1 - minBound) / range) * (height - 8) - 4
  const polylinePoints = coords.map(point => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ')
  const areaPoints = ['0,36', ...coords.map(point => `${point.x.toFixed(2)},${point.y.toFixed(2)}`), '100,36'].join(' ')

  return {
    baselineY: baselineY.toFixed(2),
    polylinePoints,
    areaPoints,
    areaColor: positive.value ? 'rgba(194,65,12,0.10)' : 'rgba(21,128,61,0.10)',
    lineColor: positive.value ? '#c2410c' : '#15803d',
  }
})

function formatPercent(value?: number | null): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `${(value * 100).toFixed(2)}%`
}

function formatDrawdown(value?: number | null): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `-${(Math.abs(value) * 100).toFixed(2)}%`
}

function formatTimestamp(value?: string | null): string {
  if (!value) return '尚无回测时间'
  return value.replace('T', ' ').slice(0, 19)
}

function formatCompactDate(value?: string | null): string {
  const text = String(value || '').trim()
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return text || '-'
}

function formatCacheWindow(): string {
  const start = formatCompactDate(props.item.cache_actual_start_time)
  const end = formatCompactDate(props.item.cache_actual_end_time)
  if (start === '-' && end === '-') return ''
  return `${start} ~ ${end}`
}

function onRun() {
  emit('run', props.item.name)
}

function onToggleCompare() {
  emit('toggleCompare', props.item.name)
}

function onOpenLogs() {
  emit('openLogs', props.item.name)
}

function onUpdateWindow(field: 'start_time' | 'end_time', value: string) {
  emit('updateWindow', {
    name: props.item.name,
    field,
    value,
  })
}
</script>

<template>
  <article class="strategy-card" :class="{ 'strategy-card-selected': selected, 'strategy-card-failed': isFailed }">
    <div class="strategy-card-head">
      <div class="strategy-card-title-wrap">
        <h2 class="strategy-title">{{ title }}</h2>
        <p class="strategy-code">{{ item.name }}</p>
      </div>
      <span class="status-pill" :class="statusClass">
        {{ statusLabel }}
      </span>
    </div>

    <div v-if="strategyTags.length" class="strategy-tag-row">
      <span v-for="tag in strategyTags" :key="tag" class="strategy-tag">{{ tag }}</span>
    </div>

    <div v-if="failureMessage" class="strategy-failure-alert" role="alert">
      <strong>{{ failureTitle }}</strong>
      <span>{{ failureMessage }}</span>
      <button class="failure-log-link" type="button" @click.stop="onOpenLogs">
        查看最近日志
      </button>
    </div>

    <div v-else-if="cacheWarningMessage" class="strategy-failure-alert strategy-cache-alert" role="alert">
      <strong>缓存状态</strong>
      <span>{{ cacheWarningMessage }}</span>
    </div>

    <div class="spark-wrap" aria-hidden="true">
      <div v-if="!sparklineState" class="spark-empty">暂无净值曲线</div>
      <svg v-else class="spark-svg" :viewBox="sparklineViewBox" preserveAspectRatio="none">
        <line
          x1="0"
          :y1="sparklineState.baselineY"
          x2="100"
          :y2="sparklineState.baselineY"
          stroke="rgba(132,148,168,0.32)"
          stroke-dasharray="2 3"
        />
        <polygon :points="sparklineState.areaPoints" :fill="sparklineState.areaColor" />
        <polyline
          :points="sparklineState.polylinePoints"
          fill="none"
          :stroke="sparklineState.lineColor"
          stroke-width="1.35"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
    </div>

    <div class="metric-list">
      <div class="metric-tile metric-tile-highlight">
        <span class="metric-tile-label">累计收益</span>
        <span
          class="metric-tile-value metric-tile-value-lg"
          :class="{ 'metric-up': (item.cum_return ?? 0) >= 0, 'metric-down': (item.cum_return ?? 0) < 0 }"
        >
          {{ formatPercent(item.cum_return) }}
        </span>
      </div>
      <div class="metric-tile">
        <span class="metric-tile-label">最大回撤</span>
        <span class="metric-tile-value">{{ formatDrawdown(item.max_drawdown) }}</span>
      </div>
      <div class="metric-tile">
        <span class="metric-tile-label">胜率</span>
        <span class="metric-tile-value">{{ formatPercent(item.win_rate) }}</span>
      </div>
    </div>

    <div class="backtest-card-panel">
      <div class="backtest-card-panel-head">
        <span class="backtest-card-panel-title">回测区间</span>
        <span class="backtest-card-panel-note">{{ windowLabel }}</span>
      </div>
      <div class="backtest-field-grid">
        <label class="backtest-field">
          <span class="backtest-field-label">起始</span>
          <input
            class="backtest-input"
            type="date"
            :value="windowValue.start_time"
            :disabled="runDisabled"
            @click.stop
            @input="onUpdateWindow('start_time', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="backtest-field">
          <span class="backtest-field-label">截止</span>
          <input
            class="backtest-input"
            type="date"
            :value="windowValue.end_time"
            :disabled="runDisabled"
            @click.stop
            @input="onUpdateWindow('end_time', ($event.target as HTMLInputElement).value)"
          />
        </label>
      </div>
    </div>

    <div class="strategy-action-row">
      <button class="primary-btn" type="button" :disabled="runDisabled" @click="onRun">
        {{ running ? '回测中...' : (effectiveStatus === 'idle' ? '开始回测' : '重新回测') }}
      </button>
      <button
        class="secondary-btn"
        :class="{ 'secondary-btn-active': selected }"
        type="button"
        :disabled="runDisabled"
        :aria-pressed="selected"
        @click="onToggleCompare"
      >
        {{ selected ? '已加入对比' : '加入对比' }}
      </button>
    </div>

    <div class="strategy-foot">
      <span>{{ formatTimestamp(item.timestamp) }}</span>
      <span v-if="formatCacheWindow()">实际区间 {{ formatCacheWindow() }}</span>
      <a class="card-link" :href="`/strategy/${encodeURIComponent(item.name)}`">查看详情 →</a>
    </div>
  </article>
</template>
