<script setup lang="ts">
import { computed } from 'vue'
import type { FactorDailyRecord } from '../../../types/factors'

const props = withDefaults(defineProps<{
  records: FactorDailyRecord[]
  field?: 'ic' | 'rank_ic'
  label?: string
}>(), {
  field: 'rank_ic',
  label: 'RankIC 序列',
})

const width = 720
const height = 220
const padding = 20

const values = computed(() => props.records
  .map(record => record[props.field])
  .filter((value): value is number => typeof value === 'number' && Number.isFinite(value)))

const range = computed(() => {
  const absolute = Math.max(0.05, ...values.value.map(value => Math.abs(value)))
  return { min: -absolute, max: absolute }
})

const points = computed(() => props.records
  .map((record, index) => {
    const value = record[props.field]
    if (typeof value !== 'number' || !Number.isFinite(value)) return null
    const usableWidth = width - padding * 2
    const usableHeight = height - padding * 2
    const x = padding + (props.records.length <= 1 ? usableWidth / 2 : (index / (props.records.length - 1)) * usableWidth)
    const y = padding + ((range.value.max - value) / (range.value.max - range.value.min)) * usableHeight
    return `${x.toFixed(2)},${y.toFixed(2)}`
  })
  .filter((point): point is string => Boolean(point))
  .join(' '))

const zeroY = computed(() => {
  const usableHeight = height - padding * 2
  return padding + (range.value.max / (range.value.max - range.value.min)) * usableHeight
})
</script>

<template>
  <div class="factor-series-chart" role="img" :aria-label="label">
    <svg :viewBox="`0 0 ${width} ${height}`" preserveAspectRatio="none" aria-hidden="true">
      <line :x1="padding" :x2="width - padding" :y1="zeroY" :y2="zeroY" class="factor-chart-zero" />
      <polyline v-if="points" :points="points" class="factor-chart-line" />
    </svg>
    <div v-if="!points" class="factor-chart-empty">暂无有效序列</div>
  </div>
</template>
