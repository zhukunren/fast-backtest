<script setup lang="ts">
import { computed } from 'vue'
import type { FactorDailyRecord } from '../../../types/factors'

const props = withDefaults(
  defineProps<{
    records: FactorDailyRecord[]
    field?: 'ic' | 'rank_ic'
    label?: string
    horizon?: number | null
  }>(),
  {
    field: 'rank_ic',
    label: 'RankIC 序列',
    horizon: null,
  },
)

const width = 720
const height = 220
const padding = 20

const records = computed(() =>
  props.records
    .filter((record) => props.horizon === null || record.horizon === props.horizon)
    .slice()
    .sort((left, right) => left.horizon - right.horizon || left.trade_date.localeCompare(right.trade_date)),
)
const dates = computed(() => [...new Set(records.value.map((record) => record.trade_date))].sort())
const values = computed(() =>
  records.value
    .map((record) => record[props.field])
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value)),
)

const range = computed(() => {
  const absolute = Math.max(0.05, ...values.value.map((value) => Math.abs(value)))
  return { min: -absolute, max: absolute }
})

const series = computed(() => {
  const grouped = new Map<number, Map<string, FactorDailyRecord>>()
  for (const record of records.value) {
    if (!grouped.has(record.horizon)) grouped.set(record.horizon, new Map())
    grouped.get(record.horizon)!.set(record.trade_date, record)
  }
  return [...grouped].map(([horizon, byDate]) => {
    const segments: Array<Array<{ x: string; y: string }>> = []
    let segment: Array<{ x: string; y: string }> = []
    for (const [index, date] of dates.value.entries()) {
      const value = byDate.get(date)?.[props.field]
      if (typeof value !== 'number' || !Number.isFinite(value)) {
        if (segment.length) segments.push(segment)
        segment = []
        continue
      }
      const usableWidth = width - padding * 2
      const usableHeight = height - padding * 2
      const x = padding + (dates.value.length <= 1 ? usableWidth / 2 : (index / (dates.value.length - 1)) * usableWidth)
      const y = padding + ((range.value.max - value) / (range.value.max - range.value.min)) * usableHeight
      segment.push({ x: x.toFixed(2), y: y.toFixed(2) })
    }
    if (segment.length) segments.push(segment)
    return { horizon, segments }
  })
})
const colors = ['#1769db', '#146c4c', '#b54708', '#a23b72']

const zeroY = computed(() => {
  const usableHeight = height - padding * 2
  return padding + (range.value.max / (range.value.max - range.value.min)) * usableHeight
})
</script>

<template>
  <div class="factor-series-chart" role="img" :aria-label="label">
    <svg :viewBox="`0 0 ${width} ${height}`" preserveAspectRatio="none" aria-hidden="true">
      <line :x1="padding" :x2="width - padding" :y1="zeroY" :y2="zeroY" class="factor-chart-zero" />
      <g v-for="(row, index) in series" :key="row.horizon" :data-horizon="row.horizon">
        <title>{{ row.horizon }} 日</title>
        <template v-for="(segment, segmentIndex) in row.segments" :key="segmentIndex">
          <polyline
            v-if="segment.length > 1"
            :points="segment.map((point) => `${point.x},${point.y}`).join(' ')"
            class="factor-chart-line"
            :style="{ stroke: colors[index % colors.length] }"
          />
          <circle
            v-else
            v-for="point in segment"
            :key="`${point.x}-${point.y}`"
            :cx="point.x"
            :cy="point.y"
            r="3"
            :fill="colors[index % colors.length]"
          />
        </template>
      </g>
    </svg>
    <div v-if="!values.length" class="factor-chart-empty">暂无有效序列</div>
  </div>
</template>
