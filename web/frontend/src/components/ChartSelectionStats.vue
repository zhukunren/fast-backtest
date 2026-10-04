<script setup lang="ts">
import { X, ZoomIn } from '@lucide/vue'
import type { NavSelectionStats } from '../utils/navSelection'
import { formatPercent } from '../utils/chart'

withDefaults(defineProps<{ stats: NavSelectionStats; preview?: boolean; canZoom?: boolean }>(), {
  preview: false,
  canZoom: false,
})
const emit = defineEmits<{ clear: []; zoom: [] }>()
</script>

<template>
  <section class="chart-selection-stats" aria-label="框选区间统计" :aria-live="preview ? 'off' : 'polite'">
    <header>
      <strong
        >{{ preview ? '框选中' : '区间统计' }}<small>{{ stats.tradingDays }} 个交易日</small></strong
      ><button
        type="button"
        aria-label="清除框选统计"
        title="清除框选统计（Esc）"
        :disabled="preview"
        @click="emit('clear')"
      >
        <X :size="15" aria-hidden="true" />
      </button>
    </header>
    <p class="selection-stats-dates">{{ stats.startDate }} → {{ stats.endDate }}</p>
    <dl class="selection-stats-primary">
      <div>
        <dt>区间收益</dt>
        <dd :class="stats.returnRate > 0 ? 'is-up' : stats.returnRate < 0 ? 'is-down' : ''">
          {{ stats.returnRate > 0 ? '+' : '' }}{{ formatPercent(stats.returnRate) }}
        </dd>
      </div>
      <div>
        <dt>最大回撤</dt>
        <dd class="is-down">{{ formatPercent(stats.maxDrawdown) }}</dd>
      </div>
    </dl>
    <dl class="selection-stats-detail">
      <div>
        <dt>首末净值</dt>
        <dd>{{ stats.startValue.toFixed(4) }} → {{ stats.endValue.toFixed(4) }}</dd>
      </div>
      <div>
        <dt>最高 / 最低</dt>
        <dd>{{ stats.high.toFixed(4) }} / {{ stats.low.toFixed(4) }}</dd>
      </div>
      <div>
        <dt title="（最高净值 ÷ 最低净值 − 1）× 100%">区间振幅</dt>
        <dd>{{ formatPercent(stats.amplitude) }}</dd>
      </div>
      <div>
        <dt>上涨 / 下跌 / 持平</dt>
        <dd>{{ stats.upDays }} / {{ stats.downDays }} / {{ stats.flatDays }} 日</dd>
      </div>
    </dl>
    <footer>
      <span>按框选日期统计</span
      ><button v-if="canZoom" type="button" :disabled="preview" @click="emit('zoom')">
        <ZoomIn :size="13" aria-hidden="true" />放大选区
      </button>
    </footer>
  </section>
</template>

<style scoped>
.chart-selection-stats {
  min-width: 0;
  padding: 14px;
  border: 1px solid var(--ui-primary-border);
  border-radius: 9px;
  background: var(--ui-surface);
  color: var(--ui-text);
  box-shadow: var(--ui-shadow-raised);
  text-align: left;
}
.chart-selection-stats header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.chart-selection-stats header strong {
  display: flex;
  align-items: baseline;
  gap: 9px;
  font-size: 12px;
  font-weight: 600;
}
.chart-selection-stats header small {
  font-size: 10px;
  font-weight: 400;
  color: var(--ui-text-faint);
}
.chart-selection-stats header button {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  min-height: 26px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ui-text-faint);
  cursor: pointer;
}
.chart-selection-stats header button:hover {
  background: var(--ui-surface-hover);
  color: var(--ui-primary);
}
.selection-stats-dates {
  margin: 3px 0 12px;
  color: var(--ui-text-muted);
  font: 11px/1.6 var(--ui-font-mono);
}
.selection-stats-primary {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin: 0 0 12px;
}
.selection-stats-primary dt {
  font-size: 11px;
  color: var(--ui-text-faint);
}
.selection-stats-primary dd {
  margin: 3px 0 0;
  font:
    600 21px/1.4 'Bahnschrift',
    var(--ui-font-sans);
  font-variant-numeric: tabular-nums;
}
.selection-stats-primary dd.is-up {
  color: var(--ui-market-up);
}
.selection-stats-primary dd.is-down {
  color: var(--ui-market-down);
}
.selection-stats-detail {
  display: grid;
  gap: 7px;
  padding-top: 10px;
  margin: 0;
  border-top: 1px solid var(--ui-border-subtle);
}
.selection-stats-detail > div {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 11px;
}
.selection-stats-detail dt {
  color: var(--ui-text-faint);
}
.selection-stats-detail dd {
  margin: 0;
  text-align: right;
  font-variant-numeric: tabular-nums;
  color: var(--ui-text);
}
.chart-selection-stats footer {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  margin-top: 12px;
  font-size: 10px;
  color: var(--ui-text-faint);
}
.chart-selection-stats footer button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 28px;
  padding: 4px 7px;
  border: 1px solid var(--ui-border);
  background: var(--ui-primary-soft);
  border-radius: 5px;
  color: var(--ui-primary);
  font-size: 11px;
  cursor: pointer;
}
.chart-selection-stats button:disabled {
  opacity: 0.45;
  cursor: default;
}
</style>
