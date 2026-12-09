<script setup lang="ts">
import WorkspaceHeading from '../../components/WorkspaceHeading.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Bot,
  Check,
  ChevronDown,
  ExternalLink,
  FileText,
  ListFilter,
  LogIn,
  Play,
  Plus,
  Search,
  RefreshCw,
  Settings2,
  Sparkles,
  Trash2,
  X,
} from '@lucide/vue'
import { deleteJson, getJson, HttpError, postJson } from '../../api/http'
import { readStoredAccessToken } from '../../api/access-auth'
import { readStoredCodexToken, storeCodexToken } from '../../api/codex-auth'
import type { BacktestProgress } from '../../types/library'
import {
  cacheExportTasks,
  isCacheExportTaskActive,
  refreshCacheExportTask,
  trackCacheExportTask,
} from '../../stores/cacheExportStore'

import { useProductionDraft } from './useProductionDraft'
import {
  forgetWorkspaceTask,
  prepareProductionHistoryMerge,
  trackProduction,
  workspaceTasks,
} from '../../stores/workspaceTasks'
import CodexRunCard from './CodexRunCard.vue'
import CodexBriefPanel from './CodexBriefPanel.vue'
import PortfolioRulesDemo from './PortfolioRulesDemo.vue'
import type { Run } from './codexTypes'
import { policyForRequest, type Capabilities } from './codexPolicies'
import {
  formatRecordTime,
  groupRunRecords,
  portfolioRuleLabel,
  runRecordTime,
  serviceMessage,
} from './codexPresentation'
interface Account {
  valid_backtests_only?: boolean
  operator?: boolean
  available: boolean
  authenticated: boolean
  models: { id: string; name: string; default: boolean }[]
  error?: string
}
const capabilities = ref<Capabilities>({ engines: [], modes: [] })
const capabilitiesReady = ref(false)
const portfolioEngine = ref('slot_broker')
const selectableEngines = computed(() => capabilities.value.engines.filter((item) => item.selectable === true))
const historicalEngine = computed(() => !selectableEngines.value.some((item) => item.id === portfolioEngine.value))
const defaultEngine = (mode: string) => selectableEngines.value.find((item) => item.modes?.includes(mode))?.id || ''
const runMode = ref('curve')
const singleStock = ref('300001.SZ')
const panelDebugStock = ref('')
const targetExposure = ref(100)
const maxPositions = ref(5)
const frequency = ref('daily')
const weights = ref([{ symbol: '300001.SZ', percent: 100 }])
const weightTotal = computed(() => weights.value.reduce((sum, item) => sum + Number(item.percent), 0))
const engineCapability = computed(() => capabilities.value.engines.find((item) => item.id === portfolioEngine.value))
const inputPolicy = computed(() =>
  runMode.value === 'single'
    ? capabilities.value.modes.find((item) => item.id === 'single')?.input_policy
    : engineCapability.value?.profiles?.[runMode.value],
)
const configured = computed(() => inputPolicy.value?.input_kind === 'fixed_weights')
const dynamic = computed(() => inputPolicy.value?.input_kind === 'target_weights')
const usesSlots = computed(() => inputPolicy.value?.input_kind === 'slots')
const requiresModel = computed(() => inputPolicy.value?.requires_model === true)
watch(runMode, (value) => {
  if (value !== 'single' && !engineCapability.value?.modes?.includes(value))
    portfolioEngine.value = defaultEngine(value)
})
watch(
  inputPolicy,
  (value) => {
    if (value?.default_frequency) frequency.value = value.default_frequency
  },
  { flush: 'sync' },
)
const account = ref<Account | null>(null)
const budgetNoun = computed(() => (account.value?.valid_backtests_only === false ? '回测' : '有效回测'))
const runs = ref<Run[]>([])
const selectedId = ref('')
const requestedTask = new URLSearchParams(window.location.search).get('task') || ''
let requestedTaskLoaded = false
const selected = computed(() => runs.value.find((run) => run.task_id === selectedId.value))
const active = computed(() => runs.value.some((run) => run.running))
const requirement = ref('')
const DEFAULT_MODEL = 'gpt-5.6-sol'
const model = ref(DEFAULT_MODEL)
const modelOptions = computed(() =>
  (account.value?.models || []).map((item) => ({
    ...item,
    disabled: /astra/i.test(`${item.id} ${item.name}`),
  })),
)
const selectedModel = computed(() => modelOptions.value.find((item) => item.id === model.value))
const blockedModel = computed(() => selectedModel.value?.disabled || /astra/i.test(model.value))
const startDate = ref('2024-01-01')
const today = new Date()
const endDate = ref(
  `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`,
)
const iterations = ref(20)
const slotsJ = ref(3)
const slotsI = ref(2)
const minReturn = ref<number | string>(100)
const maxDrawdown = ref<number | string>(30)
const minWinRate = ref<number | string>('')
const token = ref(readStoredCodexToken() || readStoredAccessToken())
const needsAuth = ref(false)
const error = ref('')
const busy = ref(false)
const loading = ref(true)
const loginUrl = ref('')
const runConfig = ref('')
const showConfig = ref(false)
const installed = ref<Record<string, string>>({})
const saved = ref<Record<string, string>>({})
const followUp = ref('')
const followUpStatus = ref('')
let authGeneration = 0
const draft = useProductionDraft(
  {
    runMode,
    portfolioEngine,
    requirement,
    model,
    startDate,
    endDate,
    iterations,
    slotsJ,
    slotsI,
    minReturn,
    maxDrawdown,
    minWinRate,
    singleStock,
    panelDebugStock,
    targetExposure,
    maxPositions,
    frequency,
    weights,
  },
  selectedId,
)
const historySearch = ref('')
const historyFilter = ref('all')
const historyOpen = ref(false)
const advancedOpen = ref(false)
const conditionsOpen = ref(true)
const filteredRuns = computed(() =>
  runs.value.filter((run) => {
    const matchesStatus =
      historyFilter.value === 'all' || (historyFilter.value === 'running' ? run.running : run.status === 'qualified')
    return (
      matchesStatus &&
      `${run.request.requirement} ${run.task_id}`
        .toLocaleLowerCase()
        .includes(historySearch.value.trim().toLocaleLowerCase())
    )
  }),
)
const runningCount = computed(() => runs.value.filter((run) => run.running).length)
const historyGroups = computed(() => groupRunRecords(filteredRuns.value))
const settingsForm = ref<HTMLFormElement | null>(null)
const workspaceTitle = ref<HTMLElement | null>(null)
const deleteDialog = ref<HTMLElement | null>(null)
const deleteTarget = ref<Run | null>(null)
const deleteError = ref('')
const deleteFeedback = ref('')
const deleting = ref(false)
const deletedRunIds = new Set<string>()
let deleteTrigger: HTMLElement | null = null
let previousBodyOverflow: string | undefined
const deletionBlocked = computed(() => !!runs.value.find((run) => run.task_id === deleteTarget.value?.task_id)?.running)
function restoreDeleteScroll() {
  if (previousBodyOverflow == null) return
  document.body.style.overflow = previousBodyOverflow
  previousBodyOverflow = undefined
}
watch(deleteTarget, (target) => {
  if (!target) restoreDeleteScroll()
  else if (previousBodyOverflow == null) {
    previousBodyOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  }
})
const configurationSummary = computed(() => {
  const mode = capabilityLabel(runMode.value, true)
  if (runMode.value === 'single') return `${mode} · ${singleStock.value}`
  const allocation = configured.value
    ? `${weights.value.length} 只股票`
    : dynamic.value
      ? `${targetExposure.value}% 仓位 · 最多 ${maxPositions.value} 只`
      : `${slotsJ.value} 组 × ${slotsI.value} 只`
  return `${mode} · ${capabilityLabel(portfolioEngine.value)} · ${allocation}`
})
const strategyDisabled = computed(
  () =>
    busy.value ||
    needsAuth.value ||
    active.value ||
    !capabilitiesReady.value ||
    !inputPolicy.value ||
    (runMode.value !== 'single' && historicalEngine.value) ||
    (runMode.value !== 'single' && !engineCapability.value?.modes?.includes(runMode.value)) ||
    (requiresModel.value &&
      (!account.value?.authenticated || !requirement.value.trim() || !selectedModel.value || blockedModel.value)) ||
    (configured.value && Math.abs(weightTotal.value - 100) > 0.000001),
)
const submissionHint = computed(() => {
  if (busy.value) return '正在处理请求…'
  if (needsAuth.value) return '请先填写访问令牌并连接。'
  if (active.value) return '当前任务正在运行，你可以先编辑并保存下一份草稿，结束后再提交。'
  if (!capabilitiesReady.value) return '正在加载配置…'
  if (!inputPolicy.value) return '此组合缺少可用的输入协议，请重新选择。'
  if (runMode.value !== 'single' && historicalEngine.value) return '请选择新的组合方式后提交。'
  if (runMode.value !== 'single' && !engineCapability.value?.modes?.includes(runMode.value))
    return '当前模式不支持此组合方式，请重新选择。'
  if (configured.value) return Math.abs(weightTotal.value - 100) > 0.000001 ? '请将股票权重合计调整为 100%。' : ''
  if (!account.value?.authenticated) return '请先连接策略服务。'
  if (blockedModel.value) return 'Astra 暂不可选，请选择其他模型。'
  if (!selectedModel.value) return '所选模型当前不可用，请选择其他模型。'
  return ''
})
const starters = [
  {
    label: '趋势动量',
    text: '生成 A 股日线趋势动量策略：结合价格趋势与成交量确认买入，按动量强度排序，并设置明确的离场和风险控制规则。',
  },
  {
    label: '回调修复',
    text: '生成 A 股日线回调修复策略：在中期上升趋势中寻找缩量回调后的企稳信号，按修复强度排序，并定义趋势失效时的离场规则。',
  },
  {
    label: '风险控制',
    text: '生成 A 股日线策略：选择趋势稳定、波动较低的股票，明确买入确认、排序、止盈与止损规则，重点控制组合回撤。',
  },
]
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
async function focusRequest() {
  await nextTick()
  settingsForm.value?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  settingsForm.value?.querySelector<HTMLTextAreaElement>('textarea')?.focus()
}
function useStarter(text: string) {
  requirement.value = text
  void focusRequest()
}
function newTask() {
  draft.offerRestore()
  selectedId.value = ''
  requirement.value = ''
  model.value = DEFAULT_MODEL
  iterations.value = inputPolicy.value?.default_iterations ?? 20
  if (historicalEngine.value)
    portfolioEngine.value = defaultEngine(runMode.value === 'single' ? 'curve' : runMode.value)
  runConfig.value = ''
  showConfig.value = false
  error.value = ''
  historySearch.value = ''
  historyFilter.value = 'all'
  historyOpen.value = false
  conditionsOpen.value = true
  advancedOpen.value = false
  void nextTick(focusRequest)
}
function reuseConditions() {
  const run = selected.value
  if (!run) return
  newTask()
  restoreConditions(run)
  if (blockedModel.value) model.value = DEFAULT_MODEL
  requirement.value = run.request.requirement
  minReturn.value = run.request.min_return == null ? '' : run.request.min_return * 100
  maxDrawdown.value = run.request.max_drawdown == null ? '' : run.request.max_drawdown * 100
  minWinRate.value = run.request.min_win_rate == null ? '' : run.request.min_win_rate * 100
  conditionsOpen.value = true
}
function restoreConditions(run?: Run) {
  if (!run) return
  const request = run.request
  const isoDate = (date: string) =>
    /^\d{8}$/.test(date) ? `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6)}` : date
  startDate.value = isoDate(request.start_date)
  endDate.value = isoDate(request.end_date)
  runMode.value = request.run_mode || 'curve'
  portfolioEngine.value = request.portfolio_engine || defaultEngine('curve')
  if (request.model) model.value = request.model
  if (request.single_stock_code) singleStock.value = request.single_stock_code
  panelDebugStock.value = request.panel_debug_stock || ''
  if (request.iterations) iterations.value = request.iterations
  if (request.portfolio_num_j) slotsJ.value = request.portfolio_num_j
  if (request.portfolio_num_i) slotsI.value = request.portfolio_num_i
  if (request.target_exposure != null) targetExposure.value = request.target_exposure * 100
  if (request.max_positions) maxPositions.value = request.max_positions
  if (request.rebalance_frequency) frequency.value = request.rebalance_frequency
  if (request.target_weights)
    weights.value = Object.entries(request.target_weights).map(([symbol, value]) => ({ symbol, percent: value * 100 }))
  if ('min_return' in request) minReturn.value = request.min_return == null ? '' : request.min_return * 100
  if ('max_drawdown' in request) maxDrawdown.value = request.max_drawdown == null ? '' : request.max_drawdown * 100
  if ('min_win_rate' in request) minWinRate.value = request.min_win_rate == null ? '' : request.min_win_rate * 100
}
async function submitStrategy() {
  if (strategyDisabled.value || !settingsForm.value) return
  // Reveal invalid controls before native validation tries to focus a closed section.
  const invalid = Array.from(
    settingsForm.value.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>(
      'input, select, textarea',
    ),
  ).find((field) => field.willValidate && !field.validity.valid)
  if (invalid) {
    if (invalid.closest('.advanced-settings')) advancedOpen.value = true
    if (invalid.closest('.production-settings')) conditionsOpen.value = true
    await nextTick()
  }
  if (!settingsForm.value.reportValidity()) return
  await submit()
}
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
let refreshing = false
const controller = new AbortController()

