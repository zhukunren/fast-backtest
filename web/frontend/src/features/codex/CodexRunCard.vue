<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'
import { Activity, Check, Clock3, Download, ExternalLink, Play, Settings, Square, Upload } from '@lucide/vue'
import type { Result, Run } from './codexTypes'
import { runPresentation, type InputPolicy } from './codexPolicies'
import { serviceMessage } from './codexPresentation'
import CacheExportTaskPanel from '../../components/CacheExportTaskPanel.vue'
import { cacheExportTaskStatus, type CacheExportTask } from '../../utils/cacheExportTask'

const props = defineProps<{
  run: Run
  busy: boolean
  active: boolean
  savedStrategy?: string
  installedStrategy?: string
  cacheTask?: CacheExportTask
  config: string
  showConfig: boolean
  modeLabel: string
  engineLabel: string
  inputPolicy?: InputPolicy
}>()
const emit = defineEmits<{
  cancel: []
  resume: []
  config: []
  install: []
  replaySaved: []
  export: []
  refreshCache: []
  downloadConfig: []
}>()
const labels: Record<string, string> = {
  starting: '准备中',
  generating: '生成中',
  backtesting: '回测中',
  waiting_memory: '等待内存',
  experimenting: '实验中',
  cancelling: '取消中',
  qualified: '目标达成',
  validated: '单股验证通过',
  unmet: '未达目标',
  failed: '失败',
  cancelled: '已取消',
}
type DetailTab = 'results' | 'activity' | 'config'
const tabs: { id: DetailTab; label: string }[] = [
  { id: 'results', label: '回测与迭代' },
  { id: 'activity', label: '生产日志' },
  { id: 'config', label: '运行配置' },
]
const tabId = useId()
const activeTab = ref<DetailTab>('results')
const selectedIteration = ref<number | null>(null)
const orderedResults = computed(() => [...props.run.results].sort((left, right) => left.iteration - right.iteration))
const finalResult = computed(() => orderedResults.value.at(-1))
const latestResult = computed(() => [...orderedResults.value].reverse().find((item) => item.valid))
const selectedResult = computed(() => orderedResults.value.find((item) => item.iteration === selectedIteration.value))
const displayedResult = computed(() => selectedResult.value || latestResult.value || orderedResults.value.at(-1))
const mode = computed(() => props.run.request.run_mode || 'curve')
const presentation = computed(() => runPresentation(props.run.request, props.inputPolicy))
const showWinRate = computed(() => presentation.value.showWinRate)
const resultColumnCount = computed(() => 2 + (mode.value === 'curve' ? 2 : 0) + (showWinRate.value ? 1 : 0))
const successful = computed(
  () => ['qualified', 'validated'].includes(props.run.status) && finalResult.value?.valid !== false,
)
const savedComplete = computed(() => !!props.savedStrategy && !props.run.running && successful.value)
const statusLabel = computed(() => {
  if (props.installedStrategy) return '已加入策略库'
  if (savedComplete.value) return '已保存到个人策略库'
  if (['qualified', 'validated'].includes(props.run.status) && finalResult.value?.valid === false) return '回测无效'
  return labels[props.run.status] || props.run.status
})
const cacheExportActive = computed(
  () =>
    props.cacheTask && ['pending', 'queued', 'running', 'cancelling'].includes(cacheExportTaskStatus(props.cacheTask)),
)
const validCount = computed(() => props.run.valid_iterations ?? props.run.results.filter((item) => item.valid).length)
const completedBudget = computed(() =>
  props.run.valid_backtests_only === false ? props.run.results.length : validCount.value,
)
const canResume = computed(() => props.run.can_resume === true)
const canInstall = computed(
  () =>
    props.run.status === 'qualified' &&
    mode.value === 'curve' &&
    finalResult.value?.valid === true &&
    finalResult.value.qualified === true &&
    !props.installedStrategy &&
    !props.savedStrategy,
)
const viewingQualifiedResult = computed(() => displayedResult.value?.iteration === finalResult.value?.iteration)
const currentStage = computed(() =>
  props.installedStrategy || savedComplete.value
    ? 4
    : successful.value
      ? 3
      : props.run.status === 'unmet'
        ? 2
        : ['backtesting', 'waiting_memory'].includes(props.run.status)
          ? 1
          : 0,
)
const stages = computed(() => [
  presentation.value.requiresModel === false ? '读取配置' : presentation.value.requiresModel ? '策略生成' : '任务准备',
  '真实回测',
  mode.value === 'single' ? '信号验证' : '目标验证',
  ...(mode.value === 'curve' ? [props.run.valid_backtests_only === false ? '保存个人策略' : '加入策略库'] : []),
])
const metrics = computed(() => {
  const result = displayedResult.value
  if (!result?.valid || mode.value === 'single') return []
  const values = [
    ...(mode.value === 'curve'
      ? [
          { key: 'cum_return', label: '累计收益', target: props.run.request.min_return, maximum: false },
          { key: 'max_drawdown', label: '最大回撤', target: props.run.request.max_drawdown, maximum: true },
        ]
      : []),
    ...(showWinRate.value
      ? [
          {
            key: 'actual_segment_win_rate',
            label: '实际交易胜率',
            target: props.run.request.min_win_rate,
            maximum: false,
          },
        ]
      : []),
  ]
  return values.map((metric) => {
    const value = result.metrics?.[metric.key]
    const state = targetState(value, metric.target, metric.maximum)
    return { ...metric, value, state, gap: targetGap(value, metric.target, metric.maximum) }
  })
})
const unmetMetrics = computed(() => metrics.value.filter((metric) => metric.target != null && metric.state !== 'met'))

