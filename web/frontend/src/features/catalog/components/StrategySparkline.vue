<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ values?: Array<number | null> | null; label: string }>()
const curve = computed(() => {
  const values = (props.values || []).filter(
    (value): value is number => typeof value === 'number' && Number.isFinite(value),
  )
  if (values.length < 2) return null
  const low = Math.min(...values),
    high = Math.max(...values),
    range = high - low || 1
  const points = values
    .map(
      (value, index) =>
        `${((index * 300) / (values.length - 1)).toFixed(2)},${(78 - ((value - low) / range) * 65).toFixed(2)}`,
    )
    .join(' ')
  return { points, area: `0,90 ${points} 300,90` }
})
</script>

<template>
  <svg v-if="curve" class="repository-sparkline" viewBox="0 0 300 90" role="img" :aria-label="label">
    <polygon :points="curve.area" fill="var(--ui-chart-area)" />
    <polyline
      :points="curve.points"
      fill="none"
      stroke="var(--ui-chart-line)"
      stroke-width="1.6"
      vector-effect="non-scaling-stroke"
      stroke-linejoin="round"
    />
  </svg>
  <span v-else class="repository-curve-empty">暂无可用净值</span>
</template>
