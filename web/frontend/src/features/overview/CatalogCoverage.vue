<script setup lang="ts">
import { computed } from 'vue'
import { ChartLine, Clock3, LibraryBig, TriangleAlert } from '@lucide/vue'
const props = defineProps<{
  total: number
  valid: number
  idle: number
  attention: number
  loading: boolean
  unavailable: boolean
}>()
const coverage = computed(() =>
  props.total ? ((props.valid / props.total) * 100).toLocaleString('zh-CN', { maximumFractionDigits: 1 }) + '%' : '—',
)
const stats = computed(() => [
  { key: 'total', label: '收录策略', value: props.total, icon: LibraryBig },
  { key: 'ready', label: '可用回测', value: props.valid, icon: ChartLine },
  { key: 'idle', label: '待回测', value: props.idle, icon: Clock3 },
  { key: 'attention', label: '需关注', value: props.attention, icon: TriangleAlert },
])
</script>
<template>
  <section class="coverage-strip" aria-label="策略目录概况" :aria-busy="loading">
    <dl>
      <div v-for="stat in stats" :key="stat.key" :data-stat="stat.key">
        <dt><component :is="stat.icon" :size="15" aria-hidden="true" />{{ stat.label }}</dt>
        <dd>
          {{ loading || unavailable ? '—' : stat.value
          }}<small v-if="stat.key === 'ready' && !loading && !unavailable && total">覆盖率 {{ coverage }}</small>
        </dd>
      </div>
    </dl>
  </section>
</template>
<style scoped>
.coverage-strip {
  background: var(--ui-surface);
  border: 1px solid var(--ui-border);
  border-radius: 12px;
}
dl {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  padding: 16px 0;
}
dl > div {
  padding: 0 clamp(12px, 2vw, 34px);
  min-width: 0;
}
dl > div + div {
  border-left: 1px solid var(--ui-border);
}
dt,
dd {
  display: flex;
  align-items: center;
  gap: 7px;
}
dt {
  color: var(--ui-text-muted);
  font-size: 12px;
}
dt svg {
  color: var(--ui-accent);
}
dd {
  align-items: baseline;
  flex-wrap: wrap;
  margin: 6px 0 0;
  font: 550 clamp(23px, 2.2vw, 34px)/1.1 var(--ui-font-number);
  font-variant-numeric: tabular-nums;
}
small {
  font: 12px var(--ui-font-sans);
  color: var(--ui-text-muted);
}
@media (max-width: 650px) {
  dl {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px 0;
    padding: 12px 0;
  }
  dl > div:nth-child(3) {
    border-left: 0;
  }
  dd {
    font-size: 23px;
  }
  small {
    font-size: 10px;
  }
}
</style>