function message(cause: unknown) {
  if (cause instanceof HttpError && cause.status === 401) {
    needsAuth.value = true
    return token.value.trim() ? '访问令牌无效或已过期，请重新连接。' : '请输入访问令牌'
  }
  return cause instanceof Error ? serviceMessage(cause.message) : '请求失败'
}
async function refresh(includeAccount = true) {
  if (disposed || refreshing) return
  refreshing = true
  const generation = authGeneration
  const mergeHistory = prepareProductionHistoryMerge()
  try {
    const [status, history, choices] = await Promise.all([
      includeAccount
        ? getJson<Account>('/api/codex/status', controller.signal, 'codex')
        : Promise.resolve(account.value),
      getJson<{ runs: Run[] }>('/api/codex/runs', controller.signal, 'codex'),
      capabilitiesReady.value
        ? Promise.resolve(capabilities.value)
        : getJson<Capabilities>('/api/codex/capabilities', controller.signal, 'codex'),
    ])
    if (disposed || generation !== authGeneration) return
    account.value = status
    capabilities.value = choices
    capabilitiesReady.value = true
    const visibleRun = (run: Run) => !deletedRunIds.has(run.task_id)
    runs.value = mergeHistory(history.runs.filter(visibleRun)).filter(visibleRun)
    if (requestedTask && !requestedTaskLoaded && runs.value.some((run) => run.task_id === requestedTask)) {
      selectedId.value = requestedTask
      requestedTaskLoaded = true
    }
    for (const run of runs.value) {
      if (run.installed_strategy) installed.value[run.task_id] = run.installed_strategy
      if (run.saved_strategy) saved.value[run.task_id] = run.saved_strategy
    }
    if (status?.authenticated) loginUrl.value = ''
    needsAuth.value = false
  } catch (cause) {
    if (!disposed && generation === authGeneration) {
      const detail = message(cause)
      error.value = cause instanceof HttpError && cause.status === 401 && !token.value.trim() ? '' : detail
    }
  } finally {
    if (generation === authGeneration) {
      loading.value = false
      refreshing = false
    }
  }
}
function submitAccessToken() {
  storeCodexToken(token.value.trim())
  authGeneration += 1
  for (const task of workspaceTasks.value.filter((item) => item.kind === 'production')) forgetWorkspaceTask(task.key)
  account.value = null
  loginUrl.value = ''
  capabilitiesReady.value = false
  runs.value = []
  selectedId.value = ''
  installed.value = {}
  saved.value = {}
  runConfig.value = ''
  showConfig.value = false
  followUp.value = ''
  followUpStatus.value = ''
  deletedRunIds.clear()
  error.value = ''
  refreshing = false
  void refresh()
}

