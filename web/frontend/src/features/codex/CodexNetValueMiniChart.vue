<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init } from '../../lib/echarts'
import type { ECharts, EChartsOption, SeriesOption } from '../../lib/echarts'
import type { NetValuePayload } from '../../types/library'

const props = defineProps<{
  data: NetValuePayload | null
}>()

const chartRef = ref<HTMLDivElement | null>(null)
let chart: ECharts | null = null

const chartData = computed(() => {
  const dates = Array.isArray(props.data?.dates) ? props.data.dates.map(String) : []
  const values = Array.isArray(props.data?.net_value) ? props.data.net_value.map(Number) : []
  const benchmark = Array.isArray(props.data?.benchmark_net_value) ? props.data.benchmark_net_value.map(Number) : []
  const excess = Array.isArray(props.data?.excess_net_value) ? props.data.excess_net_value.map(Number) : []
  const valid = dates.length > 0 && values.length === dates.length
  return {
    dates: valid ? dates : [],
    values: valid ? values : [],
    benchmark: benchmark.length === dates.length ? benchmark : [],
    excess: excess.length === dates.length ? excess : [],
    benchmarkLabel: String(props.data?.benchmark_label || props.data?.benchmark_name || '基准'),
  }
})

const hasData = computed(() => chartData.value.dates.length > 0)

watch(chartData, async () => {
  await nextTick()
  renderChart()
})

onMounted(() => {
  renderChart()
  window.addEventListener('resize', resizeChart)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeChart)
  chart?.dispose()
  chart = null
})

function resizeChart() {
  chart?.resize()
}

function buildOption(): EChartsOption {
  const series: SeriesOption[] = [
    {
      name: '策略净值',
      type: 'line',
      data: chartData.value.values,
      showSymbol: false,
      lineStyle: { width: 2.2, color: '#2563eb' },
      itemStyle: { color: '#2563eb' },
      areaStyle: { color: 'rgba(37, 99, 235, 0.08)' },
    },
  ]
  if (chartData.value.benchmark.length) {
    series.push({
      name: chartData.value.benchmarkLabel,
      type: 'line',
      data: chartData.value.benchmark,
      showSymbol: false,
      lineStyle: { width: 1.5, color: '#64748b' },
      itemStyle: { color: '#64748b' },
    })
  }
  if (chartData.value.excess.length) {
    series.push({
      name: '超额',
      type: 'line',
      data: chartData.value.excess,
      showSymbol: false,
      lineStyle: { width: 1.7, color: '#0f766e' },
      itemStyle: { color: '#0f766e' },
    })
  }
  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15, 23, 42, 0.9)',
      borderColor: 'rgba(148, 163, 184, 0.22)',
      textStyle: { color: '#e2e8f0' },
      valueFormatter: value => {
        const num = Number(value)
        return Number.isFinite(num) ? num.toFixed(4) : '-'
      },
    },
    legend: {
      top: 0,
      left: 6,
      itemWidth: 16,
      itemHeight: 2,
      textStyle: { color: '#64748b', fontSize: 11 },
    },
    grid: { left: 42, right: 12, top: 34, bottom: 32 },
    xAxis: {
      type: 'category',
      data: chartData.value.dates,
      boundaryGap: false,
      axisLabel: { color: '#8494a8', fontSize: 10 },
      axisLine: { lineStyle: { color: '#d9e2ec' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      axisLabel: { color: '#8494a8', fontSize: 10, formatter: (value: number) => Number(value).toFixed(2) },
      splitLine: { lineStyle: { color: '#edf2f8' } },
    },
    dataZoom: [{ type: 'inside' }],
    series,
  }
}

function renderChart() {
  if (!chartRef.value || !hasData.value) {
    chart?.dispose()
    chart = null
    return
  }
  chart = chart ?? init(chartRef.value)
  chart.setOption(buildOption(), true)
}
</script>

<template>
  <div v-if="hasData" ref="chartRef" class="codex-result-chart"></div>
  <div v-else class="codex-result-empty">暂无净值曲线</div>
</template>
