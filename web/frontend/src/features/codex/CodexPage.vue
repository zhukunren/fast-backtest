<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Bot, Check, Code, Download, ExternalLink, LogIn, Play, RefreshCw, Square, Upload } from '@lucide/vue'
import { getJson, HttpError, postJson } from '../../api/http'
import { readStoredCodexToken, storeCodexToken } from '../../api/codex-auth'
import type { PortfolioEngineId } from './portfolioExplanation'

const PortfolioExplanationDialog = defineAsyncComponent(() => import('./PortfolioExplanationDialog.vue'))

interface Result {
  iteration: number
  valid: boolean
  qualified?: boolean
  validated?: boolean
  error?: string
  metrics?: Record<string, number>
  objective?: { unmet?: string[] }
  panel_debug?: {
    status: string
    stock_code: string
    row_count?: number
    columns?: string[]
    rows?: Record<string, string | number | boolean | null>[]
    preview_truncated?: boolean
  }
}
interface Run {
  task_id: string
  status: string
  running: boolean
  iteration: number
  total: number
  current: string
  error?: string
  results: Result[]
  elapsed_sec: number
  installed_strategy?: string
  saved_strategy?: string
  saved_revision?: string
  save_status?: string
  can_continue?: boolean
  can_steer?: boolean
  request: {
    requirement: string
    start_date: string
    end_date: string
    portfolio_engine?: string | null
    run_mode?: string
    single_stock_code?: string
    panel_debug_stock?: string
  }
}
interface Account {
  available: boolean
  authenticated: boolean
  operator?: boolean
  models: { id: string; name: string; default: boolean }[]
  error?: string
}
interface Capability {
  id: string
  label: string
  description: string
  modes?: string[]
}
const capabilities = ref<{ engines: Capability[]; modes: Capability[] }>({ engines: [], modes: [] })
const capabilitiesReady = ref(false)
const portfolioEngine = ref('slot_broker')
const showPortfolioExplanation = ref(false)
const runMode = ref('curve')
const singleStock = ref('300001.SZ')
const panelDebugStock = ref('')
const targetExposure = ref(100)
const maxPositions = ref(5)
const frequency = ref('daily')
const weights = ref([{ symbol: '300001.SZ', percent: 100 }])
const weightTotal = computed(() => weights.value.reduce((sum, item) => sum + Number(item.percent), 0))
const configured = computed(() => runMode.value !== 'single' && portfolioEngine.value === 'fixed_rebalance')
const dynamic = computed(() => runMode.value !== 'single' && portfolioEngine.value === 'target_weight')
const usesSlots = computed(() => runMode.value !== 'single' && !configured.value && !dynamic.value)
const engineCapability = computed(() => capabilities.value.engines.find((item) => item.id === portfolioEngine.value))
watch(runMode, (value) => {
  if (value !== 'single' && !engineCapability.value?.modes?.includes(value)) portfolioEngine.value = 'slot_broker'
})
watch(portfolioEngine, (value) => {
  frequency.value = value === 'fixed_rebalance' ? 'month_start' : 'daily'
})
const account = ref<Account | null>(null)
const runs = ref<Run[]>([])
const selectedId = ref('')
const selected = computed(() => runs.value.find((run) => run.task_id === selectedId.value))
const active = computed(() => runs.value.some((run) => run.running))
const requirement = ref('')
const model = ref('')
const startDate = ref('2024-01-01')
const today = new Date()
const endDate = ref(
  `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`,
)
const iterations = ref(5)
const slotsJ = ref(3)
const slotsI = ref(2)
const minReturn = ref<number | string>(100)
const maxDrawdown = ref<number | string>(30)
const minWinRate = ref<number | string>('')
const token = ref(readStoredCodexToken())
const needsAuth = ref(false)
const error = ref('')
const busy = ref(false)
const loading = ref(true)
const loginUrl = ref('')
const source = ref('')
const runConfig = ref('')
const showSource = ref(false)
const installed = ref<Record<string, string>>({})
const saved = ref<Record<string, string>>({})
const followUp = ref('')
const followUpStatus = ref('')
const cacheRun = ref<Record<string, string>>({})
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
let refreshing = false
let authGeneration = 0
const controller = new AbortController()
const labels: Record<string, string> = {
  starting: '准备中',
  generating: '生成中',
  backtesting: '回测中',
  experimenting: '实验中',
  cancelling: '取消中',
  qualified: '目标达成',
  validated: '单股验证通过',
  unmet: '未达目标',
  failed: '失败',
  cancelled: '已取消',
}

