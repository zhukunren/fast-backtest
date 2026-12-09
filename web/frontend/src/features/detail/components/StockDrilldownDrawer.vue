<script setup lang="ts">
import WorkspaceDialogHeading from '../../../components/WorkspaceDialogHeading.vue'
import UserFacingMessage from '../../../components/UserFacingMessage.vue'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, RefreshCw, X } from '@lucide/vue'
import { fetchStockHistory, type StockHistory } from '../../../api/research'
import type { StockSelection } from '../stockDrilldown'
const StockPriceChart = defineAsyncComponent(() => import('./StockPriceChart.vue'))
const props = defineProps<{ name: string; selection: StockSelection | null }>()
const emit = defineEmits<{ close: []; ask: [] }>()
const panel = ref<HTMLElement | null>(null),
  closeButton = ref<HTMLButtonElement | null>(null)
const loading = ref(false),
  error = ref(''),
  data = ref<StockHistory | null>(null)
const start = ref(''),
  end = ref(''),
  selectedRange = ref(180)
let controller: AbortController | null = null,
  returnFocus: HTMLElement | null = null,
  previousOverflow = ''
const basis = computed(
  () =>
    ({ source_native: '行情源原始口径', qfq: '前复权', hfq: '后复权', none: '不复权' })[
      data.value?.price_adjustment || ''
    ] || '价格口径未记录',
)
const unmatched = computed(() => {
  const dates = new Set(data.value?.bars.map((item) => item.date))
  return data.value?.executions.filter((item) => !dates.has(item.date)).length || 0
})
function setRange(days: number) {
  selectedRange.value = days
  const anchor = props.selection?.date || ''
  const parsed = new Date(`${anchor}T00:00:00Z`)
  if (!Number.isFinite(parsed.getTime())) {
    error.value = '记录缺少有效日期，请在下方选择行情区间。'
    return
  }
  const first = new Date(parsed),
    last = new Date(parsed)
  first.setUTCDate(first.getUTCDate() - days)
  last.setUTCDate(last.getUTCDate() + 30)
  start.value = first.toISOString().slice(0, 10)
  end.value = last.toISOString().slice(0, 10)
  void load()
}
async function load() {
  controller?.abort()
  data.value = null
  error.value = ''
  loading.value = false
  if (!props.selection?.generation) {
    error.value = '此记录缺少回测版本，请刷新策略后重试。'
    return
  }
  if (!start.value || !end.value || start.value > end.value) {
    error.value = '请选择有效的起止日期。'
    return
  }
  const current = new AbortController()
  controller = current
  loading.value = true
  try {
    const result = await fetchStockHistory(
      props.name,
      props.selection.generation,
      props.selection.symbol,
      start.value,
      end.value,
      current.signal,
    )
    if (!current.signal.aborted) data.value = result
  } catch (reason) {
    if (!current.signal.aborted) error.value = reason instanceof Error ? reason.message : '行情加载失败'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
function submitDateRange() {
  selectedRange.value = 0
  void load()
}
function release() {
  controller?.abort()
  document.body.style.overflow = previousOverflow
  if (returnFocus?.isConnected) returnFocus.focus()
}
watch(
  () => props.selection,
  async (selection, previous) => {
    if (!selection) {
      if (previous) release()
      return
    }
    if (!previous) {
      returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
    }
    setRange(180)
    await nextTick()
    closeButton.value?.focus()
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  if (props.selection) release()
  else controller?.abort()
})
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    emit('close')
    return
  }
  if (event.key !== 'Tab') return
  const nodes = Array.from(
    panel.value?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select, [tabindex="0"]') ||
      [],
  )
  if (event.shiftKey && document.activeElement === nodes[0]) {
    event.preventDefault()
    nodes.at(-1)?.focus()
  } else if (!event.shiftKey && document.activeElement === nodes.at(-1)) {
    event.preventDefault()
    nodes[0]?.focus()
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="selection" class="stock-drawer-backdrop" @mousedown.self="emit('close')">
      <section
        ref="panel"
        class="stock-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="stock-drawer-title"
        @keydown="keydown"
      >
        <WorkspaceDialogHeading
          caption="个股交易复盘"
          :title="selection.symbol"
          title-id="stock-drawer-title"
          :icon="ArrowUpRight"
          :description="'定位日期 ' + (selection.date || '未记录') + ' · 当前策略的回测成交'"
        >
          <button ref="closeButton" type="button" aria-label="关闭个股复盘" @click="emit('close')">
            <X :size="20" />
          </button>
        </WorkspaceDialogHeading>
        <div class="stock-drawer-body">
          <button class="secondary-btn" type="button" @click="emit('ask')">询问 AI：这笔交易与持仓</button>
          <div class="stock-range-chips" role="group" aria-label="行情观察区间">
            <button
              v-for="days in [90, 180, 365]"
              :key="days"
              type="button"
              :aria-pressed="selectedRange === days"
              @click="setRange(days)"
            >
              {{ days === 90 ? '前3个月' : days === 180 ? '前6个月' : '前1年' }}</button
            ><span>并展示定位日后 30 天</span>
          </div>
          <form class="stock-date-form" @submit.prevent="submitDateRange">
            <label>起始日期<input v-model="start" type="date" aria-label="K线起始日期" /></label
            ><label>截止日期<input v-model="end" type="date" aria-label="K线截止日期" /></label
            ><button type="submit" class="secondary-btn">查看区间</button>
          </form>
          <div v-if="loading" class="stock-drawer-feedback" role="status">
            <span class="strategy-data-spinner"></span>正在载入日K与成交…
          </div>
          <div v-else-if="error" class="stock-drawer-feedback" role="alert">
            <p><UserFacingMessage :message="error" /></p>
            <button type="button" class="secondary-btn" @click="load"><RefreshCw :size="14" />重试</button>
          </div>
          <template v-else-if="data">
            <div class="stock-data-caption">
              <span>{{ basis }} · 日线</span><span>行情截至 {{ data.data_as_of || '未记录' }}</span>
            </div>
            <StockPriceChart v-if="data.bars.length" :data="data" />
            <div v-else class="stock-drawer-feedback">
              本地行情在此区间没有该标的日K。可调整日期，已有成交记录仍列在下方。
            </div>
            <p class="stock-chart-note">
              B 为买入，S 为卖出；标记位于当日 K
              线上下方，悬停查看逐笔成交价。行情使用当前本地数据，未确认与历史回测同版；不将标记位置解释为成交价格。成交量沿用行情源单位。
            </p>
            <p v-if="unmatched" class="stock-chart-note">{{ unmatched }} 笔成交对应日期暂无行情，已保留在下表。</p>
            <div class="stock-trades-heading">
              <h3>区间成交</h3>
              <span>{{ data.executions.length }} 笔 · 仅已成交记录</span>
            </div>
            <div v-if="data.executions.length" class="stock-trades-table" tabindex="0" aria-label="个股区间成交记录">
              <table>
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>方向</th>
                    <th>成交价</th>
                    <th>股数</th>
                    <th>来源</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(item, index) in data.executions" :key="index">
                    <td>{{ item.date }}</td>
                    <td>
                      <span class="stock-side" :class="item.side">{{ item.side === 'buy' ? 'B 买入' : 'S 卖出' }}</span>
                    </td>
                    <td>{{ item.price.toFixed(2) }}</td>
                    <td>{{ item.shares?.toLocaleString() ?? '—' }}</td>
                    <td>{{ item.source }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else class="stock-chart-note">当前区间没有该策略对该标的的实际成交。</p>
            <details class="stock-result-identity">
              <summary>回测版本</summary>
              <code>{{ data.generation_id }}</code>
              <p>与打开此抽屉的表格记录属于同一回测。</p>
            </details>
          </template>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.stock-drawer-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1600;
  background: rgba(16, 29, 43, 0.32);
  display: flex;
  justify-content: flex-end;
  backdrop-filter: blur(2px);
}
.stock-drawer {
  width: min(820px, 94vw);
  height: 100dvh;
  display: flex;
  flex-direction: column;
  background: var(--ui-surface);
  color: var(--ui-text);
  box-shadow: -12px 0 60px #0002;
  animation: drawer-enter 0.18s ease-out;
}
.stock-drawer-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  padding: 24px 28px 20px;
  border-bottom: 1px solid var(--ui-border);
}
.stock-drawer-heading p {
  display: flex;
  gap: 6px;
  align-items: center;
  margin: 0 0 7px;
  color: var(--ui-primary);
  font-size: 12px;
}
.stock-drawer-heading h2 {
  margin: 0 0 8px;
  font-size: 26px;
  letter-spacing: 0.02em;
  font-weight: 500;
}
.stock-drawer-heading span {
  font-size: 12px;
  color: var(--ui-text-faint);
}
.stock-drawer-heading > button {
  padding: 7px;
  border: 0;
  border-radius: 4px;
  color: inherit;
  background: transparent;
  cursor: pointer;
}
.stock-drawer-body {
  overflow-y: auto;
  padding: 20px 28px 32px;
  min-height: 0;
}
.stock-range-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.stock-range-chips button {
  font-size: 12px;
  border: 1px solid var(--ui-border);
  border-radius: 4px;
  padding: 7px 12px;
  background: transparent;
  color: inherit;
  cursor: pointer;
}
.stock-range-chips button[aria-pressed='true'] {
  color: var(--ui-primary);
  border-color: var(--ui-primary);
  background: color-mix(in srgb, var(--ui-primary) 6%, var(--ui-surface));
}
.stock-range-chips > span {
  font-size: 11px;
  color: var(--ui-text-faint);
}
.stock-date-form {
  display: flex;
  align-items: end;
  gap: 12px;
  margin: 18px 0;
}
.stock-date-form label {
  display: grid;
  gap: 6px;
  font-size: 11px;
  color: var(--ui-text-faint);
  min-width: 0;
}
.stock-date-form input {
  background: var(--ui-surface);
  color: var(--ui-text);
  border: 1px solid var(--ui-border);
  border-radius: 4px;
  padding: 8px;
  font: inherit;
  min-width: 0;
}
.stock-drawer-feedback {
  padding: 70px 12px;
  text-align: center;
  font-size: 13px;
  line-height: 1.8;
  color: var(--ui-text-faint);
}
.stock-data-caption {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--ui-text-faint);
  padding: 8px 0 14px;
  gap: 8px;
}
.stock-chart-note {
  font-size: 12px;
  line-height: 1.8;
  color: var(--ui-text-faint);
  margin: 14px 0;
}
.stock-trades-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 25px;
}
.stock-trades-heading h3 {
  font-size: 14px;
  font-weight: 500;
}
.stock-trades-heading span {
  font-size: 11px;
  color: var(--ui-text-faint);
}
.stock-trades-table {
  overflow: auto;
  max-height: 320px;
  border: 1px solid var(--ui-border);
  border-radius: 6px;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  white-space: nowrap;
}
th,
td {
  padding: 11px 12px;
  text-align: right;
  border-bottom: 1px solid var(--ui-border);
}
th {
  position: sticky;
  top: 0;
  background: var(--ui-surface);
  font-weight: 400;
  color: var(--ui-text-faint);
}
th:first-child,
td:first-child {
  text-align: left;
}
.stock-side {
  padding: 3px 6px;
  border-radius: 3px;
  font-size: 11px;
}
.stock-side.buy {
  color: #bd615c;
  background: #bd615c12;
}
.stock-side.sell {
  color: #278b79;
  background: #278b7912;
}
.stock-result-identity {
  margin-top: 22px;
  font-size: 11px;
  color: var(--ui-text-faint);
}
.stock-result-identity summary {
  cursor: pointer;
  margin-bottom: 10px;
}
.stock-result-identity code {
  overflow-wrap: anywhere;
}
button:focus-visible,
input:focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 3px;
}
@keyframes drawer-enter {
  from {
    transform: translateX(20px);
    opacity: 0.5;
  }
  to {
    transform: translateX(0);
    opacity: 1;
  }
}
@media (prefers-reduced-motion: reduce) {
  .stock-drawer {
    animation: none;
  }
}
@media (max-width: 600px) {
  .stock-drawer {
    width: 100vw;
  }
  .stock-drawer-heading {
    padding: 18px;
  }
  .stock-drawer-body {
    padding: 16px;
  }
  .stock-date-form {
    flex-wrap: wrap;
  }
  .stock-date-form label {
    flex: 1;
  }
  .stock-date-form input {
    width: 100%;
    box-sizing: border-box;
  }
  .stock-data-caption {
    flex-wrap: wrap;
  }
}
</style>
