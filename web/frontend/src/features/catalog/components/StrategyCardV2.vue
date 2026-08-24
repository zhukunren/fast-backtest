<script setup lang="ts">
import { ArrowUpRight, ChevronDown, ChevronUp, Play } from '@lucide/vue'
import { computed, ref } from 'vue'
import type { StrategyLibraryItem } from '../../../types/library'
import { catalogItemState, formatEvaluationWindow } from '../catalogModel'

const props = defineProps<{
  item: StrategyLibraryItem
  displayRank: number
  running: boolean
  runDisabled: boolean
  selectedForCompare: boolean
  compareDisabled: boolean
  detailHref: string
}>()

const emit = defineEmits<{
  run: [name: string]
  toggleCompare: [name: string]
  openDetail: [name: string]
}>()

const expanded = ref(false)

const title = computed(() => props.item.title || props.item.name)
const description = computed(() => props.item.summary || '未提供策略描述')
const itemState = computed(() => catalogItemState(props.item))
const hasUsableResult = computed(() => props.running || itemState.value === 'ready')
const positive = computed(() => hasUsableResult.value && typeof props.item.cum_return === 'number' && props.item.cum_return >= 0)

const statusLabel = computed(() => {
  if (props.running) return '回测中'
  const label = String(props.item.status_label || '').trim()
  if (itemState.value === 'stale') return label && label !== '已完成' ? label : '缓存不可用'
  if (itemState.value === 'failed') return label && label !== '已完成' ? label : '回测失败'
  if (itemState.value === 'ready') return label && label !== '待回测' ? label : '已完成'
  return label || '待回测'
})

const statusClass = computed(() => {
  if (props.running) return 'status-running'
  if (itemState.value === 'ready') return 'status-ready'
  if (itemState.value === 'stale') return 'status-stale'
  if (itemState.value === 'failed') return 'status-failed'
  return 'status-idle'
})

