<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { FactorDailyRecord } from '../../../types/factors'
import { FACTOR_SERIES_COLORS, factorMetric } from '../factorPresentation'

const props = defineProps<{
  series: Array<{ name: string; title: string; records: FactorDailyRecord[] }>
  horizon: number | null
}>()
const chartElement = ref<HTMLElement | null>(null)
const width = ref(840)
let resizeObserver: ResizeObserver | null = null
onMounted(() => {
  const resize = () => {
    if (chartElement.value?.clientWidth) width.value = Math.max(320, chartElement.value.clientWidth)
  }
  resize()
  if (typeof ResizeObserver !== 'undefined' && chartElement.value) {
    resizeObserver = new ResizeObserver(resize)
    resizeObserver.observe(chartElement.value)
  }
})
onBeforeUnmount(() => resizeObserver?.disconnect())
const height = 252
const left = 58
const right = 24
const top = 22
const bottom = 34
const filtered = computed(() =>
  props.series.map((series) => ({
    ...series,
    records: series.records
      .filter((record) => record.horizon === props.horizon)
      .slice()
      .sort((a, b) => a.trade_date.localeCompare(b.trade_date)),
  })),
)
const dates = computed(() =>
  [...new Set(filtered.value.flatMap((series) => series.records.map((record) => record.trade_date)))].sort(),
)
const values = computed(() =>
  filtered.value
    .flatMap((series) => series.records.map((record) => record.rank_ic))
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value)),
)
const absolute = computed(() => Math.max(0.05, ...values.value.map((value) => Math.abs(value))))
const x = (index: number) =>
  left +
  (dates.value.length < 2
    ? (width.value - left - right) / 2
    : (index / (dates.value.length - 1)) * (width.value - left - right))
const y = (value: number) => top + ((absolute.value - value) / (2 * absolute.value)) * (height - top - bottom)
const ticks = computed(() =>
  !dates.value.length
    ? []
    : [...new Set([0, Math.floor((dates.value.length - 1) / 2), dates.value.length - 1])]
        .filter((index) => index >= 0)
        .map((index) => ({ label: dates.value[index], x: x(index) })),
)
const paths = computed(() =>
  filtered.value.map((series, index) => {
    const byDate = new Map(series.records.map((record) => [record.trade_date, record.rank_ic]))
    const segments: Array<Array<{ x: number; y: number; date: string; value: number }>> = []
    let segment: Array<{ x: number; y: number; date: string; value: number }> = []
    for (const [dateIndex, date] of dates.value.entries()) {
      const value = byDate.get(date)
      if (typeof value !== 'number' || !Number.isFinite(value)) {
        if (segment.length) segments.push(segment)
        segment = []
        continue
      }
      segment.push({ x: x(dateIndex), y: y(value), date, value })
    }
    if (segment.length) segments.push(segment)
    return { ...series, color: FACTOR_SERIES_COLORS[index % FACTOR_SERIES_COLORS.length], segments }
  }),
)
</script>

<template>
  <div class="factor-comparison-figure">
    <ul class="factor-chart-legend" aria-label="因子色标">
      <li v-for="series in paths" :key="series.name">
        <i :style="{ background: series.color }" aria-hidden="true" />{{ series.title }}
      </li>
    </ul>
    <div
      ref="chartElement"
      class="factor-series-chart factor-shared-series"
      role="img"
      :aria-label="`${horizon ?? '未选择'} 日各因子每日 RankIC，共享日期轴与数值刻度；缺失值保留断点`"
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
        <g v-for="series in paths" :key="series.name" :data-factor="series.name" :data-horizon="horizon">
          <title>{{ series.title }} · {{ horizon }} 日</title>
          <template v-for="(segment, index) in series.segments" :key="index">
            <polyline
              v-if="segment.length > 1"
              :points="segment.map((point) => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ')"
              class="factor-chart-line"
              :style="{ stroke: series.color }"
            />
            <circle
              v-else
              v-for="point in segment"
              :key="point.date"
              :cx="point.x"
              :cy="point.y"
              r="3"
              :fill="series.color"
            >
              <title>{{ point.date }} · {{ factorMetric(point.value) }}</title>
            </circle>
          </template>
        </g>
        <text
          v-for="tick in ticks"
          :key="tick.label"
          :x="tick.x"
          :y="height - 10"
          :text-anchor="tick.x === left ? 'start' : tick.x === width - right ? 'end' : 'middle'"
          class="factor-chart-axis"
          data-date-tick
        >
          {{ tick.label }}
        </text>
      </svg>
      <div v-if="!values.length" class="factor-chart-empty">所选周期的 RankIC 序列未生成</div>
    </div>
    <p class="factor-analysis-note">
      各因子使用同一 {{ horizon ?? '未选择' }} 日标签周期；日期取实际记录并集，缺失记录保留断点，不补零或插值。
    </p>
  </div>
</template>
