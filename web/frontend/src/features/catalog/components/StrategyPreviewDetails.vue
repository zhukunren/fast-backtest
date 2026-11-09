<script setup lang="ts">
import { computed, onBeforeUnmount, shallowReactive, watch } from 'vue'
import {
  fetchLibraryHoldingsHistory,
  fetchLibraryHoldingsSummary,
  fetchLibraryMetrics,
  fetchLibraryTradeSummary,
} from '../../../api/strategies'
import UserFacingMessage from '../../../components/UserFacingMessage.vue'
import type {
  DailyHoldingRow,
  DailyHoldingsSummary,
  LibraryMetricsResponse,
  StrategyLibraryItem,
} from '../../../types/library'
import { buildHoldingsRowsByStock } from '../../detail/holdingsAggregation'
import { catalogItemState } from '../catalogModel'

const props = defineProps<{ item: StrategyLibraryItem; detailHref: string }>()
const ready = computed(() => catalogItemState(props.item) === 'ready')

function createResource<T>(fetcher: (name: string, signal: AbortSignal) => Promise<T>) {
  const state = shallowReactive<{ data: T | null; loading: boolean; error: string }>({
    data: null,
    loading: false,
    error: '',
  })
  let controller: AbortController | null = null
  function clear() {
    controller?.abort()
    controller = null
    state.data = null
    state.loading = false
    state.error = ''
  }
  async function load() {
    clear()
    if (!ready.value) return
    const request = new AbortController()
    controller = request
    state.loading = true
    try {
      const payload = await fetcher(props.item.name, request.signal)
      if (!request.signal.aborted) state.data = payload
    } catch (error) {
      if (!request.signal.aborted) state.error = error instanceof Error ? error.message : '数据加载失败，请重试。'
    } finally {
      if (!request.signal.aborted) state.loading = false
    }
  }
  return { state, load, clear }
}

function dateKey(value: string) {
  return value.replace(/\D/g, '').slice(0, 8)
}
function displayDate(value: string) {
  const key = dateKey(value)
  return key.length === 8 ? `${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6)}` : value
}
function number(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}
function percent(value: unknown, signed = false) {
  const numeric = number(value)
  return numeric == null ? '—' : `${signed && numeric > 0 ? '+' : ''}${(numeric * 100).toFixed(2)}%`
}
function decimal(value: unknown, digits = 2) {
  return number(value)?.toFixed(digits) ?? '—'
}

interface HoldingsSnapshot {
  date: string
  summary: DailyHoldingsSummary | null
  rows: DailyHoldingRow[]
}
async function fetchSnapshot(name: string, signal: AbortSignal): Promise<HoldingsSnapshot> {
  const payload = await fetchLibraryHoldingsSummary(name, signal)
  const cutoff = dateKey(
    props.item.cache_actual_end_time ||
      props.item.evaluation_window?.end_time ||
      props.item.evaluation_window?.end ||
      '',
  )
  const dates = [...payload.dates].filter((date) => !cutoff || dateKey(date) <= cutoff).sort()
  const date = dates.at(-1) || ''
  const summary = payload.summary_by_date[date] || null
  if (!date) return { date, summary, rows: [] }
  // The summary's latest_date is the last NONEMPTY snapshot, which may precede a fully liquidated day.
  if (summary?.holding_count === 0 || summary?.position_value === 0) return { date, summary, rows: [] }
  if (date === payload.latest_date && !payload.summary.latest_preview_truncated) {
    return { date, summary, rows: payload.latest_holdings_preview }
  }
  const history = await fetchLibraryHoldingsHistory(name, signal)
  return { date, summary: history.summary_by_date[date] || summary, rows: history.holdings_by_date[date] || [] }
}

const { state: metrics, load: loadMetrics, clear: clearMetrics } = createResource(fetchLibraryMetrics)
const { state: holdings, load: loadHoldings, clear: clearHoldings } = createResource(fetchSnapshot)
const { state: signals, load: loadSignals, clear: clearSignals } = createResource(fetchLibraryTradeSummary)

watch(
  () => [props.item.name, props.item.cache_generation_id, props.item.timestamp, ready.value],
  () => {
    void loadMetrics()
    void loadHoldings()
    void loadSignals()
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  clearMetrics()
  clearHoldings()
  clearSignals()
})

