<script setup lang="ts">
import { computed, useId } from 'vue'

const props = defineProps<{ values?: Array<number | null> | null; label: string; detailed?: boolean }>()
const fillId = useId()
const curve = computed(() => {
  const values = props.values ?? []
  const finite = values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
  if (finite.length < 2) return null
  const low = Math.min(...finite)
  const high = Math.max(...finite)
  const segments: { x: number; y: number }[][] = []
  let segment: { x: number; y: number }[] = []
  for (const [index, value] of values.entries()) {
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      segment = []
      continue
    }
    if (!segment.length) segments.push(segment)
    segment.push({
      x: Number(((index / (values.length - 1)) * 300).toFixed(2)),
      y: high === low ? 44 : Number((80 - ((value - low) / (high - low)) * 72).toFixed(2)),
    })
  }
  return {
    high,
    low,
    segments: segments.map((points) => {
      const line = points.map(({ x, y }) => `${x},${y}`).join(' ')
      return {
        line,
        area: `${points[0]!.x},89 ${line} ${points.at(-1)!.x},89`,
        single: points.length === 1 ? points[0] : null,
      }
    }),
  }
})
</script>

<template>
  <div v-if="curve && detailed" class="nav-sample-scale" aria-hidden="true">
    <span>{{ curve.high.toFixed(2) }}</span>
    <span v-if="curve.high !== curve.low">{{ curve.low.toFixed(2) }}</span>
  </div>
  <svg
    v-if="curve"
    class="repository-sparkline"
    :class="{ 'detailed-curve': detailed }"
    viewBox="0 0 300 90"
    :preserveAspectRatio="detailed ? 'none' : 'xMidYMid meet'"
    role="img"
    :aria-label="label"
  >
    <template v-if="detailed">
      <defs>
        <linearGradient :id="fillId" x1="0" y1="0" x2="0" y2="1" gradientUnits="objectBoundingBox">
          <stop offset="0%" stop-color="var(--ui-chart-line)" stop-opacity=".36" />
          <stop offset="100%" stop-color="var(--ui-chart-line)" stop-opacity=".015" />
        </linearGradient>
      </defs>
      <line
        v-for="y in [8, 44, 80]"
        :key="y"
        x1="0"
        x2="300"
        :y1="y"
        :y2="y"
        stroke="currentColor"
        stroke-dasharray="3 4"
        vector-effect="non-scaling-stroke"
      />
    </template>
    <g v-for="(part, index) in curve.segments" :key="index">
      <circle v-if="part.single" :cx="part.single.x" :cy="part.single.y" r="1.4" fill="var(--ui-chart-line)" />
      <template v-else>
        <polygon :points="part.area" :fill="detailed ? `url(#${fillId})` : 'var(--ui-chart-area)'" />
        <polyline
          :points="part.line"
          fill="none"
          stroke="var(--ui-chart-line)"
          :stroke-width="detailed ? 2.2 : 1.6"
          vector-effect="non-scaling-stroke"
          stroke-linejoin="round"
          stroke-linecap="round"
        />
      </template>
    </g>
  </svg>
  <span v-else class="repository-curve-empty">暂无可用净值</span>
</template>
