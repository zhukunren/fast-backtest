<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { use } from 'echarts/core'
import { CandlestickChart, ScatterChart } from 'echarts/charts'
import { init, type ECharts, type EChartsOption } from '../../../lib/echarts'
import { isDarkMode } from '../../../stores/themeStore'
import type { StockHistory } from '../../../api/research'
use([CandlestickChart, ScatterChart])
const props = defineProps<{ data: StockHistory }>()
const element = ref<HTMLElement | null>(null)
let chart: ECharts | null = null,
  observer: ResizeObserver | null = null
function render() {
  if (!element.value) return
  chart ??= init(element.value)
  const ink = isDarkMode.value ? '#aab9c7' : '#62798d'
  const dates = props.data.bars.map((bar) => bar.date)
  const byDate = new Map(props.data.bars.map((bar) => [bar.date, bar]))
  const markers = (side: 'buy' | 'sell') =>
    [...new Set(props.data.executions.filter((item) => item.side === side).map((item) => item.date))]
      .filter((date) => byDate.has(date))
      .map((date) => [date, byDate.get(date)!.ohlc[side === 'buy' ? 2 : 3]])
  const option: EChartsOption = {
    animation: false,
    aria: { enabled: true },
    legend: { data: ['日K', 'B 买入', 'S 卖出'], textStyle: { color: ink }, top: 0 },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params: unknown) => {
        const items = Array.isArray(params) ? (params as Array<{ axisValue?: string }>) : []
        const date = String(items[0]?.axisValue || '')
        const bar = byDate.get(date)
        if (!bar) return date
        const trades = props.data.executions.filter((item) => item.date === date)
        return [
          date,
          `开 ${bar.ohlc[0].toFixed(2)}  收 ${bar.ohlc[1].toFixed(2)}`,
          `高 ${bar.ohlc[3].toFixed(2)}  低 ${bar.ohlc[2].toFixed(2)}`,
          `成交量 ${bar.volume.toLocaleString()}`,
          ...trades.map(
            (item) =>
              `${item.side === 'buy' ? 'B 买入' : 'S 卖出'} ${item.shares ?? '—'} 股 @ ${item.price.toFixed(2)}`,
          ),
        ].join('\n')
      },
    },
    axisPointer: { link: [{ xAxisIndex: [0, 1] }] },
    grid: [
      { left: 58, right: 22, top: 44, height: '55%' },
      { left: 58, right: 22, top: '72%', height: '13%' },
    ],
    xAxis: [0, 1].map((index) => ({
      type: 'category',
      data: dates,
      gridIndex: index,
      boundaryGap: true,
      axisLabel: { show: index === 1, color: ink },
      axisLine: { lineStyle: { color: ink } },
    })),
    yAxis: [
      {
        scale: true,
        axisLabel: { color: ink },
        splitLine: { lineStyle: { color: isDarkMode.value ? '#2d3d4d' : '#edf1f5' } },
      },
      {
        gridIndex: 1,
        scale: true,
        splitNumber: 2,
        axisLabel: { color: ink, formatter: (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(0)}万` : String(v)) },
        splitLine: { show: false },
      },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { type: 'slider', xAxisIndex: [0, 1], bottom: 0, height: 18 },
    ],
    series: [
      {
        name: '日K',
        type: 'candlestick',
        data: props.data.bars.map((bar) => bar.ohlc),
        itemStyle: { color: '#bd615c', color0: '#278b79', borderColor: '#bd615c', borderColor0: '#278b79' },
      },
      {
        name: '成交量',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: props.data.bars.map((bar) => ({
          value: bar.volume,
          itemStyle: { color: bar.ohlc[1] >= bar.ohlc[0] ? '#bd615c80' : '#278b7980' },
        })),
      },
      ...(['buy', 'sell'] as const).map((side) => ({
        name: side === 'buy' ? 'B 买入' : 'S 卖出',
        type: 'scatter' as const,
        data: markers(side),
        symbol: 'triangle',
        symbolRotate: side === 'buy' ? 0 : 180,
        symbolOffset: [0, side === 'buy' ? 12 : -12],
        symbolSize: 12,
        itemStyle: { color: side === 'buy' ? '#bd615c' : '#278b79' },
        label: {
          show: true,
          formatter: side === 'buy' ? 'B' : 'S',
          position: side === 'buy' ? ('bottom' as const) : ('top' as const),
          color: ink,
        },
        z: 8,
      })),
    ],
  }
  chart.setOption(option, true)
}
watch([() => props.data, isDarkMode], async () => {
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
  <div
    ref="element"
    class="stock-price-chart"
    role="img"
    :aria-label="`${data.symbol} 日K、成交量与买卖成交标记`"
  ></div>
</template>
<style scoped>
.stock-price-chart {
  width: 100%;
  height: 400px;
  min-width: 0;
}
@media (max-width: 600px) {
  .stock-price-chart {
    height: 340px;
  }
}
</style>
