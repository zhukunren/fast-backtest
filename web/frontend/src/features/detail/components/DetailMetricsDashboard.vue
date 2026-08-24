<script setup lang="ts">
import { TrendingUp, TrendingDown, Activity, Shield, Target, BarChart3 } from '@lucide/vue'
import { computed } from 'vue'

interface MetricItem {
  key: string
  label: string
  value: string
  tone: 'positive' | 'negative' | 'neutral'
  icon?: any
  isPrimary?: boolean
}

const props = defineProps<{
  cumulativeReturn: number | null
  annualReturn: number | null
  maxDrawdown: number | null
  sharpe: number | null
  calmar: number | null
  winRate: number | null
  tradeCount: number | null
  volatility: number | null
  loading?: boolean
}>()

const primaryMetrics = computed<MetricItem[]>(() => [
  {
    key: 'cum_return',
    label: '累计收益',
    value: formatPercent(props.cumulativeReturn, true),
    tone: determineTone(props.cumulativeReturn),
    icon: props.cumulativeReturn && props.cumulativeReturn >= 0 ? TrendingUp : TrendingDown,
    isPrimary: true,
  },
  {
    key: 'max_drawdown',
    label: '最大回撤',
    value: formatDrawdown(props.maxDrawdown),
    tone: 'negative',
    icon: TrendingDown,
    isPrimary: true,
  },
  {
    key: 'sharpe',
    label: 'Sharpe 比率',
    value: formatNumber(props.sharpe, 2),
    tone: determineTone(props.sharpe, 1),
    icon: Activity,
    isPrimary: true,
  },
])

const secondaryMetrics = computed<MetricItem[]>(() => [
  {
    key: 'ann_return',
    label: '年化收益',
    value: formatPercent(props.annualReturn, true),
    tone: determineTone(props.annualReturn),
    icon: Target,
  },
  {
    key: 'win_rate',
    label: '交易胜率',
    value: formatPercent(props.winRate),
    tone: determineTone(props.winRate, 0.5),
    icon: Shield,
  },
  {
    key: 'trade_count',
    label: '交易次数',
    value: formatInteger(props.tradeCount),
    tone: 'neutral',
    icon: BarChart3,
  },
])

