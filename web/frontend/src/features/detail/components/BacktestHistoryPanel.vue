<script setup lang="ts">
import UserFacingMessage from '../../../components/UserFacingMessage.vue'
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue'
import { ChevronDown, History, RefreshCw } from '@lucide/vue'
import {
  fetchGeneration,
  fetchGenerationHistory,
  type GenerationDetail,
  type GenerationHistory,
} from '../../../api/research'
import { compareHistory } from '../historyComparison'
import { formatPercent } from '../../../utils/chart'
const ResearchLineChart = defineAsyncComponent(() => import('../../../components/ResearchLineChart.vue'))
const props = defineProps<{ name: string; revision?: string }>()
const expanded = ref(false),
  loading = ref(false),
  comparing = ref(false),
  error = ref('')
const history = ref<GenerationHistory | null>(null),
  leftId = ref(''),
  rightId = ref('')
const pair = ref<[GenerationDetail, GenerationDetail] | null>(null)
let listController: AbortController | null = null,
  pairController: AbortController | null = null
const comparison = computed(() => (pair.value ? compareHistory(...pair.value) : null))
const chartSeries = computed(() =>
  comparison.value
    ? [
        { name: 'A · 参考版本', values: comparison.value.left.values, color: '#8397a7' },
        { name: 'B · 对照版本', values: comparison.value.right.values, color: '#257f86' },
      ]
    : [],
)
const available = computed(() => history.value?.items.filter((item) => item.status === 'available') || [])
const displayValue = (value: unknown) =>
  value == null
    ? '未记录'
    : typeof value === 'boolean'
      ? value
        ? '开启'
        : '关闭'
      : typeof value === 'object'
        ? JSON.stringify(value)
        : String(value)
