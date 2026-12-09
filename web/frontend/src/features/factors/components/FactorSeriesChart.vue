<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { FactorDailyRecord } from '../../../types/factors'
import { FACTOR_SERIES_COLORS, factorMetric } from '../factorPresentation'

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

const chartElement = ref<HTMLElement | null>(null)
const width = ref(720)
const height = 252
const left = 58
const right = 24
const top = 22
const bottom = 34
let resizeObserver: ResizeObserver | null = null
onMounted(() => {
  const resize = () => {
    if (chartElement.value?.clientWidth) width.value = Math.max(240, chartElement.value.clientWidth)
  }
  resize()
  if (typeof ResizeObserver !== 'undefined' && chartElement.value) {
    resizeObserver = new ResizeObserver(resize)
    resizeObserver.observe(chartElement.value)
  }
})
onBeforeUnmount(() => resizeObserver?.disconnect())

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
const x = (index: number) =>
  left +
  (dates.value.length <= 1
    ? (width.value - left - right) / 2
    : (index / (dates.value.length - 1)) * (width.value - left - right))
const y = (value: number) =>
  top + ((range.value.max - value) / (range.value.max - range.value.min)) * (height - top - bottom)
const ticks = computed(() =>
  [...new Set([0, ...(width.value >= 420 ? [Math.floor((dates.value.length - 1) / 2)] : []), dates.value.length - 1])]
    .filter((index) => index >= 0 && dates.value[index])
    .map((index) => ({ index, date: dates.value[index], x: x(index) })),
)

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
      segment.push({ x: x(index).toFixed(2), y: y(value).toFixed(2) })
    }
    if (segment.length) segments.push(segment)
    return { horizon, segments }
  })
})
</script>

<template>
  <div ref="chartElement" class="factor-series-chart factor-scaled-series" role="img" :aria-label="label">
    <svg :viewBox="`0 0 ${width} ${height}`" aria-hidden="true">
      <g v-for="value in [range.max, 0, range.min]" :key="value">
        <line
          :x1="left"
          :x2="width - right"
          :y1="y(value)"
          :y2="y(value)"
          :class="value === 0 ? 'factor-chart-zero' : 'factor-chart-gridline'"
        />
        <text :x="left - 10" :y="y(value) + 4" text-anchor="end" class="factor-chart-axis">
          {{ factorMetric(value) }}
        </text>
      </g>
      <g v-for="(row, index) in series" :key="row.horizon" :data-horizon="row.horizon">
        <title>{{ row.horizon }} 日</title>
        <template v-for="(segment, segmentIndex) in row.segments" :key="segmentIndex">
          <polyline
            v-if="segment.length > 1"
            :points="segment.map((point) => `${point.x},${point.y}`).join(' ')"
            class="factor-chart-line"
            :style="{ stroke: FACTOR_SERIES_COLORS[index % FACTOR_SERIES_COLORS.length] }"
          />
          <circle
            v-else
            v-for="point in segment"
            :key="`${point.x}-${point.y}`"
            :cx="point.x"
            :cy="point.y"
            r="3"
            :fill="FACTOR_SERIES_COLORS[index % FACTOR_SERIES_COLORS.length]"
          />
        </template>
      </g>
      <text
        v-for="tick in ticks"
        :key="tick.date"
        :x="tick.x"
        :y="height - 10"
        :text-anchor="tick.index === 0 ? 'start' : tick.index === dates.length - 1 ? 'end' : 'middle'"
        class="factor-chart-axis"
        data-date-tick
      >
        {{ tick.date }}
      </text>
    </svg>
    <div v-if="!values.length" class="factor-chart-empty">暂无有效序列</div>
  </div>
</template>

<style scoped>
.factor-scaled-series {
  height: 252px;
  aspect-ratio: auto;
}
</style>
