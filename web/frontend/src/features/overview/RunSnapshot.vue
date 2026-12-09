<script setup lang="ts">
import { ArrowUpRight, ChartLine } from '@lucide/vue'
import type { StrategyLibraryItem } from '../../types/library'
import { formatEvaluationWindow } from '../catalog/catalogModel'
import StrategySparkline from '../catalog/components/StrategySparkline.vue'
defineProps<{ item: StrategyLibraryItem | null; href: string; loading: boolean; unavailable: boolean }>()
const percent = new Intl.NumberFormat('zh-CN', {
  style: 'percent',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: 'exceptZero',
})
function metric(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? percent.format(value) : '—'
}
</script>
<template>
  <article class="run-snapshot" aria-label="所选回测快照" :aria-busy="loading">
    <template v-if="item && !loading && !unavailable">
      <header>
        <h3>{{ item.title || item.name }}</h3>
        <a :href="href">打开档案<ArrowUpRight :size="14" /></a>
      </header>
      <div class="snapshot-measures">
        <dl>
          <dt>年化收益</dt>
          <dd>{{ metric(item.ann_return) }}</dd>
        </dl>
        <dl>
          <dt>最大回撤</dt>
          <dd>{{ metric(item.max_drawdown == null ? null : -Math.abs(item.max_drawdown)) }}</dd>
        </dl>
        <span><i></i>策略净值</span>
      </div>
      <div class="snapshot-plot">
        <StrategySparkline detailed :values="item.sparkline" :label="(item.title || item.name) + '净值走势'" />
      </div>
      <p v-if="formatEvaluationWindow(item)" class="snapshot-window">
        回测区间 <span>{{ formatEvaluationWindow(item) }}</span>
      </p>
    </template>
    <div v-else class="snapshot-empty" role="status">
      <ChartLine :size="27" /><span>{{
        loading ? '正在读取回测…' : unavailable ? '快照暂不可用' : '暂无可展示的回测快照'
      }}</span>
    </div>
  </article>
</template>
<style scoped>
.run-snapshot {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 20px clamp(16px, 2vw, 32px) 15px;
}
header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
h3 {
  margin: 0;
  color: var(--ui-text);
  font-size: clamp(17px, 1.5vw, 23px);
  line-height: 1.4;
  overflow-wrap: anywhere;
}
header a {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: none;
  font-size: 12px;
  color: var(--ui-primary);
}
.snapshot-measures {
  display: flex;
  align-items: flex-end;
  gap: clamp(16px, 3vw, 44px);
  margin: 12px 0 4px;
}
dl {
  margin: 0;
}
dt,
.snapshot-measures span,
.snapshot-window {
  font-size: 11px;
  color: var(--ui-text-muted);
}
dd {
  margin: 2px 0 0;
  font: 550 clamp(19px, 1.8vw, 29px)/1.2 var(--ui-font-number);
  font-variant-numeric: tabular-nums;
  color: var(--ui-text);
}
.snapshot-measures span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: auto;
  white-space: nowrap;
}
.snapshot-measures i {
  width: 14px;
  height: 2px;
  background: var(--ui-chart-line);
}
.snapshot-plot {
  display: flex;
  gap: 8px;
  flex: 1;
  min-height: 100px;
  align-items: stretch;
  margin: 2px 0 7px;
}
.snapshot-plot :deep(.repository-sparkline) {
  flex: 1;
  width: 0;
  min-width: 0;
  height: 100%;
  min-height: 104px;
  margin: 0;
  align-self: center;
  color: var(--ui-border-strong);
}
.snapshot-plot :deep(.nav-sample-scale) {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 5px 0 6px;
  color: var(--ui-text-faint);
  font: 10px var(--ui-font-mono);
}
.snapshot-plot :deep(.nav-sample-scale:has(:only-child)) {
  justify-content: center;
}
.snapshot-plot :deep(.repository-curve-empty) {
  margin: auto;
  color: var(--ui-text-muted);
}
.snapshot-window {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0;
  border-top: 1px solid var(--ui-border-subtle);
  padding-top: 7px;
}
.snapshot-window span {
  font-family: var(--ui-font-mono);
}
.snapshot-empty {
  display: grid;
  gap: 10px;
  place-content: center;
  justify-items: center;
  min-height: 165px;
  color: var(--ui-text-muted);
}
@media (max-width: 650px) {
  .run-snapshot {
    padding: 14px;
  }
  header {
    flex-wrap: wrap;
  }
  .snapshot-measures {
    gap: 16px;
  }
}
</style>