async function poll() {
  await refresh(!account.value || !!loginUrl.value)
  if (!disposed) timer = setTimeout(poll, active.value ? 1000 : 3000)
}
async function command<T extends { error?: string }>(url: string, data: unknown): Promise<T> {
  const generation = authGeneration
  const response = await postJson<T>(url, data, url.startsWith('/api/codex/') ? 'codex' : true)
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
  if (strategyDisabled.value) return
  await act(async () => {
    const result = await command<{ run: Run; error?: string }>('/api/codex/runs', {
      requirement: requirement.value,
      model: model.value,
      start_date: startDate.value,
      end_date: endDate.value,
      portfolio_engine: runMode.value === 'single' ? null : portfolioEngine.value,
      run_mode: runMode.value,
      iterations: configured.value ? inputPolicy.value!.default_iterations : iterations.value,
      ...(usesSlots.value ? { portfolio_num_j: slotsJ.value, portfolio_num_i: slotsI.value } : {}),
      ...(runMode.value === 'single' ? { single_stock_code: singleStock.value } : {}),
      ...(inputPolicy.value?.panel_debug && panelDebugStock.value.trim()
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
        !inputPolicy.value?.win_rate_target || minWinRate.value === '' ? null : Number(minWinRate.value) / 100,
    })
    selectedId.value = result.run.task_id
    draft.discard()
    trackProduction(result.run)
    historyFilter.value = 'all'
    runs.value = [result.run, ...runs.value.filter((item) => item.task_id !== result.run.task_id)]
    requirement.value = ''
    runConfig.value = ''
    showConfig.value = false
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
async function resume() {
  const id = selectedId.value
  await act(async () => {
    await command(`/api/codex/runs/${id}/resume`, {})
    await refresh()
  })
}
async function viewConfig() {
  const id = selectedId.value
  await act(async () => {
    const result = await getJson<{ config: string }>(`/api/codex/runs/${id}/config`, controller.signal, 'codex')
    if (selectedId.value === id) {
      runConfig.value = result.config || ''
      showConfig.value = true
    }
  })
}
function select(run: Run) {
  selectedId.value = run.task_id
  restoreConditions(run)
  runConfig.value = ''
  showConfig.value = false
  historyOpen.value = false
  error.value = ''
}
async function openDeleteDialog(run: Run, event: Event) {
  if (busy.value || run.running) return
  deleteTrigger = event.currentTarget as HTMLElement | null
  deleteTarget.value = run
  deleteError.value = ''
  await nextTick()
  deleteDialog.value?.querySelector<HTMLElement>('[data-delete-cancel]')?.focus()
}
async function restoreDeleteFocus() {
  await nextTick()
  if (deleteTrigger?.isConnected) deleteTrigger.focus()
  else workspaceTitle.value?.focus()
  deleteTrigger = null
}
function closeDeleteDialog() {
  if (deleting.value) return
  deleteTarget.value = null
  deleteError.value = ''
  void restoreDeleteFocus()
}
function handleDeleteKeydown(event: KeyboardEvent) {
  if (!deleteTarget.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    closeDeleteDialog()
    return
  }
  if (event.key !== 'Tab') return
  const focusable = Array.from(deleteDialog.value?.querySelectorAll<HTMLElement>('button:not(:disabled)') || [])
  const first = focusable[0]
  const last = focusable.at(-1)
  if (!first || !last) {
    event.preventDefault()
    deleteDialog.value?.focus()
  } else if (!deleteDialog.value?.contains(document.activeElement)) {
    event.preventDefault()
    ;(event.shiftKey ? last : first).focus()
  } else if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
async function confirmDelete() {
  const target = deleteTarget.value
  if (!target || busy.value || deletionBlocked.value) return
  busy.value = true
  deleting.value = true
  deleteError.value = ''
  let removed = false
  try {
    const response = await deleteJson<{ deleted?: boolean; task_id?: string; error?: string }>(
      `/api/codex/runs/${encodeURIComponent(target.task_id)}`,
      true,
    )
    if (disposed) return
    if (
      response.status !== 404 &&
      (!response.ok || !response.data?.deleted || response.data.task_id !== target.task_id)
    )
      throw new HttpError(response.status, response.data?.error || '未能确认删除结果，请重试。')
    const index = filteredRuns.value.findIndex((run) => run.task_id === target.task_id)
    deletedRunIds.add(target.task_id)
    runs.value = runs.value.filter((run) => run.task_id !== target.task_id)
    delete installed.value[target.task_id]
    if (selectedId.value === target.task_id) {
      const next = filteredRuns.value[Math.max(0, index)] || filteredRuns.value.at(-1) || runs.value[0]
      if (next) select(next)
      else newTask()
    }
    deleteFeedback.value = response.status === 404 ? '该生产记录已不存在，列表已更新。' : '生产记录已删除。'
    deleteTarget.value = null
    removed = true
  } catch (cause) {
    if (!disposed) {
      deleteError.value = message(cause)
      if (cause instanceof HttpError && cause.status === 409) await refresh(false)
    }
  } finally {
    busy.value = false
    deleting.value = false
    if (removed && !disposed) {
      deleteTrigger = null
      void restoreDeleteFocus()
    }
  }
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
async function exportCache() {
  const id = selectedId.value
  const strategyName = installed.value[id]
  if (!strategyName || isCacheExportTaskActive(cacheExportTasks.value[id])) return
  await act(async () => {
    const result = await command<{ progress: BacktestProgress; error?: string }>('/api/strategy-runs', {
      names: [strategyName],
    })
    trackCacheExportTask(id, strategyName, result.progress)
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

function downloadConfig() {
  const url = URL.createObjectURL(new Blob([runConfig.value], { type: 'text/plain;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'config.ini'
  anchor.click()
  URL.revokeObjectURL(url)
}
function capabilityLabel(id: string | null | undefined, mode = false) {
  if (!mode) {
    const item = capabilities.value.engines.find((item) => item.id === id)
    return item?.selectable ? item.label : portfolioRuleLabel(id)
  }
  return capabilities.value.modes.find((item) => item.id === id)?.label || '未设置'
}
onMounted(() => {
  window.addEventListener('keydown', handleDeleteKeydown)
  void poll()
})
onBeforeUnmount(() => {
  disposed = true
  restoreDeleteScroll()
  window.removeEventListener('keydown', handleDeleteKeydown)
  controller.abort()
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div class="codex-page">
    <WorkspaceHeading class="codex-heading" title="策略生产" :icon="Bot"
      ><template #meta>设定回测目标，跟踪策略的迭代记录。</template>
      <div class="codex-account">
        <PortfolioRulesDemo
          :engine="selected ? selected.request.portfolio_engine || '' : portfolioEngine"
          :demo-kind="
            selected
              ? (policyForRequest(selected.request, capabilities)?.demo_kind ?? null)
              : (inputPolicy?.demo_kind ?? null)
          "
        />
        <span class="connection-state"
          ><i class="account-indicator" :class="{ connected: account?.authenticated }"></i>
          {{ loading ? '连接中' : account?.authenticated ? '策略服务已连接' : '策略服务未连接' }}
        </span>
        <button type="button" aria-label="刷新连接状态" :disabled="busy" @click="refresh()">
          <RefreshCw :size="15" />
        </button>
        <button
          v-if="account?.operator !== false && !loading && !needsAuth && !account?.authenticated"
          type="button"
          :disabled="busy"
          @click="login"
        >
          <LogIn :size="15" />连接策略服务
        </button>
        <a v-if="loginUrl" :href="loginUrl" target="_blank" rel="noopener noreferrer">
          <ExternalLink :size="15" />完成账号登录
        </a>
      </div>
    </WorkspaceHeading>
    <form v-if="needsAuth" class="codex-auth" @submit.prevent="submitAccessToken">
      <p class="codex-auth-hint">填写访问令牌，连接策略服务并查看生产记录。</p>
      <label for="codex-token">访问令牌</label>
      <input id="codex-token" v-model="token" type="password" autocomplete="off" placeholder="输入访问令牌" required />
      <button type="submit" :disabled="loading || !token.trim()"><Check :size="16" />连接</button>
    </form>
    <div v-if="error || account?.error" role="alert" class="codex-error">
      {{ serviceMessage(error || account?.error) }}
    </div>
    <p v-if="deleteFeedback" class="codex-delete-feedback" role="status">{{ deleteFeedback }}</p>

    <div class="codex-workspace">
      <aside class="codex-sidebar" :class="{ 'is-open': historyOpen }" aria-label="研究记录">
        <div class="sidebar-actions">
          <button type="button" class="new-task" :disabled="busy" @click="newTask"><Plus :size="16" />新建任务</button>
          <button
            type="button"
            class="history-toggle"
            :aria-expanded="historyOpen"
            aria-controls="codex-history-panel"
            @click="historyOpen = !historyOpen"
          >
            <ListFilter :size="15" />记录<ChevronDown :size="12" />
          </button>
        </div>
        <div id="codex-history-panel" class="sidebar-content">
          <label class="codex-task-search"
            ><Search :size="15" /><input
              v-model="historySearch"
              type="search"
              aria-label="搜索生产任务"
              placeholder="搜索记录"
          /></label>
          <div class="sidebar-section-heading">
            <h2>生产记录</h2>
            <span>{{ runs.length }}</span>
          </div>
          <div class="history-filters" role="group" aria-label="筛选生产任务">
            <button type="button" :aria-pressed="historyFilter === 'all'" @click="historyFilter = 'all'">全部</button>
            <button type="button" :aria-pressed="historyFilter === 'running'" @click="historyFilter = 'running'">
              进行中<span v-if="runningCount">{{ runningCount }}</span>
            </button>
            <button type="button" :aria-pressed="historyFilter === 'qualified'" @click="historyFilter = 'qualified'">
              已达标
            </button>
          </div>
          <nav class="codex-history" aria-label="生产任务">
            <div v-for="group in historyGroups" :key="group.label" class="history-run-group">
              <p v-if="group.label" class="history-date-heading">{{ group.label }}</p>
              <div
                v-for="run in group.runs"
                :key="run.task_id"
                class="history-run-row"
                :class="{ 'is-selected': run.task_id === selectedId }"
              >
                <button
                  class="history-run-select"
                  type="button"
                  :aria-current="run.task_id === selectedId ? 'true' : undefined"
                  @click="select(run)"
                >
                  <span class="history-run-title"
                    ><FileText :size="14" /><strong>{{ run.request.requirement || '固定组合回测' }}</strong></span
                  >
                  <span class="history-run-meta"
                    ><i
                      :class="{
                        running: run.running,
                        qualified: run.status === 'qualified',
                        failed: run.status === 'failed',
                      }"
                    ></i>
                    {{ labels[run.status] || run.status
                    }}<span
                      >{{ run.valid_iterations ?? run.results.filter((item) => item.valid).length }} /
                      {{ run.total }} 轮</span
                    >
                  </span>
                  <time class="history-run-time" :datetime="runRecordTime(run)?.date.toISOString()">{{
                    formatRecordTime(run)
                  }}</time>
                </button>
                <button
                  class="history-run-delete"
                  type="button"
                  :aria-label="`删除生产记录：${run.request.requirement || '固定组合回测'}`"
                  :title="run.running ? '请先取消任务，等待停止后再删除' : '删除生产记录'"
                  :disabled="busy || run.running"
                  @click="openDeleteDialog(run, $event)"
                >
                  <Trash2 :size="14" aria-hidden="true" />
                </button>
              </div>
            </div>
            <div v-if="!filteredRuns.length" class="history-empty">
              <FileText :size="20" />
              <p>
                {{
                  loading
                    ? '正在读取任务…'
                    : historySearch || historyFilter !== 'all'
                      ? '没有符合条件的任务'
                      : '暂无记录'
                }}
              </p>
            </div>
          </nav>
        </div>
      </aside>

      <section class="codex-results" aria-label="生产工作区">
        <header v-if="selected" class="workbench-heading">
          <div>
            <span class="workbench-dot"></span>
            <h2 ref="workspaceTitle" tabindex="-1">任务详情</h2>
          </div>
          <div class="workbench-actions">
            <span class="workbench-task-id">任务 {{ selected.task_id.replace(/^codex[-_:]?/i, '').slice(0, 8) }}</span>
            <button class="reuse-conditions" type="button" :disabled="busy" @click="reuseConditions">
              <Plus :size="14" />复用条件新建
            </button>
            <button
              class="workbench-delete"
              type="button"
              :disabled="busy || selected.running"
              :title="selected.running ? '请先取消任务，等待停止后再删除' : '删除这条生产记录'"
              @click="openDeleteDialog(selected, $event)"
            >
              <Trash2 :size="14" aria-hidden="true" />删除记录
            </button>
          </div>
        </header>
        <div v-if="selected" class="codex-detail">
          <CodexBriefPanel
            :key="selected.task_id"
            :request="selected.request"
            :input-policy="policyForRequest(selected.request, capabilities)"
            :mode-label="capabilityLabel(selected.request.run_mode || 'curve', true)"
            :engine-label="
              capabilityLabel(
                selected.request.run_mode === 'single' ? null : selected.request.portfolio_engine || 'slot_broker',
              )
            "
          />
          <CodexRunCard
            :key="selected.task_id"
            :run="selected"
            :input-policy="policyForRequest(selected.request, capabilities)"
            :busy="busy"
            :active="active"
            :installed-strategy="installed[selectedId]"
            :saved-strategy="saved[selectedId]"
            :cache-task="cacheExportTasks[selectedId]"
            :config="runConfig"
            :show-config="showConfig"
            :mode-label="capabilityLabel(selected.request.run_mode || 'curve', true)"
            :engine-label="
              capabilityLabel(
                selected.request.run_mode === 'single' ? null : selected.request.portfolio_engine || 'slot_broker',
              )
            "
            @cancel="cancel"
            @resume="resume"
            @config="viewConfig"
            @install="install"
            @replay-saved="replaySaved"
            @export="exportCache"
            @refresh-cache="refreshCacheExportTask(selectedId)"
            @download-config="downloadConfig"
          />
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
          <p v-if="followUpStatus" role="status">{{ followUpStatus }}</p>
        </div>

        <section v-if="!selected" class="codex-composer" aria-label="新建策略">
          <header class="composer-heading">
            <Sparkles :size="16" />
            <h2 ref="workspaceTitle" tabindex="-1">新建策略</h2>
          </header>
          <form
            id="codex-production-form"
            ref="settingsForm"
            class="codex-request"
            novalidate
            @submit.prevent="submitStrategy"
            @input="draft.saveCurrent"
          >
            <fieldset :disabled="busy">
              <div v-if="draft.recoverable.value" class="production-draft-notice" role="status">
                <span>有一份未提交的草稿</span>
                <button type="button" @click="draft.restore">恢复草稿</button>
                <button type="button" @click="draft.saveCurrent">使用当前内容</button>
              </div>
              <p v-else-if="draft.feedback.value" class="configuration-note" role="status">
                {{ draft.feedback.value }}
              </p>
              <section class="request-section strategy-definition">
                <div class="definition-field-head">
                  <label for="strategy-requirement">{{ configured ? '组合名称' : '策略要求' }}</label
                  ><span>{{ requirement.length.toLocaleString('zh-CN') }} / 12,000</span>
                </div>
                <textarea
                  id="strategy-requirement"
                  v-model="requirement"
                  :required="requiresModel"
                  maxlength="12000"
                  rows="3"
                  :placeholder="configured ? '组合名称（可选）' : '描述选股、买卖和风控规则…'"
                />
                <div v-if="requiresModel" class="starter-prompts">
                  <button v-for="item in starters" :key="item.label" type="button" @click="useStarter(item.text)">
                    {{ item.label }}
                  </button>
                </div>
              </section>
              <details
                class="production-settings"
                :open="conditionsOpen"
                @toggle="conditionsOpen = ($event.target as HTMLDetailsElement).open"
              >
                <summary>
                  <Settings2 :size="15" /><span class="settings-title">生产设置<small>提交后固定</small></span>
                  <span class="configuration-summary">{{ configurationSummary }}</span
                  ><ChevronDown :size="15" />
                </summary>
                <div class="production-configuration-grid">
                  <div class="production-parameters">
                    <section class="configuration-section essential-settings" aria-label="回测区间">
                      <h3>回测区间</h3>
                      <div class="codex-fields">
                        <label>开始日期<input v-model="startDate" type="date" required /></label>
                        <label>结束日期<input v-model="endDate" type="date" required :min="startDate" /></label>
                      </div>
                    </section>
                    <section v-if="runMode !== 'single'" class="configuration-section" aria-label="达标条件">
                      <h3>达标条件</h3>
                      <p class="configuration-note">收益与胜率填下限，回撤填上限；留空表示不限制。</p>
                      <div class="codex-fields">
                        <template v-if="runMode === 'curve'">
                          <label
                            >累计收益下限 (%)<input
                              id="codex-min-return"
                              v-model.number="minReturn"
                              type="number"
                              min="0"
                              step="0.1"
                              placeholder="不限制"
                          /></label>
                          <label
                            >最大回撤上限 (%)<input
                              id="codex-max-drawdown"
                              v-model.number="maxDrawdown"
                              type="number"
                              min="0"
                              max="100"
                              step="0.1"
                              placeholder="不限制"
                          /></label>
                        </template>
                        <label v-if="inputPolicy?.win_rate_target"
                          >实际交易胜率下限 (%)<input
                            id="codex-win-rate"
                            v-model.number="minWinRate"
                            type="number"
                            :required="runMode === 'assess'"
                            min="0"
                            max="100"
                            step="0.1"
                            placeholder="不限制"
                        /></label>
                      </div>
                    </section>
                  </div>
                  <div class="production-portfolio-inputs">
                    <section class="configuration-section" aria-label="持仓配置">
                      <h3>{{ runMode === 'single' ? '验证股票' : '持仓配置' }}</h3>
                      <p v-if="usesSlots" id="codex-holdings-help" class="configuration-note">
                        组合数量是持仓分组数，每组持仓是每组最多持有的股票数。当前 {{ slotsJ }} 组 × {{ slotsI }} 只，共
                        {{ slotsJ * slotsI }} 个持仓槽位。
                        <template v-if="inputPolicy?.demo_kind === 'slots'">
                          初始资金按槽位等分，各槽位独立使用自己的资金，卖出后的余额用于后续补仓。
                        </template>
                      </p>
                      <p v-else-if="dynamic" id="codex-holdings-help" class="configuration-note">
                        目标总仓位是计划投入股票的资产比例，剩余部分保留现金；最多持仓数是同时持有股票的数量上限。
                        按所选调仓频率生成目标权重，下一交易日开盘执行，实际仓位还受风控和成交条件影响。
                      </p>
                      <p v-else-if="configured" id="codex-holdings-help" class="configuration-note">
                        按下方指定的股票和目标权重建立组合，并按所选频率调仓。权重按组合总资产的百分比填写，合计须为
                        100%；两次调仓之间，实际权重会随股价变化。
                      </p>
                      <p v-else id="codex-holdings-help" class="configuration-note">
                        填写需要验证的股票代码，以六位数字加 .SH 或 .SZ 结尾，例如 300001.SZ。
                      </p>
                      <div class="codex-fields">
                        <template v-if="usesSlots"
                          ><label
                            >组合数量<input
                              v-model.number="slotsJ"
                              type="number"
                              required
                              min="1"
                              max="20"
                              step="1"
                              aria-describedby="codex-holdings-help"
                          /></label>
                          <label
                            >每组持仓<input
                              v-model.number="slotsI"
                              type="number"
                              required
                              min="1"
                              max="20"
                              aria-describedby="codex-holdings-help"
                              step="1" /></label
                        ></template>
                        <label v-if="runMode === 'single'"
                          >股票代码<input
                            id="codex-single-stock"
                            v-model="singleStock"
                            required
                            pattern="[0-9]{6}\.(SH|SZ)"
                            aria-describedby="codex-holdings-help"
                            placeholder="300001.SZ"
                        /></label>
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
                              aria-describedby="codex-holdings-help"
                          /></label>
                          <label
                            >最多持仓数<input
                              id="codex-max-positions"
                              v-model.number="maxPositions"
                              type="number"
                              required
                              min="1"
                              max="20"
                              aria-describedby="codex-holdings-help"
                              step="1" /></label
                        ></template>
                        <label v-if="dynamic || configured"
                          >调仓频率<select
                            id="codex-frequency"
                            v-model="frequency"
                            aria-describedby="codex-holdings-help"
                          >
                            <option v-for="item in inputPolicy?.frequencies || []" :key="item.id" :value="item.id">
                              {{ item.label }}
                            </option>
                          </select></label
                        >
                      </div>
                      <div v-if="configured" class="codex-weights">
                        <h4>固定股票权重</h4>
                        <div v-for="(item, index) in weights" :key="index" class="codex-weight-row">
                          <label
                            >股票代码<input
                              v-model="item.symbol"
                              required
                              pattern="[0-9]{6}\.(SH|SZ)"
                              aria-describedby="codex-holdings-help"
                              placeholder="300001.SZ"
                          /></label>
                          <label
                            >权重 (%)<input
                              v-model.number="item.percent"
                              type="number"
                              required
                              min="0.1"
                              max="100"
                              step="0.1"
                              aria-describedby="codex-holdings-help"
                          /></label>
                          <button
                            type="button"
                            :disabled="weights.length === 1"
                            :aria-label="`移除股票 ${index + 1}`"
                            @click="weights.splice(index, 1)"
                          >
                            移除
                          </button>
                        </div>
                        <div class="weight-footer">
                          <button
                            type="button"
                            :disabled="weights.length >= 20"
                            @click="weights.push({ symbol: '', percent: 10 })"
                          >
                            <Plus :size="13" />添加股票
                          </button>
                          <span :class="{ 'weight-invalid': Math.abs(weightTotal - 100) > 0.000001 }"
                            >合计 {{ weightTotal.toFixed(1) }}% / 100%</span
                          >
                        </div>
                        <p class="codex-help">权重合计须为 100%。</p>
                      </div>
                    </section>
                    <section v-if="inputPolicy?.panel_debug" class="configuration-section">
                      <label for="codex-panel-debug-stock">查看单股指标（可选）</label>
                      <input
                        id="codex-panel-debug-stock"
                        v-model="panelDebugStock"
                        placeholder="300001.SZ"
                        pattern="[0-9]{6}\.(SH|SZ)"
                      />
                    </section>
                  </div>
                </div>
                <details
                  class="advanced-settings"
                  :open="advancedOpen"
                  @toggle="advancedOpen = ($event.target as HTMLDetailsElement).open"
                >
                  <summary><span>高级设置</span><ChevronDown :size="15" /></summary>
                  <p v-if="runMode !== 'single' && historicalEngine" class="codex-help">
                    原记录使用{{ portfolioRuleLabel(portfolioEngine) }}，请选择新的组合方式后提交。
                  </p>
                  <p v-if="runMode !== 'curve'" class="codex-help">仅下载结果，不入库。</p>
                  <div class="advanced-body">
                    <label for="codex-mode"
                      >运行模式<select id="codex-mode" v-model="runMode">
                        <option v-for="item in capabilities.modes" :key="item.id" :value="item.id">
                          {{ item.label }}
                        </option>
                      </select></label
                    >
                    <label v-if="runMode !== 'single'" for="codex-engine"
                      >组合方式<select id="codex-engine" v-model="portfolioEngine">
                        <option
                          v-for="item in selectableEngines"
                          :key="item.id"
                          :value="item.id"
                          :disabled="!item.modes?.includes(runMode)"
                        >
                          {{ item.label }}
                        </option>
                      </select></label
                    >
                    <div v-if="!configured" class="request-section-heading advanced-goals-heading">
                      <h3>{{ runMode === 'single' ? '调试条件' : '执行设置' }}</h3>
                    </div>
                    <label v-if="!configured" for="codex-iterations"
                      >最多{{ budgetNoun }}次数<input
                        id="codex-iterations"
                        v-model.number="iterations"
                        type="number"
                        required
                        min="1"
                        :max="inputPolicy?.max_iterations"
                        step="1"
                    /></label>
                    <label v-if="requiresModel" for="codex-model" class="model-field">
                      <span><Bot :size="15" />生成模型</span>
                      <select id="codex-model" v-model="model" required>
                        <option v-if="!selectedModel" :value="model" disabled>{{ model }}（当前不可用）</option>
                        <option v-for="item in modelOptions" :key="item.id" :value="item.id" :disabled="item.disabled">
                          {{ item.name || item.id }}{{ item.id === DEFAULT_MODEL ? '（默认）' : ''
                          }}{{ item.disabled ? '（暂不可选）' : '' }}
                        </option>
                      </select>
                    </label>
                    <p v-if="configured" class="codex-help">固定组合按输入的股票、权重与调仓频率回测 1 次。</p>
                  </div>
                </details>
              </details>
              <div class="request-submit">
                <p class="submit-summary">
                  {{ configured ? '按固定权重回测 1 次' : `最多 ${iterations} 次${budgetNoun} · 达标即停` }}
                </p>
                <button class="codex-primary" type="submit" :disabled="strategyDisabled">
                  <Play :size="15" />{{
                    configured ? '回测固定组合' : runMode === 'single' ? '生成并调试' : '开始生成'
                  }}
                </button>
              </div>
              <p v-if="submissionHint" class="submission-hint" role="status">{{ submissionHint }}</p>
            </fieldset>
          </form>
        </section>
      </section>
    </div>
    <Teleport to="body">
      <div v-if="deleteTarget" class="codex-delete-backdrop" @click.self="closeDeleteDialog">
        <section
          ref="deleteDialog"
          class="codex-delete-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="codex-delete-title"
          aria-describedby="codex-delete-description"
          :aria-busy="deleting"
          tabindex="-1"
        >
          <header>
            <h2 id="codex-delete-title">删除生产记录</h2>
            <button type="button" aria-label="关闭删除确认" :disabled="deleting" @click="closeDeleteDialog">
              <X :size="16" aria-hidden="true" />
            </button>
          </header>
          <div class="codex-delete-content">
            <strong>{{ deleteTarget.request.requirement || '固定组合回测' }}</strong>
            <code>{{ deleteTarget.task_id }}</code>
            <p id="codex-delete-description">删除后，这条记录将从生产记录中移除。已安装策略和导出缓存会保留。</p>
            <p v-if="deletionBlocked" class="codex-delete-error" role="alert">任务正在运行，请先取消并等待停止。</p>
            <p v-if="deleteError" class="codex-delete-error" role="alert">{{ deleteError }}</p>
          </div>
          <footer>
            <button data-delete-cancel type="button" :disabled="deleting" @click="closeDeleteDialog">取消</button>
            <button class="is-danger" type="button" :disabled="deleting || deletionBlocked" @click="confirmDelete">
              {{ deleting ? '删除中…' : '确认删除' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>

<style scoped src="./codex-page.css"></style>