const sparkline = computed(() => {
  if (!hasUsableResult.value) return null
  const values = (Array.isArray(props.item.sparkline) ? props.item.sparkline : [])
    .map(Number)
    .filter(Number.isFinite)
  if (values.length < 2) return null

  const min = Math.min(...values, 1)
  const max = Math.max(...values, 1)
  const range = max - min || 1
  const coordinates = values.map((value, index) => ({
    x: (index / (values.length - 1)) * 100,
    y: 100 - ((value - min) / range) * 80,
  }))
  const points = coordinates.map(point => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ')
  const areaPoints = `0,100 ${points} 100,100`
  return { points, areaPoints }
})

function formatPercent(value?: number | null, showSign = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  const sign = showSign && value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}%`
}

function formatDrawdown(value?: number | null): string {
  return typeof value === 'number' && Number.isFinite(value) ? `-${(Math.abs(value) * 100).toFixed(2)}%` : '-'
}

function formatCount(value?: number | null): string {
  return typeof value === 'number' && Number.isFinite(value) ? Math.round(value).toLocaleString('zh-CN') : '-'
}

const cumulativeReturnText = computed(() => hasUsableResult.value ? formatPercent(props.item.cum_return, true) : '-')
const maxDrawdownText = computed(() => hasUsableResult.value ? formatDrawdown(props.item.max_drawdown) : '-')
const annualReturnText = computed(() => hasUsableResult.value ? formatPercent(props.item.ann_return, true) : '-')
const sharpeText = computed(() => {
  const val = props.item.sharpe
  return typeof val === 'number' && Number.isFinite(val) ? val.toFixed(2) : '-'
})
const winRateText = computed(() => hasUsableResult.value ? formatPercent(props.item.win_rate) : '-')
const tradeCountText = computed(() => hasUsableResult.value ? formatCount(props.item.trade_count) : '-')
</script>

<template>
  <article class="strategy-card-v2" :class="{ 'is-expanded': expanded, 'is-selected': selectedForCompare }">
    <!-- L1: 核心身份 -->
    <header class="card-header">
      <div class="card-identity">
        <div class="card-rank" :title="`排序第 ${displayRank} 名`">{{ String(displayRank).padStart(2, '0') }}</div>
        <div class="card-title-block">
          <h3 class="card-title">
            <a :href="detailHref" @click="emit('openDetail', item.name)">{{ title }}</a>
          </h3>
          <div class="card-meta-line">
            <span class="card-status" :class="statusClass">
              <span class="status-indicator" aria-hidden="true"></span>
              {{ statusLabel }}
            </span>
            <code class="card-code">{{ item.name }}</code>
          </div>
        </div>
      </div>
      <label
        class="card-compare-checkbox"
        :class="{ 'is-checked': selectedForCompare }"
        :title="selectedForCompare ? '取消对比' : '加入对比'"
      >
        <input
          type="checkbox"
          :checked="selectedForCompare"
          :disabled="compareDisabled && !selectedForCompare"
          @change="emit('toggleCompare', item.name)"
        />
        <span>对比</span>
      </label>
    </header>

    <!-- L2: 关键指标（视觉突出） -->
    <div class="card-primary-metrics">
      <div class="primary-metric-grid">
        <div class="primary-metric">
          <span class="metric-label">累计收益</span>
          <strong class="metric-value" :class="positive ? 'value-positive' : 'value-negative'">
            {{ cumulativeReturnText }}
          </strong>
        </div>
        <div class="primary-metric">
          <span class="metric-label">最大回撤</span>
          <strong class="metric-value value-negative">{{ maxDrawdownText }}</strong>
        </div>
      </div>

      <!-- 迷你净值走势 -->
      <div class="card-sparkline">
        <span v-if="!sparkline" class="sparkline-empty">暂无净值数据</span>
        <svg v-else viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="净值走势">
          <defs>
            <linearGradient :id="`gradient-${item.name}`" x1="0%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" :stop-color="positive ? '#16815b' : '#c43d35'" stop-opacity="0.2" />
              <stop offset="100%" :stop-color="positive ? '#16815b' : '#c43d35'" stop-opacity="0.02" />
            </linearGradient>
          </defs>
          <polygon :points="sparkline.areaPoints" :fill="`url(#gradient-${item.name})`" />
          <polyline
            :points="sparkline.points"
            fill="none"
            :stroke="positive ? '#16815b' : '#c43d35'"
            stroke-width="2"
            vector-effect="non-scaling-stroke"
          />
        </svg>
      </div>
    </div>

    <!-- L3: 辅助信息（可展开/收起） -->
    <div class="card-secondary-section">
      <button
        class="card-expand-trigger"
        type="button"
        @click="expanded = !expanded"
        :aria-expanded="expanded"
        aria-controls="secondary-details"
      >
        <span>{{ expanded ? '收起详情' : '展开更多指标' }}</span>
        <ChevronDown v-if="!expanded" :size="14" aria-hidden="true" />
        <ChevronUp v-else :size="14" aria-hidden="true" />
      </button>

      <div v-if="expanded" id="secondary-details" class="card-secondary-content">
        <div class="secondary-metric-grid">
          <div class="secondary-metric">
            <span>年化收益</span>
            <strong>{{ annualReturnText }}</strong>
          </div>
          <div class="secondary-metric">
            <span>Sharpe</span>
            <strong>{{ sharpeText }}</strong>
          </div>
          <div class="secondary-metric">
            <span>胜率</span>
            <strong>{{ winRateText }}</strong>
          </div>
          <div class="secondary-metric">
            <span>交易数</span>
            <strong>{{ tradeCountText }}</strong>
          </div>
        </div>
        <p v-if="description" class="card-description">{{ description }}</p>
        <div v-if="formatEvaluationWindow(item)" class="card-evaluation-note">
          评估区间: {{ formatEvaluationWindow(item) }}
        </div>
      </div>
    </div>

    <!-- 操作区 -->
    <footer class="card-actions">
      <button
        class="action-btn action-run"
        type="button"
        :disabled="runDisabled"
        @click="emit('run', item.name)"
      >
        <Play :size="13" fill="currentColor" aria-hidden="true" />
        {{ running ? '运行中...' : '回测' }}
      </button>
      <a class="action-btn action-detail" :href="detailHref" @click="emit('openDetail', item.name)">
        详情 <ArrowUpRight :size="13" aria-hidden="true" />
      </a>
    </footer>
  </article>
</template>

<style scoped>
.strategy-card-v2 {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px;
  border: 1.5px solid var(--ui-border);
  border-radius: 12px;
  background: var(--ui-surface);
  box-shadow: 0 2px 8px rgba(17, 24, 39, 0.04);
  transition: all 0.2s ease;
}

.strategy-card-v2:hover {
  border-color: var(--ui-border-strong);
  box-shadow: 0 4px 16px rgba(17, 24, 39, 0.08);
  transform: translateY(-2px);
}

.strategy-card-v2.is-selected {
  border-color: var(--ui-primary);
  box-shadow: 0 4px 16px rgba(23, 105, 219, 0.16);
}

/* L1: 核心身份 */
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.card-identity {
  display: flex;
  gap: 12px;
  flex: 1;
  min-width: 0;
}

.card-rank {
  flex-shrink: 0;
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 8px;
  background: linear-gradient(135deg, var(--ui-primary-soft), var(--ui-surface-subtle));
  color: var(--ui-primary);
  font-size: 15px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.card-title-block {
  flex: 1;
  min-width: 0;
}

.card-title {
  margin: 0 0 6px;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--ui-text);
}

.card-title a {
  color: inherit;
  text-decoration: none;
}

.card-title a:hover {
  color: var(--ui-primary);
}

.card-meta-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.card-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.status-indicator {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.card-status.status-ready {
  background: var(--ui-success-soft);
  color: var(--ui-success);
}

.card-status.status-ready .status-indicator {
  background: var(--ui-success);
}

.card-status.status-running {
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
}

.card-status.status-running .status-indicator {
  background: var(--ui-primary);
  animation: pulse 1.5s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}

.card-status.status-failed {
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}

.card-status.status-failed .status-indicator {
  background: var(--ui-danger);
}

.card-status.status-stale,
.card-status.status-idle {
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
}

.card-status.status-stale .status-indicator,
.card-status.status-idle .status-indicator {
  background: var(--ui-text-faint);
}

.card-code {
  font-size: 11px;
  color: var(--ui-text-faint);
  font-family: var(--ui-font-mono);
}

.card-compare-checkbox {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 6px 10px;
  border: 1px solid var(--ui-border);
  border-radius: 6px;
  background: var(--ui-surface);
  cursor: pointer;
  transition: all 0.2s ease;
  font-size: 12px;
  font-weight: 600;
  color: var(--ui-text-muted);
}

.card-compare-checkbox:hover {
  border-color: var(--ui-primary-border);
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
}

.card-compare-checkbox.is-checked {
  border-color: var(--ui-primary);
  background: var(--ui-primary);
  color: white;
}

.card-compare-checkbox input {
  position: absolute;
  opacity: 0;
  pointer-events: none;
}

/* L2: 关键指标 */
.card-primary-metrics {
  display: grid;
  gap: 12px;
}

.primary-metric-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}

.primary-metric {
  padding: 14px;
  border-radius: 8px;
  background: var(--ui-surface-subtle);
  border: 1px solid var(--ui-border-subtle);
}

.metric-label {
  display: block;
  margin-bottom: 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--ui-text-faint);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.metric-value {
  display: block;
  font-size: 24px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.metric-value.value-positive {
  color: var(--ui-market-down);
}

.metric-value.value-negative {
  color: var(--ui-market-up);
}

/* 迷你净值走势 */
.card-sparkline {
  height: 60px;
  border-radius: 8px;
  background: var(--ui-surface-subtle);
  border: 1px solid var(--ui-border-subtle);
  overflow: hidden;
}

.sparkline-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  font-size: 12px;
  color: var(--ui-text-faint);
}

.card-sparkline svg {
  width: 100%;
  height: 100%;
  display: block;
}

/* L3: 辅助信息 */
.card-secondary-section {
  padding-top: 12px;
  border-top: 1px solid var(--ui-border-subtle);
}

.card-expand-trigger {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
  padding: 8px;
  border: none;
  border-radius: 6px;
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.card-expand-trigger:hover {
  background: var(--ui-surface-hover);
  color: var(--ui-primary);
}

.card-secondary-content {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--ui-border-subtle);
}

.secondary-metric-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
  margin-bottom: 12px;
}

.secondary-metric {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--ui-surface-subtle);
  font-size: 12px;
}