const metricCards = computed(() => {
  const data: LibraryMetricsResponse = metrics.data || {}
  const value = (key: keyof LibraryMetricsResponse, fallback?: number | null) => data[key] ?? fallback
  const drawdown = number(value('max_drawdown', props.item.max_drawdown))
  return [
    { label: '累计收益', value: percent(value('cum_return', props.item.cum_return), true) },
    { label: '年化收益', value: percent(value('ann_return', props.item.ann_return), true) },
    {
      label: '最大回撤',
      value: percent(drawdown == null ? null : -Math.abs(drawdown)),
    },
    { label: 'Sharpe 比率', value: decimal(value('sharpe', props.item.sharpe)) },
    { label: 'Calmar 比率', value: decimal(value('calmar', props.item.calmar)) },
    { label: '胜率', value: percent(value('win_rate', props.item.win_rate)) },
    { label: '盈亏比', value: decimal(data.profit_loss_ratio) },
    { label: '利润因子', value: decimal(data.profit_factor) },
    { label: '交易笔数', value: decimal(value('total_trades', props.item.trade_count), 0) },
    { label: '每笔平均收益', value: percent(data.avg_trade_return, true) },
    { label: '平均持仓天数', value: decimal(data.avg_holding_days, 1) },
    { label: '回撤修复天数', value: decimal(data.max_dd_recovery_days, 0) },
  ]
})
const stockRows = computed(() => {
  const snapshot = holdings.data
  if (!snapshot) return []
  const asset = number(snapshot.summary?.asset)
  return buildHoldingsRowsByStock(snapshot.rows)
    .map((row) => {
      const complete = snapshot.rows
        .filter((source) => source.code?.trim() === row.code)
        .every((source) => number(source.holding_value) != null)
      const value = number(row.holding_value)
      const ratio = complete && asset != null && asset > 0 && value != null ? value / asset : null
      return { ...row, ratio }
    })
    .sort((a, b) => (b.ratio ?? -Infinity) - (a.ratio ?? -Infinity) || String(a.code).localeCompare(String(b.code)))
})
const holdingsToday = computed(() => {
  const today = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
  return dateKey(holdings.data?.date || '') === dateKey(today)
})
const signalCards = computed(() =>
  (['buy', 'sell'] as const).map((kind) => ({
    kind,
    title: kind === 'buy' ? '买入信号' : '卖出信号',
    data: signals.data?.latest_signals?.[kind],
  })),
)
</script>