function formatPercent(value: number | null | undefined, showSign = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  const sign = showSign && value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}%`
}

function formatDrawdown(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  return `-${(Math.abs(value) * 100).toFixed(2)}%`
}

function formatNumber(value: number | null | undefined, decimals = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  return value.toFixed(decimals)
}

function formatInteger(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  return Math.round(value).toLocaleString('zh-CN')
}

function determineTone(value: number | null | undefined, threshold = 0): 'positive' | 'negative' | 'neutral' {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'neutral'
  if (value > threshold) return 'positive'
  if (value < threshold) return 'negative'
  return 'neutral'
}
</script>

<template>
  <section class="metrics-dashboard" aria-label="核心指标仪表板">
    <header class="dashboard-header">
      <h2 class="dashboard-title">核心指标仪表板</h2>
      <p class="dashboard-subtitle">快速评估策略表现的关键数据</p>
    </header>

    <div v-if="loading" class="dashboard-loading">
      <div class="loading-spinner" aria-hidden="true"></div>
      <span>加载指标中...</span>
    </div>

    <div v-else class="dashboard-content">
      <!-- 主要指标 - 大卡片 -->
      <div class="primary-metrics">
        <article
          v-for="metric in primaryMetrics"
          :key="metric.key"
          class="metric-card metric-card-primary"
          :class="`metric-${metric.tone}`"
        >
          <div class="metric-header">
            <component :is="metric.icon" :size="20" class="metric-icon" aria-hidden="true" />
            <span class="metric-label">{{ metric.label }}</span>
          </div>
          <div class="metric-value-primary">{{ metric.value }}</div>
          <div class="metric-trend-indicator" :class="`trend-${metric.tone}`" aria-hidden="true">
            <span v-if="metric.tone === 'positive'">优秀</span>
            <span v-else-if="metric.tone === 'negative'">需关注</span>
            <span v-else>正常</span>
          </div>
        </article>
      </div>

      <!-- 次要指标 - 小卡片 -->
      <div class="secondary-metrics">
        <article
          v-for="metric in secondaryMetrics"
          :key="metric.key"
          class="metric-card metric-card-secondary"
        >
          <div class="metric-header-compact">
            <component :is="metric.icon" :size="16" class="metric-icon-small" aria-hidden="true" />
            <span class="metric-label-small">{{ metric.label }}</span>
          </div>
          <div class="metric-value-secondary" :class="`value-${metric.tone}`">{{ metric.value }}</div>
        </article>
      </div>

      <!-- 快速洞察 -->
      <aside class="dashboard-insights">
        <h3 class="insights-title">快速洞察</h3>
        <ul class="insights-list">
          <li v-if="cumulativeReturn !== null && cumulativeReturn > 0.3">
            <span class="insight-icon insight-positive">✓</span>
            累计收益超过 30%，表现优异
          </li>
          <li v-if="maxDrawdown !== null && Math.abs(maxDrawdown) < 0.15">
            <span class="insight-icon insight-positive">✓</span>
            最大回撤控制在 15% 以内，风险管理良好
          </li>
          <li v-if="sharpe !== null && sharpe > 1.5">
            <span class="insight-icon insight-positive">✓</span>
            Sharpe 比率大于 1.5，风险调整后收益出色
          </li>
          <li v-if="maxDrawdown !== null && Math.abs(maxDrawdown) > 0.25">
            <span class="insight-icon insight-warning">!</span>
            最大回撤超过 25%，需要关注风险控制
          </li>
          <li v-if="winRate !== null && winRate < 0.45">
            <span class="insight-icon insight-warning">!</span>
            胜率低于 45%，建议优化信号质量
          </li>
          <li v-if="tradeCount !== null && tradeCount < 20">
            <span class="insight-icon insight-info">i</span>
            交易次数较少，统计显著性需谨慎评估
          </li>
        </ul>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.metrics-dashboard {
  padding: 28px;
  border-radius: 16px;
  background: linear-gradient(135deg, var(--ui-surface) 0%, var(--ui-surface-subtle) 100%);
  border: 2px solid var(--ui-border);
  box-shadow: var(--ui-shadow-raised);
}

.dashboard-header {
  margin-bottom: 24px;
}

.dashboard-title {
  margin: 0 0 6px;
  font-size: 24px;
  font-weight: 800;
  color: var(--ui-text);
  letter-spacing: -0.02em;
}

.dashboard-subtitle {
  margin: 0;
  font-size: 14px;
  color: var(--ui-text-muted);
}

.dashboard-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 60px 20px;
  color: var(--ui-text-muted);
  font-size: 14px;
}

.loading-spinner {
  width: 32px;
  height: 32px;
  border: 3px solid var(--ui-border);
  border-top-color: var(--ui-primary);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.dashboard-content {
  display: grid;
  gap: 20px;
}

/* 主要指标 */
.primary-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}

.metric-card-primary {
  position: relative;
  padding: 24px;
  border-radius: 12px;
  background: var(--ui-surface);
  border: 2px solid var(--ui-border);
  box-shadow: 0 2px 8px rgba(17, 24, 39, 0.04);
  transition: all 0.2s ease;
}

.metric-card-primary:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(17, 24, 39, 0.12);
}

.metric-card-primary.metric-positive {
  border-color: var(--ui-success-border);
  background: linear-gradient(135deg, var(--ui-surface) 0%, var(--ui-success-soft) 100%);
}

.metric-card-primary.metric-negative {
  border-color: var(--ui-danger-border);
  background: linear-gradient(135deg, var(--ui-surface) 0%, var(--ui-danger-soft) 100%);
}

.metric-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}

.metric-icon {
  color: var(--ui-primary);
}

.metric-card-primary.metric-positive .metric-icon {
  color: var(--ui-success);
}

.metric-card-primary.metric-negative .metric-icon {
  color: var(--ui-danger);
}

.metric-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--ui-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.metric-value-primary {
  font-size: 36px;
  font-weight: 900;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  color: var(--ui-text);
  margin-bottom: 12px;
}

.metric-card-primary.metric-positive .metric-value-primary {
  color: var(--ui-market-down);
}

.metric-card-primary.metric-negative .metric-value-primary {
  color: var(--ui-market-up);
}

.metric-trend-indicator {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.trend-positive {
  background: var(--ui-success-soft);
  color: var(--ui-success);
}

.trend-negative {
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}

.trend-neutral {
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
}

/* 次要指标 */
.secondary-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.metric-card-secondary {
  padding: 16px;
  border-radius: 10px;
  background: var(--ui-surface);
  border: 1px solid var(--ui-border-subtle);
  transition: all 0.2s ease;
}

.metric-card-secondary:hover {
  border-color: var(--ui-border-strong);
  box-shadow: 0 4px 12px rgba(17, 24, 39, 0.06);
}

.metric-header-compact {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
}

.metric-icon-small {
  color: var(--ui-primary);
}

.metric-label-small {
  font-size: 12px;
  font-weight: 600;
  color: var(--ui-text-muted);
}

.metric-value-secondary {
  font-size: 20px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--ui-text);
}

.metric-value-secondary.value-positive {
  color: var(--ui-market-down);
}

.metric-value-secondary.value-negative {
  color: var(--ui-market-up);
}

/* 快速洞察 */
.dashboard-insights {
  padding: 20px;
  border-radius: 10px;
  background: var(--ui-primary-soft);
  border: 1px solid var(--ui-primary-border);
}

.insights-title {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 700;
  color: var(--ui-primary);
}

.insights-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 8px;
}

.insights-list li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--ui-text);
}

.insight-icon {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 700;
}

.insight-positive {
  background: var(--ui-success);
  color: white;
}

.insight-warning {
  background: var(--ui-warning);
  color: white;
}

.insight-info {
  background: var(--ui-primary);
  color: white;
}

@media (max-width: 1100px) {
  .primary-metrics,
  .secondary-metrics {
    grid-template-columns: repeat(2, 1fr);
  }
}

@media (max-width: 720px) {
  .metrics-dashboard {
    padding: 20px;
  }

  .dashboard-title {
    font-size: 20px;
  }

  .primary-metrics,
  .secondary-metrics {
    grid-template-columns: 1fr;
  }

  .metric-value-primary {
    font-size: 28px;
  }
}
</style>