.secondary-metric span {
  color: var(--ui-text-faint);
  font-weight: 500;
}

.secondary-metric strong {
  color: var(--ui-text);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.card-description {
  margin: 0 0 10px;
  padding: 10px;
  border-radius: 6px;
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
  font-size: 13px;
  line-height: 1.5;
}

.card-evaluation-note {
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
  font-size: 11px;
  font-weight: 600;
}

/* 操作区 */
.card-actions {
  display: flex;
  gap: 8px;
  margin-top: auto;
}

.action-btn {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 16px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  transition: all 0.2s ease;
  cursor: pointer;
}

.action-run {
  border: 1px solid var(--ui-primary);
  background: var(--ui-primary);
  color: white;
}

.action-run:hover:not(:disabled) {
  background: var(--ui-primary-hover);
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(23, 105, 219, 0.24);
}

.action-run:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.action-detail {
  border: 1px solid var(--ui-border-strong);
  background: var(--ui-surface);
  color: var(--ui-text);
}

.action-detail:hover {
  border-color: var(--ui-primary);
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
  transform: translateY(-1px);
}

@media (max-width: 720px) {
  .card-header {
    flex-direction: column;
  }

  .card-compare-checkbox {
    align-self: flex-start;
  }

  .primary-metric-grid,
  .secondary-metric-grid {
    grid-template-columns: 1fr;
  }
}
</style>