<template>
  <section class="strategy-preview-details" aria-label="策略绩效与持仓信号">
    <p v-if="!ready" class="preview-details-empty">暂无可用回测结果，回测完成后可查看绩效、持仓及买卖信号。</p>
    <template v-else>
      <section class="preview-performance" aria-label="更多绩效指标" :aria-busy="metrics.loading">
        <header class="preview-details-heading">
          <h3>绩效指标</h3>
          <span v-if="metrics.loading" role="status">正在加载…</span>
        </header>
        <div v-if="metrics.error" class="preview-details-error" role="alert">
          <UserFacingMessage :message="metrics.error" /><button type="button" @click="loadMetrics">重试指标</button>
        </div>
        <dl class="preview-performance-grid">
          <div v-for="card in metricCards" :key="card.label">
            <dt>{{ card.label }}</dt>
            <dd>{{ card.value }}</dd>
          </div>
        </dl>
      </section>
      <div class="preview-trading-grid">
        <section class="preview-holdings" aria-label="当前持仓" :aria-busy="holdings.loading">
          <header class="preview-details-heading">
            <h3>{{ holdingsToday ? '今日持仓' : '最新持仓' }}</h3>
            <time v-if="holdings.data?.date">{{ displayDate(holdings.data.date) }}</time>
          </header>
          <p v-if="holdings.loading" class="preview-details-empty" role="status">正在加载持仓…</p>
          <div v-else-if="holdings.error" class="preview-details-error" role="alert">
            <UserFacingMessage :message="holdings.error" /><button type="button" @click="loadHoldings">重试持仓</button>
          </div>
          <template v-else-if="holdings.data?.date">
            <p class="preview-details-note">
              {{ holdingsToday ? '当日回测快照' : '历史回测快照，非今日实时持仓' }} · 仓位占账户总资产
            </p>
            <div v-if="stockRows.length" class="preview-holdings-table-scroll">
              <table class="preview-holdings-table">
                <thead>
                  <tr>
                    <th scope="col">持仓股票</th>
                    <th scope="col">买入价</th>
                    <th scope="col">最新价</th>
                    <th scope="col">仓位</th>
                    <th scope="col">浮动盈亏</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in stockRows" :key="row.code">
                    <td>
                      <strong>{{ row.name || row.code }}</strong
                      ><code v-if="row.name">{{ row.code }}</code>
                    </td>
                    <td>{{ decimal(row.cost_price, 2) }}</td>
                    <td>{{ decimal(row.close, 2) }}</td>
                    <td class="preview-stock-weight">{{ percent(row.ratio) }}</td>
                    <td :class="(row.unrealized_pnl_pct ?? 0) >= 0 ? 'metric-positive' : 'metric-negative'">
                      {{ percent(row.unrealized_pnl_pct, true) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else class="preview-details-empty">该交易日空仓</p>
          </template>
          <p v-else class="preview-details-empty">暂无持仓数据</p>
        </section>
        <section class="preview-signals" aria-label="买卖信号" :aria-busy="signals.loading">
          <header class="preview-details-heading">
            <h3>买卖信号</h3>
            <span>最近一次买入 / 卖出</span>
          </header>
          <p v-if="signals.loading" class="preview-details-empty" role="status">正在加载信号…</p>
          <div v-else-if="signals.error" class="preview-details-error" role="alert">
            <UserFacingMessage :message="signals.error" /><button type="button" @click="loadSignals">重试信号</button>
          </div>
          <p v-else-if="signals.data?.latest_signals?.missing_code" class="preview-details-empty">
            交易记录缺少股票代码，无法展示信号。
          </p>
          <div v-else class="preview-signal-grid">
            <article v-for="card in signalCards" :key="card.kind" class="preview-signal-card" :class="card.kind">
              <header>
                <h4>{{ card.title }}</h4>
                <time v-if="card.data?.date">
                  {{ signals.data?.latest_signals_date_kind === 'trade' ? '交易日' : '信号日' }}
                  {{ displayDate(card.data.date) }}
                </time>
              </header>
              <ul v-if="card.data?.items.length">
                <li v-for="stock in card.data.items" :key="stock.code">
                  <strong>{{ stock.name || stock.code }}</strong
                  ><code v-if="stock.name">{{ stock.code }}</code>
                </li>
              </ul>
              <p v-else class="preview-details-empty">暂无{{ card.title }}</p>
            </article>
          </div>
        </section>
      </div>
      <a class="preview-details-link" :href="detailHref">查看完整绩效、持仓与交易记录 ↗</a>
    </template>
  </section>
</template>

<style scoped>
.strategy-preview-details {
  margin-top: 20px;
  min-width: 0;
  color: var(--ui-text);
  font-size: var(--ui-font-size-meta, 12px);
}
.preview-details-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}
.preview-details-heading h3 {
  margin: 0;
  color: var(--ui-text);
  font-size: var(--ui-font-size-body, 14px);
  font-weight: 600;
}
.preview-details-heading :is(span, time),
.preview-details-note {
  color: var(--ui-text-muted);
  font-size: var(--ui-font-size-meta, 12px);
}
.preview-performance-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px 20px;
  margin: 0;
}
.preview-performance-grid dt {
  color: var(--ui-text-muted);
}
.preview-performance-grid dd {
  margin: 4px 0 0;
  font-size: var(--ui-font-size-title, 16px);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.preview-trading-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 24px;
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid var(--ui-border);
}
.preview-details-note {
  margin: 0 0 12px;
  line-height: 1.6;
}
.preview-holdings-table {
  width: 100%;
  min-width: 520px;
  border-collapse: collapse;
  font-variant-numeric: tabular-nums;
}
.preview-holdings-table-scroll {
  max-width: 100%;
  overflow-x: auto;
}
.preview-holdings-table :is(th, td) {
  padding: 10px 6px;
  text-align: right;
  border-bottom: 1px solid var(--ui-border-subtle);
}
.preview-holdings-table :is(th, td):first-child {
  padding-left: 0;
  text-align: left;
}
.preview-holdings-table th {
  color: var(--ui-text-muted);
  font-weight: 400;
  white-space: nowrap;
}
.preview-holdings-table strong,
.preview-signal-card strong {
  font-weight: 500;
  overflow-wrap: anywhere;
}
.preview-holdings-table code,
.preview-signal-card code {
  display: block;
  color: var(--ui-text-faint);
  font: 11px/1.6 var(--ui-font-mono);
}
.preview-stock-weight {
  font-weight: 600;
  white-space: nowrap;
}
.preview-signal-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.preview-signal-card {
  padding: 12px;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-xs);
  background: var(--ui-surface);
}
.preview-signal-card header {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  justify-content: space-between;
  align-items: baseline;
}
.preview-signal-card h4 {
  margin: 0;
  font-size: inherit;
  font-weight: 600;
}
.preview-signal-card.buy h4 {
  color: var(--ui-market-up);
}
.preview-signal-card.sell h4 {
  color: var(--ui-market-down);
}
.preview-signal-card time {
  color: var(--ui-text-muted);
}
.preview-signal-card ul {
  display: grid;
  gap: 10px;
  max-height: 240px;
  overflow-y: auto;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.preview-details-empty {
  margin: 12px 0;
  color: var(--ui-text-muted);
  line-height: 1.7;
}
.preview-details-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  color: var(--ui-danger);
}
.preview-details-error button {
  min-height: 32px;
  padding: 4px 10px;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-xs);
  background: var(--ui-surface);
  color: var(--ui-primary);
  font: inherit;
  cursor: pointer;
}
.preview-details-link {
  display: inline-block;
  margin-top: 20px;
  color: var(--ui-primary);
}
@media (max-width: 1100px) {
  .preview-trading-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
  }
}
@media (max-width: 600px) {
  .preview-performance-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
  }
}
</style>
