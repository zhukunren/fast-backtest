<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, type ECharts } from '../lib/echarts'
import { isDarkMode } from '../stores/themeStore'
const props = defineProps<{ dates: string[]; series: Array<{ name: string; values: number[]; color: string }> }>()
const element = ref<HTMLElement | null>(null)
let chart: ECharts | null = null,
  observer: ResizeObserver | null = null
function render() {
  if (!element.value) return
  chart ??= init(element.value)
  const ink = isDarkMode.value ? '#aab9c7' : '#62798d'
  chart.setOption(
    {
      animation: false,
      aria: { enabled: true },
      tooltip: { trigger: 'axis', valueFormatter: (v: unknown) => Number(v).toFixed(4) },
      legend: { top: 0, textStyle: { color: ink } },
      grid: { left: 52, right: 20, top: 45, bottom: 60 },
      xAxis: { type: 'category', data: props.dates, boundaryGap: false, axisLabel: { color: ink } },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: ink },
        splitLine: { lineStyle: { color: isDarkMode.value ? '#2d3d4d' : '#edf1f5' } },
      },
      dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 8, height: 18 }],
      series: props.series.map((s) => ({
        type: 'line',
        name: s.name,
        data: s.values,
        showSymbol: false,
        lineStyle: { width: 2, color: s.color },
        itemStyle: { color: s.color },
      })),
    },
    true,
  )
}
watch([() => props.dates, () => props.series, isDarkMode], async () => {
  await nextTick()
  render()
})
onMounted(() => {
  render()
  observer = new ResizeObserver(() => chart?.resize())
  if (element.value) observer.observe(element.value)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>
<template>
  <div ref="element" class="research-line-chart" role="img" aria-label="两次回测共同区间归一化净值对比"></div>
</template>
<style scoped>
.research-line-chart {
  height: 320px;
  min-width: 0;
  width: 100%;
}
@media (max-width: 600px) {
  .research-line-chart {
    height: 265px;
  }
}
</style>
