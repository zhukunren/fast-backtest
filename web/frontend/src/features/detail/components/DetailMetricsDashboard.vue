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
  ann_return: '将回测收益折算为年收益率，不代表未来收益',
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
    <dl class="dashboard-metrics dashboard-primary">
      <div v-for="metric in metrics.slice(0, 3)" :key="metric.key" class="dashboard-metric" :data-metric="metric.key">
        <dt>{{ metric.label }}</dt>
        <dd :class="metric.tone" :title="loading ? undefined : metric.value">{{ loading ? '-' : metric.value }}</dd>
        <dd class="metric-explanation">{{ explanations[metric.key] }}</dd>
      </div>
    </dl>
    <dl class="dashboard-secondary-strip" aria-label="风险与交易核心指标">
      <div
        v-for="metric in metrics.slice(3)"
        :key="metric.key"
        class="dashboard-secondary-item"
        :data-metric="metric.key"
        :title="explanations[metric.key]"
      >
        <dt>{{ metric.label }}</dt>
        <dd>{{ loading ? '-' : metric.value }}</dd>
      </div>
    </dl>
    <details class="dashboard-more">
      <summary>指标口径与说明<span>夏普 · 卡玛 · 胜率 · 波动率定义</span></summary>
      <dl class="dashboard-extended">
        <div v-for="metric in metrics.slice(3)" :key="metric.key" class="dashboard-definition-item">
          <dt>{{ metric.label }}</dt>
          <dd class="metric-explanation">{{ explanations[metric.key] }}</dd>
        </div>
      </dl>
    </details>
  </section>
</template>

<style scoped>
.metrics-dashboard {
  border: 0;
  background: transparent;
  letter-spacing: 0;
}
.dashboard-metrics.dashboard-primary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}
.dashboard-metric {
  min-width: 0;
  padding: 11px 14px;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-md);
  background: var(--ui-surface-subtle);
  transition:
    border-color var(--ui-transition),
    background-color var(--ui-transition);
}
.dashboard-metric:hover {
  border-color: var(--ui-border);
}
dt {
  color: var(--ui-text-muted);
  font-size: 12px;
  font-weight: 550;
}
dd {
  margin: 4px 0 0;
  color: var(--ui-text);
  font-family: var(--ui-font-numeric);
  font-size: 22px;
  font-weight: 700;
  line-height: 1.25;
  letter-spacing: -0.02em;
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
  margin: 3px 0 0;
  color: var(--ui-text-faint);
  font: 11.5px/1.4 var(--ui-font-sans);
  letter-spacing: 0;
}
.dashboard-secondary-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  margin: 8px 0 0;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-sm);
  background: var(--ui-surface-subtle);
}
.dashboard-secondary-item {
  min-width: 0;
  padding: 8px 14px;
}
.dashboard-secondary-item + .dashboard-secondary-item {
  border-left: 1px solid var(--ui-border-subtle);
}
.dashboard-secondary-item dd {
  margin: 3px 0 0;
  font-size: 16px;
  font-weight: 650;
}
.dashboard-more {
  margin-top: 8px;
  padding: 7px 12px;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-sm);
  background: transparent;
}
.dashboard-more summary {
  cursor: pointer;
  color: var(--ui-text-muted);
  font-size: 12px;
  font-weight: 550;
  line-height: 1.6;
}
.dashboard-more summary:hover {
  color: var(--ui-primary);
}
.dashboard-more summary span {
  margin-left: 10px;
  color: var(--ui-text-faint);
  font-weight: 400;
  font-size: 12px;
}
.dashboard-extended {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  margin: 10px 0 4px;
  gap: 10px;
}
.dashboard-definition-item {
  padding: 10px 12px;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-xs);
  background: var(--ui-surface-subtle);
}
.dashboard-definition-item .metric-explanation {
  margin: 4px 0 0;
  color: var(--ui-text-muted);
  font: 12px/1.5 var(--ui-font-sans);
  letter-spacing: 0;
}
@media (max-width: 1380px) {
  .dashboard-metric {
    padding: 12px 14px;
  }
  .dashboard-extended {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  dd {
    font-size: 22px;
  }
}
@media (max-width: 780px) {
  .dashboard-secondary-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .dashboard-secondary-item:nth-child(4) {
    border-left: 0;
  }
  .dashboard-secondary-item:nth-child(n + 4) {
    border-top: 1px solid var(--ui-border-subtle);
  }
}
@media (max-width: 600px) {
  .dashboard-metrics.dashboard-primary {
    gap: 8px;
  }
  .dashboard-secondary-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .dashboard-secondary-item:nth-child(odd) {
    border-left: 0;
  }
  .dashboard-secondary-item:nth-child(4) {
    border-left: 1px solid var(--ui-border-subtle);
  }
  .dashboard-secondary-item:nth-child(n + 3) {
    border-top: 1px solid var(--ui-border-subtle);
  }
  .dashboard-extended {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .dashboard-more summary span {
    display: none;
  }
  .dashboard-metric {
    padding: 10px;
  }
  dt {
    font-size: var(--ui-font-size-meta);
  }
  dd {
    font-size: 17px;
  }
}
</style>