function message(cause: unknown) {
  if (cause instanceof HttpError && cause.status === 401) {
    needsAuth.value = true
    return '请输入访问令牌'
  }
  return cause instanceof Error ? cause.message : '请求失败'
}
async function refresh() {
  if (disposed || refreshing) return
  refreshing = true
  const generation = authGeneration
  try {
    const [status, history, choices] = await Promise.all([
      getJson<Account>('/api/codex/status', controller.signal, 'codex'),
      getJson<{ runs: Run[] }>('/api/codex/runs', controller.signal, 'codex'),
      getJson<{ engines: Capability[]; modes: Capability[] }>('/api/codex/capabilities', controller.signal, 'codex'),
    ])
    if (disposed || generation !== authGeneration) return
    account.value = status
    capabilities.value = choices
    capabilitiesReady.value = true
    runs.value = history.runs
    for (const run of history.runs) {
      if (run.installed_strategy) installed.value[run.task_id] = run.installed_strategy
      if (run.saved_strategy) saved.value[run.task_id] = run.saved_strategy
    }
    if (!selectedId.value && history.runs[0]) selectedId.value = history.runs[0].task_id
    if (status.authenticated) loginUrl.value = ''
    needsAuth.value = false
  } catch (cause) {
    if (!disposed && generation === authGeneration) error.value = message(cause)
  } finally {
    loading.value = false
    refreshing = false
  }
}
function submitAccessToken() {
  storeCodexToken(token.value)
  authGeneration += 1
  account.value = null
  loginUrl.value = ''
  capabilitiesReady.value = false
  runs.value = []
  selectedId.value = ''
  installed.value = {}
  saved.value = {}
  source.value = ''
  runConfig.value = ''
  showSource.value = false
  followUp.value = ''
  followUpStatus.value = ''
  error.value = ''
  void refresh()
}
async function poll() {
  await refresh()
  if (!disposed) timer = setTimeout(poll, 3000)
}
async function command<T extends { error?: string }>(url: string, data: unknown): Promise<T> {
  const generation = authGeneration
  const response = await postJson<T>(url, data, 'codex')
  if (generation !== authGeneration) throw new Error('访问身份已更新，请重试')
  if (!response.ok || !response.data) throw new HttpError(response.status, response.data?.error || '请求失败')
  return response.data
}
async function act(action: () => Promise<void>) {
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = message(cause)
  } finally {
    busy.value = false
  }
}
async function login() {
  await act(async () => {
    const result = await command<{ auth_url: string; error?: string }>('/api/codex/login', {})
    const url = new URL(result.auth_url)
    if (url.protocol !== 'https:' || url.hostname !== 'auth.openai.com') throw new Error('登录地址无效')
    loginUrl.value = url.href
  })
}
async function submit() {
  await act(async () => {
    const result = await command<{ run: Run; error?: string }>('/api/codex/runs', {
      requirement: requirement.value,
      model: model.value,
      start_date: startDate.value,
      end_date: endDate.value,
      portfolio_engine: runMode.value === 'single' ? null : portfolioEngine.value,
      run_mode: runMode.value,
      iterations: configured.value ? 1 : iterations.value,
      ...(usesSlots.value ? { portfolio_num_j: slotsJ.value, portfolio_num_i: slotsI.value } : {}),
      ...(runMode.value === 'single' ? { single_stock_code: singleStock.value } : {}),
      ...(runMode.value !== 'single' && !configured.value && panelDebugStock.value.trim()
        ? { panel_debug_stock: panelDebugStock.value.trim().toUpperCase() }
        : {}),
      ...(configured.value ? { target_weights: fixedWeights(), rebalance_frequency: frequency.value } : {}),
      ...(dynamic.value
        ? {
            target_exposure: targetExposure.value / 100,
            max_positions: maxPositions.value,
            rebalance_frequency: frequency.value,
          }
        : {}),
      min_return: runMode.value !== 'curve' || minReturn.value === '' ? null : Number(minReturn.value) / 100,
      max_drawdown: runMode.value !== 'curve' || maxDrawdown.value === '' ? null : Number(maxDrawdown.value) / 100,
      min_win_rate:
        runMode.value === 'single' || configured.value || minWinRate.value === ''
          ? null
          : Number(minWinRate.value) / 100,
    })
    selectedId.value = result.run.task_id
    source.value = ''
    runConfig.value = ''
    showSource.value = false
    await refresh()
  })
}
function fixedWeights() {
  const result: Record<string, number> = {}
  for (const item of weights.value) {
    const symbol = item.symbol.trim().toUpperCase()
    if (symbol in result) throw new Error('固定组合股票代码不能重复')
    result[symbol] = Number(item.percent) / 100
  }
  return result
}
async function cancel() {
  const id = selectedId.value
  await act(async () => {
    await command(`/api/codex/runs/${id}/cancel`, {})
    await refresh()
  })
}
async function viewSource() {
  const id = selectedId.value
  await act(async () => {
    const result = await getJson<{ source: string; config?: string }>(
      `/api/codex/runs/${id}/source`,
      controller.signal,
      'codex',
    )
    if (selectedId.value === id) {
      source.value = result.source
      runConfig.value = result.config || ''
      showSource.value = true
    }
  })
}
function select(run: Run) {
  selectedId.value = run.task_id
  source.value = ''
  runConfig.value = ''
  showSource.value = false
  error.value = ''
  followUp.value = ''
  followUpStatus.value = ''
}
async function install() {
  const id = selectedId.value
  await act(async () => {
    const result = await command<{ strategy: { name?: string; strategy_id?: string }; error?: string }>(
      `/api/codex/runs/${id}/install`,
      {},
    )
    if (result.strategy.strategy_id) saved.value[id] = result.strategy.strategy_id
    else if (result.strategy.name) installed.value[id] = result.strategy.name
    else throw new Error('保存响应无效，请刷新任务后重试')
    await refresh()
  })
}
async function replaySaved() {
  const strategy = saved.value[selectedId.value]
  if (!strategy) return
  await act(async () => {
    const result = await command<{ run: Run; error?: string }>(
      `/api/codex/strategies/${encodeURIComponent(strategy)}/runs`,
      {},
    )
    select(result.run)
    await refresh()
  })
}
async function sendFollowUp() {
  const run = selected.value
  const text = followUp.value.trim()
  if (!run || !text || text.length > 6000 || (!run.can_steer && !run.can_continue)) return
  await act(async () => {
    if (run.running) {
      await command(`/api/codex/runs/${run.task_id}/message`, { message: text })
      followUpStatus.value = '补充要求已提交，等待模型处理。'
    } else {
      const result = await command<{ run: Run; error?: string }>(`/api/codex/runs/${run.task_id}/continue`, {
        message: text,
      })
      select(result.run)
      followUpStatus.value = '已继续研究，原回测条件保持不变。'
    }
    followUp.value = ''
    await refresh()
  })
}
async function exportCache() {
  const id = selectedId.value
  await act(async () => {
    const result = await command<{ progress: { task_id: string }; error?: string }>('/api/strategy-runs', {
      names: [installed.value[id]],
    })
    cacheRun.value[id] = result.progress.task_id
  })
}
function download(filename = 'strategy.py', content = source.value) {
  const url = URL.createObjectURL(new Blob([content], { type: 'text/plain;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}
function percent(value: number | undefined) {
  return typeof value !== 'number' || !Number.isFinite(value) ? '-' : `${(value * 100).toFixed(2)}%`
}
function capabilityLabel(id: string | null | undefined, mode = false) {
  return (
    (mode ? capabilities.value.modes : capabilities.value.engines).find((item) => item.id === id)?.label ||
    id ||
    '单股，无组合引擎'
  )
}
function applyPortfolioExplanation(engine: PortfolioEngineId) {
  if (
    busy.value ||
    active.value ||
    !capabilities.value.engines.find((item) => item.id === engine)?.modes?.includes(runMode.value)
  )
    return
  portfolioEngine.value = engine
  showPortfolioExplanation.value = false
}
onMounted(() => {
  void poll()
})
onBeforeUnmount(() => {
  disposed = true
  controller.abort()
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div class="codex-page">
    <div class="codex-heading">
      <div>
        <h1><Bot :size="23" />Codex 策略生产</h1>
      </div>
      <div class="codex-account">
        <span class="account-indicator" :class="{ connected: account?.authenticated }"></span>
        <span>{{ loading ? '连接中' : account?.authenticated ? '本机账号已登录' : '本机账号未登录' }}</span>
        <button
          type="button"
          class="icon-command"
          title="刷新连接状态"
          aria-label="刷新连接状态"
          :disabled="busy"
          @click="refresh"
        >
          <RefreshCw :size="16" />
        </button>
        <button
          v-if="account?.operator !== false && !account?.authenticated"
          type="button"
          :disabled="busy"
          @click="login"
        >
          <LogIn :size="16" />登录 Codex
        </button>
        <a v-if="loginUrl" :href="loginUrl" target="_blank" rel="noopener noreferrer"
          ><ExternalLink :size="16" />完成账号登录</a
        >
      </div>
    </div>
    <form v-if="needsAuth" class="codex-auth" @submit.prevent="submitAccessToken">
      <label for="codex-token">访问令牌</label
      ><input id="codex-token" v-model="token" type="password" autocomplete="off" /><button type="submit">
        <Check :size="16" />连接
      </button>
    </form>
    <div v-if="error || account?.error" role="alert" class="codex-error">{{ error || account?.error }}</div>
    <div class="codex-workspace">
      <form class="codex-request" @submit.prevent="submit">
        <fieldset :disabled="busy || active">
          <h2>新建策略</h2>
          <label for="codex-mode">运行模式</label
          ><select id="codex-mode" v-model="runMode">
            <option v-for="item in capabilities.modes" :key="item.id" :value="item.id">{{ item.label }}</option>
          </select>
          <p class="codex-help">{{ capabilities.modes.find((item) => item.id === runMode)?.description }}</p>
          <template v-if="runMode !== 'single'">
            <div class="codex-engine-heading">
              <label for="codex-engine">组合方式</label>
              <button
                type="button"
                class="codex-explanation-button"
                aria-haspopup="dialog"
                aria-controls="portfolio-explanation-dialog"
                :aria-expanded="showPortfolioExplanation"
                :disabled="!capabilitiesReady"
                @click="showPortfolioExplanation = true"
              >
                查看说明
              </button>
            </div>
            <select id="codex-engine" v-model="portfolioEngine">
              <option
                v-for="item in capabilities.engines"
                :key="item.id"
                :value="item.id"
                :disabled="!item.modes?.includes(runMode)"
              >
                {{ item.label }}
              </option>
            </select>
            <p class="codex-help">{{ engineCapability?.description }}</p>
          </template>
          <label for="strategy-requirement">策略要求</label>
          <textarea
            id="strategy-requirement"
            v-model="requirement"
            :required="!configured"
            maxlength="12000"
            rows="7"
            :placeholder="configured ? '可选：固定组合的名称与用途' : 'A 股日线策略：买入、卖出、排序及风控要求'"
          />
          <template v-if="!configured"
            ><label for="codex-model">模型</label
            ><select id="codex-model" v-model="model">
              <option value="">账号默认模型</option>
              <option v-for="item in account?.models || []" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select></template
          >
          <h3>回测条件</h3>
          <div class="codex-fields">
            <label>开始日期<input v-model="startDate" type="date" required /></label>
            <label>结束日期<input v-model="endDate" type="date" required :min="startDate" /></label>
            <template v-if="usesSlots"
              ><label>组合数量<input v-model.number="slotsJ" type="number" required min="1" max="20" step="1" /></label>
              <label>每组持仓<input v-model.number="slotsI" type="number" required min="1" max="20" step="1" /></label
            ></template>
            <label v-if="runMode === 'single'"
              >股票代码<input
                id="codex-single-stock"
                v-model="singleStock"
                required
                pattern="[0-9]{6}\.(SH|SZ)"
                placeholder="300001.SZ"
            /></label>
            <label v-if="runMode !== 'single' && !configured"
              >查看指定股票（可选）<input
                id="codex-panel-debug-stock"
                v-model="panelDebugStock"
                pattern="[0-9]{6}\.(SH|SZ)"
                placeholder="300001.SZ"
              /><small>完整股票池计算后查看该股，不改变选股范围或绩效目标。</small></label
            >
            <template v-if="dynamic"
              ><label
                >目标总仓位 (%)<input
                  id="codex-exposure"
                  v-model.number="targetExposure"
                  type="number"
                  required
                  min="0.1"
                  max="100"
                  step="0.1"
              /></label>
              <label
                >最多持仓数<input
                  id="codex-max-positions"
                  v-model.number="maxPositions"
                  type="number"
                  required
                  min="1"
                  max="20"
                  step="1" /></label
            ></template>
            <label v-if="dynamic || configured"
              >调仓频率<select id="codex-frequency" v-model="frequency">
                <option value="daily">每天</option>
                <option :value="configured ? 'week_start' : 'week_end'">
                  {{ configured ? '周初' : '周末决策，下一交易日执行' }}
                </option>
                <option :value="configured ? 'month_start' : 'month_end'">
                  {{ configured ? '月初' : '月末决策，下一交易日执行' }}
                </option>
              </select></label
            >
          </div>
          <div v-if="configured" class="codex-weights">
            <h3>固定股票权重</h3>
            <div v-for="(item, index) in weights" :key="index" class="codex-weight-row">
              <label
                >股票代码<input
                  v-model="item.symbol"
                  required
                  pattern="[0-9]{6}\.(SH|SZ)"
                  placeholder="300001.SZ" /></label
              ><label
                >权重 (%)<input
                  v-model.number="item.percent"
                  type="number"
                  required
                  min="0.1"
                  max="100"
                  step="0.1" /></label
              ><button type="button" :disabled="weights.length === 1" @click="weights.splice(index, 1)">移除</button>
            </div>
            <button type="button" :disabled="weights.length >= 20" @click="weights.push({ symbol: '', percent: 10 })">
              添加股票
            </button>
            <p class="codex-help">
              总权重 {{ weightTotal.toFixed(1) }}%，须为 100%，不自动归一化。固定配置只回测一次，无需登录模型账号。
            </p>
          </div>
          <h3>{{ runMode === 'single' ? '调试条件' : '绩效目标' }}</h3>
          <div class="codex-fields">
            <template v-if="runMode === 'curve'"
              ><label>累计收益下限 (%)<input v-model.number="minReturn" type="number" min="0" step="0.1" /></label>
              <label
                >最大回撤上限 (%)<input
                  v-model.number="maxDrawdown"
                  type="number"
                  min="0"
                  max="100"
                  step="0.1" /></label
            ></template>
            <label v-if="runMode !== 'single' && !configured"
              >实际交易胜率下限 (%)<input
                id="codex-win-rate"
                v-model.number="minWinRate"
                type="number"
                :required="runMode === 'assess'"
                min="0"
                max="100"
                step="0.1"
            /></label>
            <label v-if="!configured"
              >最多迭代轮数<input v-model.number="iterations" type="number" required min="1" max="20" step="1"
            /></label>
          </div>
          <p class="codex-help">
            任务开始后，组合方式、运行模式与回测条件在所有迭代中固定。{{
              runMode !== 'curve' ? '此模式可下载源码和配置，不安装到组合净值目录。' : ''
            }}
          </p>
          <button
            class="codex-primary"
            type="submit"
            :disabled="
              busy ||
              active ||
              !capabilitiesReady ||
              (!configured && !account?.authenticated) ||
              (configured && Math.abs(weightTotal - 100) > 0.000001)
            "
          >
            <Play :size="16" />{{ configured ? '回测固定组合' : runMode === 'single' ? '生成并调试' : '开始生成' }}
          </button>
        </fieldset>
      </form>
      <section class="codex-results">
        <div class="codex-results-header">
          <h2>生产任务</h2>
          <span>{{ runs.length }} 条记录</span>
        </div>
        <div v-if="!runs.length" class="codex-empty">
          <Bot :size="32" /><span>{{ loading ? '正在读取任务' : '暂无生产任务' }}</span>
        </div>
        <div v-else class="codex-task-layout">
          <nav class="codex-history" aria-label="生产任务">
            <button
              v-for="run in runs"
              :key="run.task_id"
              type="button"
              :aria-current="run.task_id === selectedId ? 'true' : undefined"
              @click="select(run)"
            >
              <strong>{{ run.request.requirement }}</strong
              ><span>{{ labels[run.status] || run.status }} · 第 {{ run.iteration }} 轮</span>
            </button>
          </nav>
          <div v-if="selected" class="codex-detail">
            <div class="codex-detail-heading">
              <h3>{{ labels[selected.status] || selected.status }}</h3>
              <span>{{ selected.elapsed_sec.toFixed(1) }} 秒</span>
            </div>
            <p class="codex-request-text">{{ selected.request.requirement }}</p>
            <div class="codex-run-conditions">
              {{ selected.request.start_date }} 至 {{ selected.request.end_date
              }}<span>第 {{ selected.iteration }} / {{ selected.total }} 轮</span>
            </div>
            <p class="codex-help">
              {{ capabilityLabel(selected.request.run_mode || 'curve', true) }} ·
              {{
                capabilityLabel(
                  selected.request.run_mode === 'single' ? null : selected.request.portfolio_engine || 'slot_broker',
                )
              }}{{ selected.request.single_stock_code ? ' · ' + selected.request.single_stock_code : '' }}
            </p>
            <progress
              v-if="selected.running"
              :value="selected.iteration - 1"
              :max="selected.total"
              aria-label="生成进度"
            ></progress>
            <p v-if="selected.current" class="codex-current">{{ selected.current }}</p>
            <div v-if="selected.error" class="codex-error" role="status">{{ selected.error }}</div>
            <div class="codex-toolbar">
              <button
                v-if="selected.running"
                type="button"
                :disabled="busy || selected.status === 'cancelling'"
                @click="cancel"
              >
                <Square :size="15" />取消任务
              </button>
              <button type="button" :disabled="busy || selected.running" @click="viewSource">
                <Code :size="16" />策略源码
              </button>
              <button
                v-if="
                  selected.status === 'qualified' &&
                  (selected.request.run_mode || 'curve') === 'curve' &&
                  !installed[selectedId] &&
                  !saved[selectedId]
                "
                type="button"
                :disabled="busy || active"
                @click="install"
              >
                <Upload :size="16" />保存策略
              </button>
              <button
                v-if="installed[selectedId] && !cacheRun[selectedId]"
                type="button"
                :disabled="busy || active"
                @click="exportCache"
              >
                <Play :size="16" />回测并导出缓存
              </button>
              <a v-if="installed[selectedId]" :href="`/strategies/${installed[selectedId]}`"
                ><ExternalLink :size="16" />策略详情</a
              >
              <button v-if="saved[selectedId]" type="button" :disabled="busy || active" @click="replaySaved">
                <Play :size="16" />重跑已保存策略
              </button>
            </div>
            <p v-if="saved[selectedId]" class="codex-current">已保存到个人策略库：{{ saved[selectedId] }}</p>
            <form
              v-if="selected.can_steer || selected.can_continue"
              class="codex-follow-up"
              @submit.prevent="sendFollowUp"
            >
              <label for="codex-follow-up">补充策略要求</label>
              <textarea
                id="codex-follow-up"
                v-model="followUp"
                maxlength="6000"
                rows="3"
                placeholder="在原回测条件下继续研究"
                :disabled="busy"
              />
              <button type="submit" :disabled="busy || !followUp.trim() || (!selected.running && active)">
                {{ selected.running ? '提交补充要求' : '继续研究' }}
              </button>
            </form>
            <p v-if="followUpStatus" class="codex-current" role="status">{{ followUpStatus }}</p>
            <p v-if="cacheRun[selectedId]" class="codex-current">缓存导出任务已提交：{{ cacheRun[selectedId] }}</p>
            <div class="codex-table-scroll">
              <table v-if="selected.results.length">
                <thead>
                  <tr>
                    <th>轮次</th>
                    <th>回测</th>
                    <th>累计收益</th>
                    <th>最大回撤</th>
                    <th>实际胜率</th>
                  </tr>
                </thead>
                <tbody>
                  <template v-for="result in selected.results" :key="result.iteration"
                    ><tr>
                      <td>{{ result.iteration }}</td>
                      <td>
                        {{
                          result.validated
                            ? '单股验证通过'
                            : result.qualified
                              ? '达标'
                              : result.valid
                                ? '未达标'
                                : '无效'
                        }}
                      </td>
                      <td>{{ percent(result.metrics?.cum_return) }}</td>
                      <td>{{ percent(result.metrics?.max_drawdown) }}</td>
                      <td>{{ percent(result.metrics?.actual_segment_win_rate) }}</td>
                    </tr>
                    <tr v-if="result.error">
                      <td colspan="5" class="iteration-error">{{ result.error }}</td>
                    </tr></template
                  >
                </tbody>
              </table>
            </div>
            <details
              v-for="result in selected.results.filter((item) => item.panel_debug?.status)"
              :key="`debug-${result.iteration}`"
              class="codex-panel-debug"
            >
              <summary>
                第 {{ result.iteration }} 轮 · 股票 {{ result.panel_debug?.stock_code }} 的截面特征与信号
              </summary>
              <p v-if="result.panel_debug?.status !== 'available'">该股票在本轮完整 panel 中没有可查看的数据。</p>
              <template v-else>
                <p>共 {{ result.panel_debug?.row_count }} 行。截面使用完整股票池；实际成交以交易账本为准。</p>
                <p v-if="result.panel_debug?.preview_truncated">
                  当前为有限预览，完整数据保存在本轮 panel_debug.csv 产物中。
                </p>
                <div class="codex-table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th v-for="column in result.panel_debug?.columns" :key="column">{{ column }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(row, index) in result.panel_debug?.rows" :key="index">
                        <td v-for="column in result.panel_debug?.columns" :key="column">{{ row[column] ?? '—' }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </template>
            </details>
            <div v-if="showSource" class="codex-source">
              <div>
                <h3>strategy.py</h3>
                <button type="button" :disabled="!runConfig" @click="download('config.ini', runConfig)">
                  <Download :size="16" />下载运行配置</button
                ><button
                  class="icon-command"
                  type="button"
                  title="下载策略源码"
                  aria-label="下载策略源码"
                  :disabled="!source"
                  @click="download()"
                >
                  <Download :size="16" />
                </button>
              </div>
              <pre>{{ source || '暂无有效源码' }}</pre>
              <details v-if="runConfig">
                <summary>固定运行配置</summary>
                <pre>{{ runConfig }}</pre>
              </details>
            </div>
          </div>
        </div>
      </section>
    </div>
    <PortfolioExplanationDialog
      v-if="showPortfolioExplanation"
      :open="showPortfolioExplanation"
      :selected-engine="portfolioEngine"
      :engines="capabilities.engines"
      :run-mode="runMode"
      :selection-locked="busy || active"
      @close="showPortfolioExplanation = false"
      @select="applyPortfolioExplanation"
    />
  </div>
</template>

<style scoped>
.codex-page {
  max-width: 1500px;
  margin: 0 auto;
  padding: 28px 24px;
  letter-spacing: 0;
}
fieldset {
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
}
.codex-help {
  font-size: 12px;
  line-height: 1.7;
  color: var(--ui-text-muted);
}
.codex-engine-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}
.codex-engine-heading .codex-explanation-button {
  min-height: 28px;
  padding: 4px 0;
  border: 0;
  color: var(--ui-primary);
  background: transparent;
}
.codex-weight-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 85px auto;
  gap: 8px;
  align-items: end;
  margin-bottom: 10px;
}
.codex-heading,
.codex-account,
.codex-results-header,
.codex-detail-heading,
.codex-toolbar,
.codex-source > div {
  display: flex;
  align-items: center;
  gap: 10px;
}
.codex-heading {
  justify-content: space-between;
  flex-wrap: wrap;
  margin-bottom: 24px;
}
h1 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 21px;
  margin: 0;
}
h2 {
  font-size: 16px;
  margin: 0 0 18px;
}
h3 {
  font-size: 13px;
  margin: 22px 0 12px;
}
.codex-account {
  font-size: 12px;
  flex-wrap: wrap;
  color: var(--ui-text-muted);
}
.account-indicator {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #9a9da1;
}
.account-indicator.connected {
  background: #16834c;
}
button,
.codex-toolbar a,
.codex-account a {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 34px;
  padding: 7px 11px;
  border: 1px solid var(--ui-border);
  border-radius: 4px;
  background: var(--ui-surface);
  color: var(--ui-text);
  font: inherit;
  font-size: 12px;
  text-decoration: none;
  cursor: pointer;
}
button:hover {
  background: var(--ui-surface-subtle);
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
.icon-command {
  width: 34px;
  padding: 7px;
  flex-shrink: 0;
}
.codex-workspace {
  display: grid;
  grid-template-columns: minmax(300px, 370px) minmax(0, 1fr);
  gap: 28px;
  border-top: 1px solid var(--ui-border);
}
.codex-request {
  padding: 24px 28px 0 0;
  border-right: 1px solid var(--ui-border);
}
label {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 12px;
  color: var(--ui-text-muted);
}
input,
select,
textarea {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  border: 1px solid var(--ui-border);
  border-radius: 4px;
  background: var(--ui-surface);
  color: var(--ui-text);
  padding: 9px 10px;
  font: inherit;
  font-size: 13px;
}
textarea {
  resize: vertical;
  line-height: 1.7;
  margin: 8px 0 18px;
}
input:focus,
textarea:focus,
select:focus {
  outline: 2px solid var(--ui-primary);
  outline-offset: 1px;
}
.codex-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 14px;
}
.codex-primary {
  width: 100%;
  margin-top: 24px;
  background: var(--ui-primary);
  color: white;
  border-color: var(--ui-primary);
}
.codex-primary:hover {
  background: var(--ui-primary);
  opacity: 0.9;
}
.codex-results {
  min-width: 0;
  padding-top: 24px;
}
.codex-results-header {
  justify-content: space-between;
}
.codex-results-header > span {
  font-size: 12px;
  color: var(--ui-text-muted);
}
.codex-task-layout {
  display: grid;
  grid-template-columns: 170px minmax(0, 1fr);
  gap: 20px;
}
.codex-history {
  display: flex;
  flex-direction: column;
  gap: 0;
  border-right: 1px solid var(--ui-border);
  padding-right: 12px;
  max-height: 650px;
  overflow: auto;
}
.codex-history button {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  border: 0;
  border-radius: 3px;
  padding: 12px 9px;
  width: 100%;
}
.codex-history strong {
  font-size: 12px;
  font-weight: 500;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.codex-history span {
  font-size: 11px;
  color: var(--ui-text-muted);
}
.codex-history button[aria-current] {
  background: var(--ui-surface-subtle);
  box-shadow: inset 2px 0 var(--ui-primary);
}
.codex-detail {
  min-width: 0;
}
.codex-detail-heading {
  justify-content: space-between;
}
.codex-detail-heading h3 {
  margin: 0;
  font-size: 16px;
}
.codex-detail-heading span {
  font-size: 12px;
  color: var(--ui-text-muted);
}
.codex-request-text {
  font-size: 13px;
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.codex-run-conditions {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 11px;
  color: var(--ui-text-muted);
}
progress {
  width: 100%;
  height: 5px;
  margin: 18px 0 6px;
  accent-color: var(--ui-primary);
}
.codex-current {
  color: var(--ui-text-muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.codex-toolbar {
  flex-wrap: wrap;
  margin: 22px 0;
}
.codex-table-scroll {
  overflow-x: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  white-space: nowrap;
}
th,
td {
  border-bottom: 1px solid var(--ui-border);
  padding: 11px 8px;
  text-align: right;
}
th {
  font-weight: 500;
  color: var(--ui-text-muted);
}
th:first-child,
td:first-child {
  text-align: left;
}
.iteration-error {
  white-space: normal;
  overflow-wrap: anywhere;
  color: #bf4545;
}
.codex-error {
  background: rgba(193, 57, 57, 0.07);
  border-left: 3px solid #c13939;
  color: var(--ui-text);
  padding: 12px;
  font-size: 12px;
  line-height: 1.7;
  margin: 14px 0;
  overflow-wrap: anywhere;
}
.codex-empty {
  min-height: 300px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 14px;
  color: var(--ui-text-faint);
  font-size: 13px;
}
.codex-source {
  border-top: 1px solid var(--ui-border);
  margin-top: 24px;
}
.codex-source > div {
  justify-content: space-between;
}
pre {
  max-height: 450px;
  overflow: auto;
  background: var(--ui-surface-subtle);
  padding: 14px;
  font-size: 12px;
  line-height: 1.7;
}
.codex-auth {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}
.codex-auth input {
  max-width: 320px;
}
.codex-follow-up {
  display: grid;
  gap: 8px;
  margin: 16px 0;
}
.codex-follow-up button {
  justify-self: start;
}
@media (max-width: 1100px) {
  .codex-task-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .codex-history {
    flex-direction: row;
    border: 0;
    border-bottom: 1px solid var(--ui-border);
    padding: 0 0 12px;
  }
  .codex-history button {
    flex: 0 0 150px;
  }
}
@media (max-width: 760px) {
  .codex-page {
    padding: 20px 16px;
  }
  .codex-workspace {
    grid-template-columns: minmax(0, 1fr);
    gap: 28px;
  }
  .codex-request {
    border-right: 0;
    padding-right: 0;
  }
  .codex-results {
    border-top: 1px solid var(--ui-border);
  }
  .codex-account {
    width: 100%;
  }
  .codex-fields {
    gap: 12px;
  }
}
</style>