const parameterNames: Record<string, string> = {
  'backtest.start_time': '回测起始日',
  'backtest.end_time': '回测截止日',
  'backtest.benchmark_code': '基准代码',
  'backtest.universe_prefixes': '股票池前缀',
  'portfolio.engine': '组合引擎',
  'portfolio.max_positions': '最大持仓数量',
  'portfolio.initial_capital': '初始资金',
  'portfolio.max_single_position_pct': '单标的仓位上限',
  'transaction_cost.commission_rate': '佣金率',
  'transaction_cost.slippage_bps': '滑点（基点）',
  'transaction_cost.stamp_duty_rate': '印花税率',
  'risk_control.warn_dd': '回撤预警阈值',
  'risk_control.danger_dd': '回撤危险阈值',
  'risk_control.lock_dd': '回撤锁定阈值',
}
function label(item: GenerationHistory['items'][number]) {
  return `${item.timestamp?.replace('T', ' ') || '时间未记录'}${item.generation_id === history.value?.current ? ' · 当前' : ''} · ${item.start} → ${item.end}`
}
async function load() {
  listController?.abort()
  pairController?.abort()
  pair.value = null
  const controller = new AbortController()
  listController = controller
  loading.value = true
  error.value = ''
  try {
    const result = await fetchGenerationHistory(props.name, controller.signal)
    if (controller.signal.aborted) return
    history.value = result
    const items = result.items.filter((item) => item.status === 'available')
    let displayedIndex = items.findIndex((item) => item.generation_id === (props.revision || result.current))
    if (displayedIndex < 0 && !props.revision) displayedIndex = 0
    rightId.value = items[displayedIndex]?.generation_id || ''
    leftId.value = rightId.value ? items[displayedIndex + 1]?.generation_id || '' : ''
    await compare()
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '历史回测加载失败'
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}
async function compare() {
  pairController?.abort()
  pair.value = null
  error.value = ''
  comparing.value = false
  if (!leftId.value || !rightId.value || leftId.value === rightId.value) return
  const controller = new AbortController()
  pairController = controller
  comparing.value = true
  try {
    const results = await Promise.all([
      fetchGeneration(props.name, leftId.value, controller.signal),
      fetchGeneration(props.name, rightId.value, controller.signal),
    ])
    if (!controller.signal.aborted) pair.value = results
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '版本对比加载失败'
  } finally {
    if (!controller.signal.aborted) comparing.value = false
  }
}
function toggle() {
  expanded.value = !expanded.value
  if (expanded.value && !history.value) void load()
}
watch(
  () => [props.name, props.revision],
  () => {
    history.value = null
    pair.value = null
    listController?.abort()
    pairController?.abort()
    if (expanded.value) void load()
  },
)
onBeforeUnmount(() => {
  listController?.abort()
  pairController?.abort()
})
</script>

<template>
  <section class="backtest-history">
    <button class="history-heading" type="button" :aria-expanded="expanded" @click="toggle">
      <span><History :size="17" /><strong>回测历史</strong><small>查看两次回测之间的变化</small></span
      ><ChevronDown :size="17" :class="{ rotated: expanded }" />
    </button>
    <div v-if="expanded" class="history-body">
      <div class="history-intro">
        <p>保留每次研究的来路。选择两个已保存结果，在共同区间比较净值与参数。</p>
        <button type="button" class="secondary-btn" :disabled="loading || comparing" @click="load">
          <RefreshCw :size="13" />刷新
        </button>
      </div>
      <p v-if="loading" role="status" class="history-feedback">正在读取已保存的回测…</p>
      <p v-if="error" role="alert" class="history-feedback">
        <UserFacingMessage :message="error" /><button type="button" class="secondary-btn" @click="load">重试</button>
      </p>
      <template v-if="!loading && history">
        <p v-if="available.length < 2" class="history-feedback">
          {{
            available.length
              ? '目前只有一次可比较的回测。下一次成功回测后，可以在这里查看变化。'
              : '暂无可比较的回测结果。完成回测后，历史会显示在这里。'
          }}
        </p>
        <template v-else>
          <div class="history-selectors">
            <label
              ><span><i class="history-dot reference"></i>A · 参考版本</span
              ><select v-model="leftId" aria-label="参考回测版本" @change="compare">
                <option v-if="!leftId" value="" disabled>选择参考版本</option>
                <option v-for="item in available" :key="item.generation_id" :value="item.generation_id">
                  {{ label(item) }}
                </option>
              </select></label
            ><label
              ><span><i class="history-dot"></i>B · 对照版本</span
              ><select v-model="rightId" aria-label="对照回测版本" @change="compare">
                <option v-if="!rightId" value="" disabled>选择对照版本</option>
                <option v-for="item in available" :key="item.generation_id" :value="item.generation_id">
                  {{ label(item) }}
                </option>
              </select></label
            >
          </div>
          <p v-if="leftId === rightId" class="history-feedback">请选择两个不同的回测版本。</p>
          <p v-else-if="comparing" role="status" class="history-feedback">正在对齐两次回测的日期…</p>
          <template v-else-if="comparison">
            <div class="history-period">
              <span>共同区间 · {{ comparison.dates[0] }} — {{ comparison.dates.at(-1) }}</span
              ><span>{{ comparison.dates.length }} 个净值点 · 起点归一为 1</span>
            </div>
            <ResearchLineChart :dates="comparison.dates" :series="chartSeries" />
            <div class="history-metrics">
              <table>
                <thead>
                  <tr>
                    <th>区间指标</th>
                    <th>A · 参考</th>
                    <th>B · 对照</th>
                    <th>B − A</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <th>收益</th>
                    <td>{{ formatPercent(comparison.left.returnRate) }}</td>
                    <td>{{ formatPercent(comparison.right.returnRate) }}</td>
                    <td>
                      {{ ((comparison.right.returnRate - comparison.left.returnRate) * 100).toFixed(2) }} 个百分点
                    </td>
                  </tr>
                  <tr>
                    <th>最大回撤</th>
                    <td>{{ formatPercent(comparison.left.maxDrawdown) }}</td>
                    <td>{{ formatPercent(comparison.right.maxDrawdown) }}</td>
                    <td>
                      {{ ((comparison.right.maxDrawdown - comparison.left.maxDrawdown) * 100).toFixed(2) }} 个百分点
                    </td>
                  </tr>
                  <tr>
                    <th>Sharpe</th>
                    <td>{{ comparison.left.sharpe?.toFixed(3) ?? '—' }}</td>
                    <td>{{ comparison.right.sharpe?.toFixed(3) ?? '—' }}</td>
                    <td>
                      {{
                        comparison.left.sharpe != null && comparison.right.sharpe != null
                          ? (comparison.right.sharpe - comparison.left.sharpe).toFixed(3)
                          : '—'
                      }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="history-method">
              指标按共同区间重新计算；回撤以负值表示，差值为正代表回撤收窄。Sharpe 使用日收益、252 日年化、无风险利率
              0；不足两期或波动为零时不展示。
            </p>
            <div v-if="comparison.warnings.length" class="history-notice" role="status">
              <strong>比较时请留意</strong>
              <p v-for="warning in comparison.warnings" :key="warning">{{ warning }}</p>
            </div>
            <details class="history-differences">
              <summary>
                配置差异 <span>{{ comparison.differences.length }} 项</span>
              </summary>
              <div v-if="comparison.differences.length" class="history-metrics">
                <table>
                  <thead>
                    <tr>
                      <th>配置项</th>
                      <th>A · 参考</th>
                      <th>B · 对照</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in comparison.differences" :key="item.key">
                      <th :title="item.key">{{ parameterNames[item.key] || item.key }}</th>
                      <td>{{ displayValue(item.left) }}</td>
                      <td>{{ displayValue(item.right) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p v-else class="history-method">已记录的研究配置一致；源码与数据版本仍需结合上方提示判断。</p>
            </details>
          </template>
          <p v-else-if="pair" class="history-feedback">两次结果没有至少两个共同净值点，暂时无法比较。</p>
        </template>
        <p v-if="history.items.length > available.length || history.invalid_count" class="history-method">
          {{ history.items.length - available.length }} 次结果无可用曲线；{{ history.invalid_count }}
          个版本未通过完整性校验，未参与比较。
        </p>
      </template>
    </div>
  </section>
</template>

<style scoped>
.backtest-history {
  margin: 18px 0;
  border: 1px solid var(--ui-border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--ui-surface);
}
.history-heading {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 17px 20px;
  background: transparent;
  border: 0;
  color: inherit;
  cursor: pointer;
}
.history-heading > span {
  display: flex;
  align-items: center;
  gap: 10px;
}
.history-heading strong {
  font-size: 14px;
}
.history-heading small {
  font-size: 12px;
  color: var(--ui-text-faint);
  font-weight: 400;
}
.rotated {
  transform: rotate(180deg);
}
.history-body {
  padding: 0 20px 20px;
}
.history-intro {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.history-intro p,
.history-method {
  font-size: 12px;
  line-height: 1.8;
  color: var(--ui-text-faint);
}
.history-selectors {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
  margin: 16px 0;
}
.history-selectors label {
  display: grid;
  gap: 9px;
  font-size: 12px;
  min-width: 0;
}
.history-selectors label > span {
  display: flex;
  align-items: center;
  gap: 7px;
}
.history-selectors select {
  width: 100%;
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--ui-border);
  border-radius: 5px;
  background: var(--ui-surface);
  color: inherit;
  font: inherit;
}
.history-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #257f86;
}
.history-dot.reference {
  background: #8397a7;
}
.history-period {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  color: var(--ui-text-faint);
  padding: 10px 0;
}
.history-metrics {
  overflow-x: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
th,
td {
  padding: 11px 12px;
  text-align: right;
  border-bottom: 1px solid var(--ui-border);
  overflow-wrap: anywhere;
}
th:first-child {
  text-align: left;
  font-weight: 400;
}
thead {
  color: var(--ui-text-faint);
}
td {
  font-variant-numeric: tabular-nums;
}
.history-notice {
  margin: 15px 0;
  padding: 14px 16px;
  border-left: 2px solid #c59650;
  background: color-mix(in srgb, #c59650 7%, var(--ui-surface));
  font-size: 12px;
  line-height: 1.8;
}
.history-notice p {
  margin: 3px 0;
  color: var(--ui-text-faint);
}
.history-feedback {
  padding: 22px 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--ui-text-faint);
}
.history-differences summary {
  padding: 12px 0;
  cursor: pointer;
  font-size: 12px;
}
.history-differences summary span {
  margin-left: 8px;
  color: var(--ui-text-faint);
}
button:focus-visible,
select:focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 3px;
}
@media (max-width: 650px) {
  .history-selectors {
    grid-template-columns: 1fr;
  }
  .history-heading small {
    display: none;
  }
  .history-body {
    padding: 0 12px 16px;
  }
  .history-heading {
    padding: 15px 12px;
  }
}
</style>