watch(
  () => props.run.task_id,
  () => {
    selectedIteration.value = null
    activeTab.value = 'results'
  },
)
watch(
  () => props.showConfig,
  (visible) => {
    if (visible) activeTab.value = 'config'
  },
)

function targetState(value: number | undefined, target: number | null | undefined, maximum = false) {
  if (typeof value !== 'number' || !Number.isFinite(value) || target == null) return ''
  return (maximum ? Math.abs(value) <= target : value >= target) ? 'met' : 'unmet'
}
function targetGap(value: number | undefined, target: number | null | undefined, maximum = false) {
  if (target == null) return '不参与目标判定'
  if (typeof value !== 'number' || !Number.isFinite(value)) return '缺少指标'
  if (targetState(value, target, maximum) === 'met') return '已达标'
  const gap = ((maximum ? Math.abs(value) - target : target - value) * 100).toFixed(2)
  return `${maximum ? '超出' : '还差'} ${gap} 个百分点`
}
function percent(value: number | null | undefined, absolute = false) {
  return typeof value !== 'number' || !Number.isFinite(value)
    ? '—'
    : `${((absolute ? Math.abs(value) : value) * 100).toFixed(2)}%`
}
function formatDate(value: string) {
  return value.replace(/^(\d{4})(\d{2})(\d{2})$/, '$1.$2.$3').replaceAll('-', '.')
}
function returnClass(value: number | undefined) {
  return typeof value !== 'number' || !Number.isFinite(value) ? '' : value >= 0 ? 'market-up' : 'market-down'
}
function activityTime(value: string) {
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? date.toLocaleTimeString('zh-CN', { hour12: false }) : ''
}
function resultLabel(result: Result) {
  if (result.failure_code === 'backtest_memory_limit') return result.retry_skipped ? '重复已跳过' : '内存超限'
  if (!result.valid) return result.stage === 'validation' ? '待修复' : '无效'
  if (result.validated) return '单股验证通过'
  return result.qualified ? '达标' : '未达标'
}
function resultError(result: Result) {
  if (result.failure_code !== 'backtest_memory_limit') return serviceMessage(result.error)
  if (result.retry_skipped) {
    const previous = result.previous_failure_iteration
    return `${previous ? `沿用第 ${previous} 轮诊断，` : ''}本轮未启动回测，等待修改策略。`
  }
  const { peak_rss_bytes: peak, limit_bytes: limit } = result.resource_usage ?? {}
  return typeof peak === 'number' && Number.isFinite(peak) && typeof limit === 'number' && Number.isFinite(limit)
    ? `峰值 ${Math.round(peak / 1024 ** 2)} MiB / 上限 ${Math.round(limit / 1024 ** 2)} MiB`
    : '需要减少策略内存占用。'
}
function selectTab(tab: DetailTab) {
  activeTab.value = tab
  if (tab === 'config' && !props.showConfig && !props.busy && !props.run.running) emit('config')
}
function viewQualifiedResult() {
  if (finalResult.value) selectedIteration.value = finalResult.value.iteration
  activeTab.value = 'results'
}
async function handleTabKeydown(event: KeyboardEvent, tab: DetailTab) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
  const index = tabs.findIndex((item) => item.id === tab)
  const next =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? tabs.length - 1
        : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length
  const buttons = (event.currentTarget as HTMLButtonElement).parentElement?.querySelectorAll<HTMLButtonElement>(
    'button',
  )
  event.preventDefault()
  selectTab(tabs[next]!.id)
  await nextTick()
  buttons?.[next]?.focus()
}
</script>

