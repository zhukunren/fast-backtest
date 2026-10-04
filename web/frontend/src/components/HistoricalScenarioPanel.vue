<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, X } from '@lucide/vue'
import { HISTORICAL_SCENARIOS, scenarioCoverage } from '../utils/historicalScenarios'
const props = defineProps<{ dates: string[] }>()
const emit = defineEmits<{ select: [range: { startIndex: number; endIndex: number }]; close: [] }>()
const scenarios = computed(() =>
  HISTORICAL_SCENARIOS.map((item) => ({ ...item, coverage: scenarioCoverage(props.dates, item.start, item.end) })),
)
</script>

<template>
  <section class="historical-scenarios" aria-label="历史情景回放">
    <header>
      <div>
        <strong>历史情景回放</strong>
        <p>选择一个市场阶段，查看策略在该区间的实际回测表现。</p>
      </div>
      <button type="button" aria-label="关闭历史情景" @click="emit('close')"><X :size="16" /></button>
    </header>
    <div class="historical-scenario-grid">
      <button
        v-for="item in scenarios"
        :key="item.id"
        type="button"
        :disabled="!item.coverage.available"
        :aria-label="`${item.id} ${item.title}，${item.coverage.label}`"
        @click="emit('select', item.coverage)"
      >
        <span class="scenario-year">{{ item.id }}<ArrowUpRight :size="15" /></span><strong>{{ item.title }}</strong
        ><span>{{ item.note }}</span
        ><small>{{ item.start }} — {{ item.end }}</small
        ><em :class="{ partial: item.coverage.label === '部分覆盖' }">{{ item.coverage.label }}</em>
      </button>
    </div>
    <p class="scenario-footnote">
      收益与回撤从区间内首个净值点开始计算；部分覆盖仅分析已有日期。此处回放历史结果，不额外模拟流动性或成交冲击。
    </p>
  </section>
</template>

<style scoped>
.historical-scenarios {
  margin: 12px 0 18px;
  padding: 18px;
  border: 1px solid var(--ui-border);
  border-radius: 8px;
  background: var(--ui-surface);
}
.historical-scenarios.is-fullscreen-scenarios {
  position: absolute;
  top: 85px;
  left: 20px;
  right: 20px;
  z-index: 40;
  max-height: 65vh;
  overflow: auto;
  box-shadow: var(--ui-shadow-raised);
}
header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
}
header strong {
  font-size: 14px;
}
header p,
.scenario-footnote {
  font-size: 12px;
  color: var(--ui-text-faint);
  line-height: 1.8;
  margin: 5px 0 12px;
}
header button {
  align-self: flex-start;
  border: 0;
  background: transparent;
  color: inherit;
  padding: 4px;
  cursor: pointer;
}
.historical-scenario-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}
.historical-scenario-grid button {
  display: flex;
  flex-direction: column;
  gap: 7px;
  text-align: left;
  border: 1px solid var(--ui-border);
  border-radius: 6px;
  background: var(--ui-surface);
  color: inherit;
  padding: 13px;
  cursor: pointer;
  transition:
    border-color 0.15s,
    background 0.15s;
}
.historical-scenario-grid button:hover:not(:disabled) {
  border-color: var(--ui-primary);
  background: color-mix(in srgb, var(--ui-primary) 5%, var(--ui-surface));
}
.historical-scenario-grid button:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.scenario-year {
  display: flex;
  justify-content: space-between;
  color: var(--ui-primary);
  font-size: 12px;
  letter-spacing: 0.05em;
}
.historical-scenario-grid strong {
  font-size: 13px;
}
.historical-scenario-grid span:not(.scenario-year),
small {
  font-size: 11px;
  color: var(--ui-text-faint);
}
em {
  font-size: 11px;
  font-style: normal;
  color: var(--ui-primary);
}
em.partial {
  color: #ab7224;
}
.scenario-footnote {
  margin: 12px 0 0;
}
button:focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 3px;
}
</style>
