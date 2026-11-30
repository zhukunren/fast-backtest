<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { FactorDailyRecord } from '../../../types/factors'
import { FACTOR_SERIES_COLORS, factorMetric } from '../factorPresentation'

type ChartSource =
  | { records: FactorDailyRecord[]; comparisonSeries?: never }
  | { records?: never; comparisonSeries: Array<{ name: string; title: string; records: FactorDailyRecord[] }> }
type ChartPoint = { date: string; value: number; x: number; y: number }

const props = withDefaults(
  defineProps<
    ChartSource & {
      field?: 'ic' | 'rank_ic'
      label?: string
      horizon?: number | null
    }
  >(),
  {
    field: 'rank_ic',
    label: 'RankIC 序列',
    horizon: null,
  },
)

const chartElement = ref<HTMLElement | null>(null)
const measuredWidth = ref(0)
const comparing = computed(() => props.comparisonSeries !== undefined)
const width = computed(() => {
  if (!measuredWidth.value) return comparing.value ? 840 : 720
  return Math.max(comparing.value ? 320 : 240, measuredWidth.value)
})
const height = 252
const left = 58
const right = 24
const top = 22
const bottom = 34
let resizeObserver: ResizeObserver | null = null
onMounted(() => {
  const resize = () => {
    if (chartElement.value?.clientWidth) measuredWidth.value = chartElement.value.clientWidth
  }
  resize()
  if (typeof ResizeObserver !== 'undefined' && chartElement.value) {
    resizeObserver = new ResizeObserver(resize)
    resizeObserver.observe(chartElement.value)
  }
})
onBeforeUnmount(() => resizeObserver?.disconnect())

const groups = computed(() => {
  if (props.comparisonSeries) {
    return props.comparisonSeries.map((factor) => ({
      factor: factor.name,
      horizon: props.horizon,
      title: `${factor.title} · ${props.horizon ?? ''} 日`,
      records: factor.records.filter((record) => record.horizon === props.horizon),
    }))
  }

  const byHorizon = new Map<number, FactorDailyRecord[]>()
  for (const record of props.records) {
    if (props.horizon !== null && record.horizon !== props.horizon) continue
    const group = byHorizon.get(record.horizon)
    if (group) group.push(record)
    else byHorizon.set(record.horizon, [record])
  }
  return [...byHorizon]
    .sort(([a], [b]) => a - b)
    .map(([horizon, records]) => ({
      factor: undefined,
      horizon,
      title: `${horizon} 日`,
      records,
    }))
})
const records = computed(() => groups.value.flatMap((group) => group.records))
const dates = computed(() => [...new Set(records.value.map((record) => record.trade_date))].sort())
const values = computed(() =>
  records.value
    .map((record) => record[props.field])
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value)),
)

const absolute = computed(() => values.value.reduce((max, value) => Math.max(max, Math.abs(value)), 0.05))
const x = (index: number) =>
  left +
  (dates.value.length <= 1
    ? (width.value - left - right) / 2
    : (index / (dates.value.length - 1)) * (width.value - left - right))
const y = (value: number) => top + ((absolute.value - value) / (2 * absolute.value)) * (height - top - bottom)
const ticks = computed(() => {
  const last = dates.value.length - 1
  if (last < 0) return []
  const positions = [{ index: 0, anchor: last === 0 && comparing.value ? 'middle' : 'start' }]
  if (last > 1 && (comparing.value || width.value >= 420))
    positions.push({ index: Math.floor(last / 2), anchor: 'middle' })
  if (last > 0) positions.push({ index: last, anchor: 'end' })
  return positions
})

const series = computed(() =>
  groups.value.map((group, index) => {
    const byDate = new Map(group.records.map((record) => [record.trade_date, record[props.field]]))
    const segments: ChartPoint[][] = []
    let segment: ChartPoint[] = []
    for (const [dateIndex, date] of dates.value.entries()) {
      const value = byDate.get(date)
      if (typeof value !== 'number' || !Number.isFinite(value)) {
        if (segment.length) segments.push(segment)
        segment = []
      } else {
        segment.push({ date, value, x: x(dateIndex), y: y(value) })
      }
    }
    if (segment.length) segments.push(segment)
    return { ...group, color: FACTOR_SERIES_COLORS[index % FACTOR_SERIES_COLORS.length], segments }
  }),
)
</script>

<template>
  <div
    ref="chartElement"
    class="factor-series-chart"
    :class="comparing ? 'factor-shared-series' : 'factor-scaled-series'"
    role="img"
    :aria-label="label"
  >
    <svg :viewBox="`0 0 ${width} ${height}`" aria-hidden="true">
      <g v-for="value in [absolute, 0, -absolute]" :key="value">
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
      <g
        v-for="row in series"
        :key="row.factor ?? String(row.horizon)"
        :data-factor="row.factor"
        :data-horizon="row.horizon"
      >
        <title>{{ row.title }}</title>
        <template v-for="(segment, segmentIndex) in row.segments" :key="segmentIndex">
          <polyline
            v-if="segment.length > 1"
            :points="segment.map((point) => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ')"
            class="factor-chart-line"
            :style="{ stroke: row.color }"
          />
          <circle v-else v-for="point in segment" :key="point.date" :cx="point.x" :cy="point.y" r="3" :fill="row.color">
            <title v-if="comparing">{{ point.date }} · {{ factorMetric(point.value) }}</title>
          </circle>
        </template>
      </g>
      <text
        v-for="tick in ticks"
        :key="tick.index"
        :x="x(tick.index)"
        :y="height - 10"
        :text-anchor="tick.anchor"
        class="factor-chart-axis"
        data-date-tick
      >
        {{ dates[tick.index] }}
      </text>
    </svg>
    <div v-if="!values.length" class="factor-chart-empty">
      {{ comparing ? '所选周期的 RankIC 序列未生成' : '暂无有效序列' }}
    </div>
  </div>
</template>

<style scoped>
.factor-scaled-series {
  height: 252px;
  aspect-ratio: auto;
}
</style>
