<script setup lang="ts">
import { computed } from 'vue'
import { Gauge } from '@lucide/vue'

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
  {
    key: 'cum_return',
    label: '累计收益',
    value: percent(props.cumulativeReturn, true),
    tone: tone(props.cumulativeReturn),
  },
  { key: 'ann_return', label: '年化收益', value: percent(props.annualReturn, true), tone: tone(props.annualReturn) },
  {
    key: 'max_drawdown',
    label: '最大回撤',
    value: percent(props.maxDrawdown === null ? null : -Math.abs(props.maxDrawdown)),
    tone: tone(props.maxDrawdown === null ? null : -Math.abs(props.maxDrawdown)),
  },
  { key: 'sharpe', label: 'Sharpe', value: number(props.sharpe), tone: '' },
  { key: 'calmar', label: 'Calmar', value: number(props.calmar), tone: '' },
  { key: 'win_rate', label: '交易胜率', value: percent(props.winRate), tone: '' },
  {
    key: 'trade_count',
    label: '交易次数',
    value:
      props.tradeCount !== null && Number.isFinite(props.tradeCount)
        ? Math.round(props.tradeCount).toLocaleString('zh-CN')
        : '-',
    tone: '',
  },
  { key: 'volatility', label: '年化波动', value: percent(props.volatility), tone: '' },
])
const explanations: Record<string, string> = {
  cum_return: '整个回测期间的总收益',
  ann_return: '按每年 250 个交易日折算，使用初始净值 1、期末净值与实际净值点数',
  max_drawdown: '净值从历史高点到随后低点的最大跌幅',
  sharpe: '夏普比率：衡量每单位波动对应的超额收益',
  calmar: '卡玛比率：衡量年化收益相对于最大回撤的水平',
  win_rate: '盈利交易占比，需结合单笔盈亏一起看',
  trade_count: '回测统计的交易次数',
  volatility: '收益波动程度的年化值',
}
</script>

<template>
  <section class="metrics-dashboard" aria-label="核心指标仪表板" :aria-busy="loading || undefined">
    <h2 class="archive-metric-heading"><Gauge :size="17" aria-hidden="true" />全周期指标</h2>
    <dl class="dashboard-metrics dashboard-primary">
      <div v-for="metric in metrics.slice(0, 3)" :key="metric.key" class="dashboard-metric" :data-metric="metric.key">
        <dt>{{ metric.label }}</dt>
        <dd :class="metric.tone" :title="loading ? undefined : metric.value">{{ loading ? '-' : metric.value }}</dd>
        <dd class="metric-explanation">{{ explanations[metric.key] }}</dd>
      </div>
    </dl>
    <details class="dashboard-more">
      <summary>更多指标与说明<span>风险收益比 · 胜率 · 交易次数</span></summary>
      <dl class="dashboard-primary-notes" aria-label="主要指标说明">
        <div v-for="metric in metrics.slice(0, 3)" :key="metric.key">
          <dt>{{ metric.label }}</dt>
          <dd class="metric-explanation">{{ explanations[metric.key] }}</dd>
        </div>
      </dl>
      <dl class="dashboard-extended">
        <div v-for="metric in metrics.slice(3)" :key="metric.key" class="dashboard-metric" :data-metric="metric.key">
          <dt>{{ metric.label }}</dt>
          <dd>{{ loading ? '-' : metric.value }}</dd>
          <dd class="metric-explanation">{{ explanations[metric.key] }}</dd>
        </div>
      </dl>
    </details>
  </section>
</template>

<style scoped>
.metrics-dashboard {
  border-block: 1px solid var(--ui-border);
  background: var(--ui-surface);
  letter-spacing: 0;
}
.dashboard-metrics.dashboard-primary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 0;
}
.dashboard-metric {
  min-width: 0;
  padding: 18px 14px;
}
.dashboard-metric + .dashboard-metric {
  border-left: 1px solid var(--ui-border-subtle);
}
dt {
  color: var(--ui-text-muted);
  font-size: 12px;
}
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
dd.is-up {
  color: var(--ui-market-up);
}
dd.is-down {
  color: var(--ui-market-down);
}
.metrics-dashboard .dashboard-metric .metric-explanation {
  margin: 8px 0 0;
  color: var(--ui-text-muted);
  font: 12px/1.7 var(--ui-font-sans);
}
.dashboard-more {
  padding: 12px 0;
}
.dashboard-more summary {
  cursor: pointer;
  color: var(--ui-primary);
  font-size: 12px;
  line-height: 1.8;
}
.dashboard-more summary span {
  margin-left: 16px;
  color: var(--ui-text-faint);
}
.dashboard-extended {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 18px 0 0;
  gap: 18px;
}
.metrics-dashboard .dashboard-extended .dashboard-metric {
  padding: 0;
  border: 0;
}
.metrics-dashboard .dashboard-extended dd:not(.metric-explanation) {
  font-size: 20px;
}
@media (max-width: 1380px) {
  .dashboard-metric {
    padding: 12px 14px;
  }
  dd {
    font-size: 19px;
  }
}
@media (max-width: 600px) {
  .dashboard-extended {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .dashboard-more summary span {
    display: none;
  }
  .dashboard-metric {
    padding: 12px 9px;
  }
  dt {
    font-size: var(--ui-font-size-meta);
  }
  dd {
    font-size: 15px;
  }
}
</style>
