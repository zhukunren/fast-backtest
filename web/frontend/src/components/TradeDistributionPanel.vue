<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init } from '../lib/echarts'
import type { ECharts, EChartsOption } from '../lib/echarts'

interface Trade {
  stock_code: string
  stock_name: string
  entry_date: string
  exit_date: string
  holding_days: number
  return_rate: number
}

const props = defineProps<{
  trades: Trade[] | null
}>()

const chartRef = ref<HTMLDivElement | null>(null)
const viewMode = ref<'month' | 'weekday' | 'holding_days'>('month')

let chart: ECharts | null = null

const processedData = computed(() => {
  if (!Array.isArray(props.trades) || !props.trades.length) return null

  const trades = props.trades.filter(t => t.entry_date && t.exit_date)
  if (!trades.length) return null

  return {
    byMonth: computeMonthDistribution(trades),
    byWeekday: computeWeekdayDistribution(trades),
    byHoldingDays: computeHoldingDaysDistribution(trades),
  }
})

const hasData = computed(() => processedData.value !== null)

function parseTradeDate(value: string): Date | null {
  const text = String(value || '').trim()
  if (!text) return null
  const normalized = /^\d{8}$/.test(text)
    ? `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
    : text.slice(0, 10)
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

function formatMonthKey(value: string): string {
  const date = parseTradeDate(value)
  if (!date) return String(value || '').trim().slice(0, 7)
  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  return `${year}-${month}`
}

function computeMonthDistribution(trades: Trade[]) {
  const monthMap = new Map<string, { count: number; avgReturn: number; totalReturn: number }>()

  trades.forEach(t => {
    const month = formatMonthKey(t.entry_date)
    if (!month) return
    const current = monthMap.get(month) || { count: 0, avgReturn: 0, totalReturn: 0 }
    current.count++
    current.totalReturn += t.return_rate || 0
    monthMap.set(month, current)
  })

  const data = Array.from(monthMap.entries())
    .map(([month, stats]) => ({
      month,
      count: stats.count,
      avgReturn: stats.totalReturn / stats.count,
    }))
    .sort((a, b) => a.month.localeCompare(b.month))

  return data
}

function computeWeekdayDistribution(trades: Trade[]) {
  const weekdayNames = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
  const weekdayMap = new Map<number, { count: number; totalReturn: number }>()

  trades.forEach(t => {
    const date = parseTradeDate(t.entry_date)
    if (!date) return
    const weekday = date.getDay()
    const current = weekdayMap.get(weekday) || { count: 0, totalReturn: 0 }
    current.count++
    current.totalReturn += t.return_rate || 0
    weekdayMap.set(weekday, current)
  })

  return weekdayNames.map((name, index) => {
    const stats = weekdayMap.get(index) || { count: 0, totalReturn: 0 }
    return {
      weekday: name,
      count: stats.count,
      avgReturn: stats.count > 0 ? stats.totalReturn / stats.count : 0,
    }
  })
}

function computeHoldingDaysDistribution(trades: Trade[]) {
  const buckets = [
    { label: '1天', min: 1, max: 1 },
    { label: '2-3天', min: 2, max: 3 },
    { label: '4-7天', min: 4, max: 7 },
    { label: '8-15天', min: 8, max: 15 },
    { label: '16-30天', min: 16, max: 30 },
    { label: '31-60天', min: 31, max: 60 },
    { label: '60天+', min: 61, max: Infinity },
  ]

  const bucketMap = new Map<string, { count: number; totalReturn: number }>()

  trades.forEach(t => {
    const days = t.holding_days || 0
    const bucket = buckets.find(b => days >= b.min && days <= b.max)
    if (!bucket) return

    const current = bucketMap.get(bucket.label) || { count: 0, totalReturn: 0 }
    current.count++
    current.totalReturn += t.return_rate || 0
    bucketMap.set(bucket.label, current)
  })

  return buckets.map(b => {
    const stats = bucketMap.get(b.label) || { count: 0, totalReturn: 0 }
    return {
      label: b.label,
      count: stats.count,
      avgReturn: stats.count > 0 ? stats.totalReturn / stats.count : 0,
    }
  })
}

watch(processedData, async () => {
  await nextTick()
  renderChart()
})

watch(viewMode, () => {
  renderChart()
})

onMounted(() => {
  renderChart()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  disposeChart()
})

function handleResize() {
  chart?.resize()
}

function disposeChart() {
  chart?.dispose()
  chart = null
}

function buildOption(): EChartsOption {
  if (!processedData.value) return {}

  let xData: string[] = []
  let countData: number[] = []
  let returnData: number[] = []

  if (viewMode.value === 'month') {
    const data = processedData.value.byMonth
    xData = data.map(d => d.month)
    countData = data.map(d => d.count)
    returnData = data.map(d => d.avgReturn * 100)
  } else if (viewMode.value === 'weekday') {
    const data = processedData.value.byWeekday
    xData = data.map(d => d.weekday)
    countData = data.map(d => d.count)
    returnData = data.map(d => d.avgReturn * 100)
  } else {
    const data = processedData.value.byHoldingDays
    xData = data.map(d => d.label)
    countData = data.map(d => d.count)
    returnData = data.map(d => d.avgReturn * 100)
  }

  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15, 23, 42, 0.88)',
      borderColor: 'rgba(148, 163, 184, 0.24)',
      textStyle: { color: '#e2e8f0' },
      axisPointer: { type: 'shadow' },
    },
    legend: {
      top: 0,
      textStyle: { color: '#586a80' },
    },
    grid: { left: 56, right: 56, top: 50, bottom: 60 },
    xAxis: {
      type: 'category',
      data: xData,
      axisLabel: { color: '#8494a8', rotate: viewMode.value === 'month' ? 45 : 0 },
      axisLine: { lineStyle: { color: '#d9e2ec' } },
    },
    yAxis: [
      {
        type: 'value',
        name: '交易次数',
        position: 'left',
        axisLabel: { color: '#8494a8' },
        splitLine: { lineStyle: { color: '#edf2f8' } },
      },
      {
        type: 'value',
        name: '平均收益率 (%)',
        position: 'right',
        axisLabel: { color: '#8494a8', formatter: '{value}%' },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '交易次数',
        type: 'bar',
        yAxisIndex: 0,
        data: countData,
        itemStyle: { color: '#3b82f6' },
        barMaxWidth: 40,
      },
      {
        name: '平均收益率',
        type: 'line',
        yAxisIndex: 1,
        data: returnData,
        lineStyle: { width: 2, color: '#10b981' },
        itemStyle: { color: '#10b981' },
        symbol: 'circle',
        symbolSize: 6,
      },
    ],
  }
}

function renderChart() {
  if (!chartRef.value || !hasData.value) {
    disposeChart()
    return
  }

  const instance = chart ?? init(chartRef.value)
  chart = instance
  instance.setOption(buildOption(), true)
}
</script>

<template>
  <section class="panel">
    <header class="panel-head">
      <div>
        <h2 class="panel-title">交易分布分析</h2>
        <p class="panel-note">按不同维度统计交易次数和平均收益率</p>
      </div>
      <div class="detail-toolbar">
        <div class="range-chip-group">
          <button
            class="toolbar-btn"
            type="button"
            :class="{ active: viewMode === 'month' }"
            @click="viewMode = 'month'"
          >
            按月份
          </button>
          <button
            class="toolbar-btn"
            type="button"
            :class="{ active: viewMode === 'weekday' }"
            @click="viewMode = 'weekday'"
          >
            按星期
          </button>
          <button
            class="toolbar-btn"
            type="button"
            :class="{ active: viewMode === 'holding_days' }"
            @click="viewMode = 'holding_days'"
          >
            按持仓天数
          </button>
        </div>
      </div>
    </header>

    <div v-if="!hasData" class="empty-state detail-chart-empty">暂无交易数据</div>
    <div v-else ref="chartRef" class="distribution-chart"></div>
  </section>
</template>

<style scoped>
.distribution-chart {
  width: 100%;
  height: 420px;
}
</style>