<template>
  <div class="run-card" :class="{ 'is-successful': successful }">
    <div class="run-phase">
      <div class="codex-detail-heading">
        <div class="run-heading-main">
          <span class="run-symbol"><Check v-if="successful" :size="18" /><Activity v-else :size="18" /></span>
          <h3>{{ run.running ? '策略生产中' : '回测结果' }}</h3>
        </div>
        <span
          class="run-status"
          :class="{
            'status-success': successful,
            'status-running': run.running,
            'status-failed': run.status === 'failed',
          }"
        >
          {{ statusLabel }}
        </span>
      </div>
      <p v-if="run.current && (run.running || !latestResult)" class="codex-current">
        {{ serviceMessage(run.current) }}
      </p>
      <div class="codex-run-conditions">
        <span>{{ formatDate(run.request.start_date) }} 至 {{ formatDate(run.request.end_date) }}</span
        ><span><Clock3 :size="12" />{{ run.elapsed_sec.toFixed(1) }} 秒</span>
      </div>
    </div>
    <div class="run-stages" aria-label="任务阶段">
      <div
        v-for="(stage, index) in stages"
        :key="stage"
        :class="{
          done: index < currentStage,
          current: index === currentStage,
          'stage-unmet': run.status === 'unmet' && index === 2,
        }"
      >
        <span
          ><Check v-if="index < currentStage" :size="11" /><template v-else>{{ index + 1 }}</template></span
        >{{ stage }}
      </div>
    </div>
    <div class="run-context">
      <p class="codex-help">
        {{ modeLabel }} · {{ engineLabel
        }}{{ run.request.single_stock_code ? ' · ' + run.request.single_stock_code : '' }}
      </p>
      <span v-if="run.execution_mode === 'project_agent'"
        >有效回测 {{ validCount }} / {{ run.total }} · 修复 {{ run.repair_count ?? 0 }} 次</span
      >
      <span v-else
        >{{ run.valid_backtests_only === false ? '回测轮次' : '有效回测' }} {{ completedBudget }} /
        {{ run.total }} 次</span
      >
    </div>
    <progress
      :value="Math.min(completedBudget, run.total)"
      :max="Math.max(run.total, 1)"
      aria-label="已完成回测轮数"
    ></progress>
    <div v-if="run.error" class="codex-error" role="status">{{ serviceMessage(run.error) }}</div>

    <div class="run-tabs" role="tablist" aria-label="任务详情">
      <button
        v-for="tab in tabs"
        :id="`${tabId}-${tab.id}-tab`"
        :key="tab.id"
        type="button"
        role="tab"
        :aria-selected="activeTab === tab.id"
        :aria-controls="`${tabId}-${tab.id}-panel`"
        :tabindex="activeTab === tab.id ? 0 : -1"
        @click="selectTab(tab.id)"
        @keydown="handleTabKeydown($event, tab.id)"
      >
        {{ tab.label }}
      </button>
    </div>
    <section
      v-show="activeTab === 'results'"
      :id="`${tabId}-results-panel`"
      role="tabpanel"
      :aria-labelledby="`${tabId}-results-tab`"
    >
      <section
        v-if="displayedResult?.valid && mode !== 'single'"
        class="result-overview"
        :aria-label="selectedResult ? '所选轮次回测' : '最近有效回测'"
      >
        <div class="result-caption" aria-live="polite" aria-atomic="true">
          <strong>{{ selectedResult ? '所选轮次回测' : '最近有效回测' }}</strong
          ><span>第 {{ displayedResult.iteration }} 轮</span>
        </div>
        <div class="result-metrics" :style="{ '--metric-count': metrics.length }">
          <div v-for="metric in metrics" :key="metric.key" :class="metric.state" :data-metric="metric.key">
            <span>{{ metric.label }}</span
            ><strong :class="metric.key === 'cum_return' ? returnClass(metric.value) : ''">{{
              percent(metric.value, metric.maximum)
            }}</strong>
            <small
              >{{ metric.target != null ? `目标 ${metric.maximum ? '≤' : '≥'} ${percent(metric.target)}` : '未设目标' }}
              <b v-if="metric.state" class="metric-target-state" :class="metric.state">{{
                metric.state === 'met' ? '达标' : '未达标'
              }}</b>
            </small>
            <p class="metric-gap" :class="metric.state">{{ metric.gap }}</p>
          </div>
        </div>
        <p
          v-if="metrics.some((metric) => metric.target != null)"
          class="target-feedback"
          :class="{ 'all-met': !unmetMetrics.length }"
        >
          {{
            unmetMetrics.length
              ? `${unmetMetrics.length} 项待达成：${unmetMetrics.map((metric) => metric.label).join('、')}。`
              : '回测有效，全部已设置目标达成。'
          }}
        </p>
      </section>
      <div v-else-if="displayedResult && !displayedResult.valid" class="result-invalid" role="status">
        <strong>第 {{ displayedResult.iteration }} 轮回测无效</strong>
        <p>{{ resultError(displayedResult) || '检查未通过，需要修复后重新回测。' }}</p>
        <p>
          {{
            run.valid_backtests_only === false
              ? '本轮回测无效，已占用一次回测预算，绩效不参与目标判定。'
              : '本轮不计入有效回测次数，绩效不参与目标判定。'
          }}
        </p>
        <button v-if="latestResult" type="button" @click="selectedIteration = null">查看最近有效回测</button>
      </div>
      <div v-else-if="displayedResult?.valid && mode === 'single'" class="result-single" role="status">
        <Check :size="17" /><span
          >第 {{ displayedResult.iteration }} 轮 ·
          {{ displayedResult.validated ? '单股验证通过' : '单股回测有效' }}</span
        >
      </div>
      <div v-else class="result-pending">
        <Activity :size="18" /><strong>{{ run.running ? '等待首次有效回测' : '暂无有效回测' }}</strong>
      </div>

      <section v-if="orderedResults.length" class="iteration-details" aria-label="逐轮回测结果">
        <div class="iteration-caption">
          <h4>逐轮记录</h4>
          <span>{{ validCount }} 次有效回测 · {{ run.results.filter((item) => !item.valid).length }} 次修复反馈</span>
        </div>
        <div class="codex-table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">轮次</th>
                <th scope="col">回测</th>
                <th v-if="mode === 'curve'" scope="col">累计收益</th>
                <th v-if="mode === 'curve'" scope="col">最大回撤</th>
                <th v-if="showWinRate" scope="col">实际胜率</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="result in orderedResults" :key="result.iteration">
                <tr :class="{ 'is-selected': result.iteration === displayedResult?.iteration }">
                  <td class="iteration-number">
                    <button
                      type="button"
                      :aria-label="`查看第 ${result.iteration} 轮回测`"
                      :aria-pressed="result.iteration === displayedResult?.iteration"
                      @click="selectedIteration = result.iteration"
                    >
                      第 {{ result.iteration }} 轮
                    </button>
                  </td>
                  <td>
                    <span
                      class="result-state"
                      :class="{
                        passed: result.valid && (result.validated || result.qualified),
                        invalid: !result.valid,
                      }"
                      >{{ resultLabel(result) }}</span
                    >
                  </td>
                  <td
                    v-if="mode === 'curve'"
                    :class="returnClass(result.valid ? result.metrics?.cum_return : undefined)"
                  >
                    {{ percent(result.valid ? result.metrics?.cum_return : undefined) }}
                  </td>
                  <td v-if="mode === 'curve'">
                    {{ percent(result.valid ? result.metrics?.max_drawdown : undefined, true) }}
                  </td>
                  <td v-if="showWinRate">
                    {{ percent(result.valid ? result.metrics?.actual_segment_win_rate : undefined) }}
                  </td>
                </tr>
                <tr v-if="resultError(result)">
                  <td :colspan="resultColumnCount" class="iteration-error">{{ resultError(result) }}</td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <p class="iteration-help">点击轮次查看对应指标，所有轮次使用本次任务的固定条件。</p>
      </section>
    </section>
    <section
      v-show="activeTab === 'activity'"
      :id="`${tabId}-activity-panel`"
      class="codex-activity"
      role="tabpanel"
      :aria-labelledby="`${tabId}-activity-tab`"
      aria-label="策略运行记录"
    >
      <div class="activity-heading">
        <h4>运行记录</h4>
        <span class="activity-caption">{{ run.activities?.length || 0 }} 条</span>
      </div>
      <p v-if="!run.activities?.length" class="codex-help">{{ run.running ? '等待更新…' : '暂无记录。' }}</p>
      <ol v-else class="codex-activity-list">
        <li v-for="item in run.activities" :key="item.id" :class="`activity-${item.kind}`">
          <div class="codex-activity-meta">
            <time :datetime="item.at">{{ activityTime(item.at) }}</time
            ><span>第 {{ item.iteration }} 轮</span><span v-if="item.kind === 'summary'">过程摘要</span
            ><span v-if="item.kind === 'message'">任务消息</span>
          </div>
          <p>{{ serviceMessage(item.text) }}</p>
        </li>
      </ol>
    </section>
    <section
      v-show="activeTab === 'config'"
      :id="`${tabId}-config-panel`"
      role="tabpanel"
      :aria-labelledby="`${tabId}-config-tab`"
      class="technical-details"
    >
      <button type="button" :disabled="busy || run.running" @click="emit('config')">
        <Settings :size="16" />{{ showConfig ? '刷新运行配置' : '查看运行配置' }}
      </button>
      <p v-if="run.running" class="codex-help">任务结束后可查看并下载运行配置。</p>
      <div v-if="showConfig" class="codex-config">
        <div>
          <h4>config.ini</h4>
          <button type="button" :disabled="!config" @click="emit('downloadConfig')">
            <Download :size="16" />下载运行配置
          </button>
        </div>
        <pre>{{ config || '暂无运行配置' }}</pre>
      </div>
    </section>
    <div v-if="run.running || canResume || canInstall || installedStrategy || savedStrategy" class="codex-toolbar">
      <button v-if="run.running" type="button" :disabled="busy || run.status === 'cancelling'" @click="emit('cancel')">
        <Square :size="15" />取消任务
      </button>
      <button v-if="canResume" type="button" :disabled="busy || active" @click="emit('resume')">
        <Play :size="15" />恢复任务
      </button>
      <button v-if="canInstall && !viewingQualifiedResult" type="button" @click="viewQualifiedResult">
        查看达标轮次
      </button>
      <button
        v-else-if="canInstall"
        type="button"
        class="install-command"
        :disabled="busy || active"
        @click="emit('install')"
      >
        <Upload :size="16" />安装到策略库
      </button>
      <button
        v-if="installedStrategy"
        type="button"
        :disabled="busy || active || cacheExportActive"
        @click="emit('export')"
      >
        <Play :size="16" />{{ cacheExportActive ? '缓存导出中' : cacheTask ? '重新导出缓存' : '回测并导出缓存' }}
      </button>
      <a v-if="installedStrategy" :href="`/strategies/${installedStrategy}`"><ExternalLink :size="16" />策略详情</a>
      <button v-if="savedStrategy" type="button" :disabled="busy || active" @click="emit('replaySaved')">
        <Play :size="16" />重跑已保存策略
      </button>
    </div>
    <p v-if="savedStrategy" class="codex-current">已保存到个人策略库：{{ savedStrategy }}</p>
    <section
      v-for="result in orderedResults.filter((item) => item.panel_debug?.status)"
      :key="`debug-${result.iteration}`"
      class="codex-panel-debug"
    >
      <h4>单股指标与信号：{{ result.panel_debug?.stock_code }}</h4>
      <p>指标在完整股票池计算后按该股票展示，保留横截面排名口径。</p>
      <p v-if="result.panel_debug?.status !== 'available'">此股票在当前结果中没有可展示的指标数据。</p>
      <table v-else>
        <thead>
          <tr>
            <th v-for="column in result.panel_debug.columns" :key="column">{{ column }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, index) in result.panel_debug.rows" :key="index">
            <td v-for="column in result.panel_debug.columns" :key="column">{{ row[column] ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="result.panel_debug?.preview_truncated">仅展示部分行，完整数据保留在回测产物中。</p>
    </section>
    <CacheExportTaskPanel v-if="cacheTask" :task="cacheTask" @refresh="emit('refreshCache')" />
  </div>
</template>
<style scoped src="./codex-run-card.css"></style>
