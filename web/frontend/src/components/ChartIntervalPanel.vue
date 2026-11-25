<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ScanLine, X, ZoomIn } from '@lucide/vue'
import { computeSliceMetrics, formatPercent, type RangeIndices } from '../utils/chart'

const props = defineProps<{
  dates: string[]
  values: number[]
  baselineValue?: number | null
  range: RangeIndices | null
  status: string
}>()
const emit = defineEmits<{ select: [range: RangeIndices]; current: []; recent: []; zoom: []; clear: []; close: [] }>()
const startDate = ref('')
const endDate = ref('')
const error = ref('')
const dateKey = (value: string) => value.replaceAll('-', '').slice(0, 8)
const inputDate = (value: string | undefined) => {
  const key = dateKey(value || '')
  return /^\d{8}$/.test(key) ? `${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6)}` : ''
}
watch(
  () => [props.range?.startIndex, props.range?.endIndex, props.dates] as const,
  () => {
    if (props.range) {
      startDate.value = inputDate(props.dates[props.range.startIndex])
      endDate.value = inputDate(props.dates[props.range.endIndex])
    }
    error.value = ''
  },
  { immediate: true },
)
const metrics = computed(() =>
  props.range
    ? computeSliceMetrics(props.values, props.range.startIndex, props.range.endIndex, props.baselineValue)
    : null,
)
function applyDates() {
  error.value = ''
  if (!startDate.value || !endDate.value) {
    error.value = '请选择起始日期和截止日期。'
    return
  }
  if (startDate.value >= endDate.value) {
    error.value = '截止日期必须晚于起始日期。'
    return
  }
  const start = props.dates.findIndex((date) => dateKey(date) >= dateKey(startDate.value))
  let end = props.dates.length - 1
  while (end >= 0 && dateKey(props.dates[end]!) > dateKey(endDate.value)) end -= 1
  if (start < 0 || end <= start) {
    error.value = '所选区间至少需要两个有净值记录的交易日。'
    return
  }
  emit('select', { startIndex: start, endIndex: end })
}
</script>

<template>
  <section class="chart-analysis-panel" aria-label="净值区间分析">
    <header class="chart-analysis-heading">
      <div>
        <ScanLine :size="16" aria-hidden="true" /><strong>区间分析</strong><span>拖选、点选两端，或输入日期</span>
      </div>
      <button type="button" aria-label="退出区间分析" @click="emit('close')">
        <X :size="15" aria-hidden="true" />
      </button>
    </header>
    <form class="chart-analysis-form" @submit.prevent="applyDates">
      <label
        >起始日期<input
          v-model="startDate"
          type="date"
          :min="inputDate(dates[0])"
          :max="inputDate(dates.at(-1))"
          aria-label="分析起始日期"
      /></label>
      <span class="chart-analysis-separator">至</span>
      <label
        >截止日期<input
          v-model="endDate"
          type="date"
          :min="inputDate(dates[0])"
          :max="inputDate(dates.at(-1))"
          aria-label="分析截止日期"
      /></label>
      <button type="submit" class="analysis-apply">分析区间</button>
      <div class="chart-analysis-shortcuts">
        <button type="button" @click="emit('current')">当前视野</button
        ><button type="button" @click="emit('recent')">最近20日</button>
      </div>
    </form>
    <p v-if="error" class="chart-analysis-error" role="alert">{{ error }}</p>
    <div v-if="range && metrics" class="chart-analysis-results" role="status" aria-label="区间分析结果">
      <div class="chart-analysis-period">
        <span>{{ dates[range.startIndex] }} — {{ dates[range.endIndex] }}</span>
        <div>
          <button type="button" @click="emit('zoom')"><ZoomIn :size="14" aria-hidden="true" />放大选区</button
          ><button type="button" aria-label="清除分析区间" @click="emit('clear')">清除</button>
        </div>
      </div>
      <dl>
        <div>
          <dt>区间收益</dt>
          <dd :class="metrics.returnRate >= 0 ? 'metric-positive' : 'metric-negative'">
            {{ formatPercent(metrics.returnRate) }}
          </dd>
        </div>
        <div>
          <dt>最大回撤</dt>
          <dd class="metric-negative">{{ formatPercent(metrics.maxDrawdown) }}</dd>
        </div>
        <div>
          <dt>交易日数</dt>
          <dd>{{ range.endIndex - range.startIndex + 1 }}<small>日</small></dd>
        </div>
        <div>
          <dt>首日 → 末日净值</dt>
          <dd class="analysis-value-change">
            {{ values[range.startIndex]?.toFixed(4) }} → {{ values[range.endIndex]?.toFixed(4) }}
          </dd>
        </div>
      </dl>
    </div>
    <p v-else class="chart-analysis-empty">在图中选择两个日期，或输入起止日期后点击“分析区间”。</p>
    <p class="chart-analysis-status" aria-live="polite">
      {{ status || '区间含回测首日时优先使用初始净值，其余区间以所选首日净值为基准。非交易日自动取区间内的交易日。' }}
    </p>
  </section>
</template>
