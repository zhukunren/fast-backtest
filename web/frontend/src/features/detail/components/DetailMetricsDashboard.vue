<script setup lang="ts">
import { computed } from 'vue'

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

function percent(value: number | null, signed = false): string {
  if (value === null || !Number.isFinite(value)) return '-'
  return (signed && value > 0 ? '+' : '') + (value * 100).toFixed(2) + '%'
}

function number(value: number | null): string {
  return value !== null && Number.isFinite(value) ? value.toFixed(2) : '-'
}

function tone(value: number | null): string {
  return value === null || !Number.isFinite(value) || value === 0 ? '' : value > 0 ? 'is-up' : 'is-down'
}

const metrics = computed(() => [
  { key: 'cum_return', label: '累计收益', value: percent(props.cumulativeReturn, true), tone: tone(props.cumulativeReturn) },
  { key: 'ann_return', label: '年化收益', value: percent(props.annualReturn, true), tone: tone(props.annualReturn) },
  { key: 'max_drawdown', label: '最大回撤', value: percent(props.maxDrawdown === null ? null : -Math.abs(props.maxDrawdown)), tone: tone(props.maxDrawdown === null ? null : -Math.abs(props.maxDrawdown)) },
  { key: 'sharpe', label: 'Sharpe', value: number(props.sharpe), tone: '' },
  { key: 'calmar', label: 'Calmar', value: number(props.calmar), tone: '' },
  { key: 'win_rate', label: '交易胜率', value: percent(props.winRate), tone: '' },
  { key: 'trade_count', label: '交易次数', value: props.tradeCount !== null && Number.isFinite(props.tradeCount) ? Math.round(props.tradeCount).toLocaleString('zh-CN') : '-', tone: '' },
  { key: 'volatility', label: '年化波动', value: percent(props.volatility), tone: '' },
])
</script>

<template>
  <section class="metrics-dashboard" aria-label="核心指标仪表板" :aria-busy="loading || undefined">
    <dl class="dashboard-metrics">
      <div v-for="metric in metrics.slice(0, 6)" :key="metric.key" class="dashboard-metric" :data-metric="metric.key">
        <dt>{{ metric.label }}</dt>
        <dd :class="metric.tone" :title="loading ? undefined : metric.value">{{ loading ? '-' : metric.value }}</dd>
      </div>
    </dl>
    <dl class="dashboard-secondary"><div v-for="metric in metrics.slice(6)" :key="metric.key" class="dashboard-metric" :data-metric="metric.key"><dt>{{ metric.label }}</dt><dd>{{ loading ? '-' : metric.value }}</dd></div></dl>
  </section>
</template>

<style scoped>
.metrics-dashboard {
  border-block: 1px solid var(--ui-border);
  background: var(--ui-surface);
  letter-spacing: 0;
}
.dashboard-metrics {
  display: grid;
  grid-template-columns: repeat(8, minmax(0, 1fr));
  margin: 0;
}
.dashboard-metric {
  min-width: 0;
  padding: 18px 14px;
}
.dashboard-metric + .dashboard-metric { border-left: 1px solid var(--ui-border-subtle); }
dt { color: var(--ui-text-muted); font-size: 12px; }
dd {
  margin: 7px 0 0;
  color: var(--ui-text);
  font-family: var(--ui-font-mono);
  font-size: 20px;
  font-weight: 650;
  line-height: 1.3;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
dd.is-up { color: var(--ui-market-up); }
dd.is-down { color: var(--ui-market-down); }
@media (max-width: 1380px) {
  .dashboard-metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .dashboard-metric { padding: 12px 14px; }
  .dashboard-metric:nth-child(5) { border-left: 0; }
  .dashboard-metric:nth-child(n + 5) { border-top: 1px solid var(--ui-border-subtle); }
  dd { font-size: 19px; }
}
@media (max-width: 600px) {
  .dashboard-metric { padding: 12px 9px; }
  dt { font-size: 11px; }
  dd { font-size: 15px; }
}
</style>
