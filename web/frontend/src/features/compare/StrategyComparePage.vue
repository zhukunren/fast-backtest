<script setup lang="ts">
import WorkspaceHeading from '../../components/WorkspaceHeading.vue'
import { ArrowLeft, ArrowUpRight, GitCompareArrows, RefreshCw, SlidersHorizontal, X } from '@lucide/vue'
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue'
import { fetchEnhancedCompare, fetchLibraryCatalog, fetchLibraryNetValue } from '../../api/strategies'
import BacktestPeriodDialog from '../../components/BacktestPeriodDialog.vue'
import SavedResearchViews from '../../components/SavedResearchViews.vue'
import { startBacktestRun } from '../../api/backtest'
import { trackBacktest, workspaceTasks } from '../../stores/workspaceTasks'
import DataTable from '../../components/DataTable.vue'
import type {
  EnhancedCompareResponse,
  LibraryCatalogResponse,
  NetValuePayload,
  StrategyLibraryItem,
  TableRow,
} from '../../types/library'
import {
  analyzeEvaluationComparability,
  itemEvaluationWindow,
  formatEvaluationWindow,
  type EvaluationComparability,
} from '../catalog/catalogModel'

const CompareChartsPanel = defineAsyncComponent(() => import('../../components/CompareChartsPanel.vue'))
const CompareReturnHeatmapPanel = defineAsyncComponent(() => import('../../components/CompareReturnHeatmapPanel.vue'))
const CorrelationMatrixPanel = defineAsyncComponent(() => import('../../components/CorrelationMatrixPanel.vue'))

interface CompareSeries {
  name: string
  data: Array<number | null>
  color: string
}

interface CompareCurves {
  dates: string[]
  netSeries: CompareSeries[]
  excessSeries: CompareSeries[]
  benchmarkLabel: string
}

interface StrategyData {
  name: string
  values: number[]
}

interface CompareHeatmapStrategy {
  name: string
  title: string
  data: NetValuePayload | null
}

const ENHANCED_COMPARE_COLUMNS = [
  { key: 'rank', label: '排名', align: 'right' as const },
  { key: 'strategy', label: '策略' },
  { key: 'score', label: '评分', align: 'right' as const },
  { key: 'grade', label: '评级', align: 'center' as const },
  { key: 'cum_return', label: '累计收益', align: 'right' as const },
  { key: 'ann_return', label: '年化收益', align: 'right' as const },
  { key: 'max_drawdown', label: '最大回撤', align: 'right' as const },
  { key: 'sharpe', label: 'Sharpe', align: 'right' as const },
  { key: 'calmar', label: 'Calmar', align: 'right' as const },
  { key: 'positive_month_ratio', label: '正收益月', align: 'right' as const },
]

const props = defineProps<{
  names: string[]
  returnTo?: string | null
}>()

const COMPARE_SELECTION_KEY = 'strategy-library:compare-selection'

const loading = ref(true)
const emptySelection = ref(false)
const pickerOpen = ref(false)
const pickerLoading = ref(false)
const pickerError = ref('')
const pickerQuery = ref('')
const pickerItems = ref<StrategyLibraryItem[]>([])
const pickerNames = ref<string[]>([])
const visiblePickerItems = computed(() =>
  pickerItems.value.filter((item) =>
    `${item.title || ''} ${item.name}`.toLowerCase().includes(pickerQuery.value.trim().toLowerCase()),
  ),
)
let pickerController: AbortController | null = null

async function openPicker() {
  pickerOpen.value = true
  pickerNames.value = normalizeNames(props.names).slice(0, 4)
  pickerLoading.value = true
  pickerError.value = ''
  pickerController?.abort()
  const controller = new AbortController()
  pickerController = controller
  try {
    const data = await fetchLibraryCatalog(controller.signal)
    if (controller.signal.aborted) return
    pickerItems.value = data.items
    pickerNames.value = pickerNames.value.filter((name) => data.items.some((item) => item.name === name))
  } catch (error) {
    if (!controller.signal.aborted) pickerError.value = error instanceof Error ? error.message : '策略目录加载失败'
  } finally {
    if (!controller.signal.aborted) pickerLoading.value = false
  }
}
function confirmPicker() {
  if (pickerNames.value.length < 2 || pickerNames.value.length > 4) return
  persistCompareSelection(pickerNames.value)
  pickerOpen.value = false
  navigateWithinApp(buildComparePath(pickerNames.value))
}
const error = ref('')
const enhancedLoading = ref(false)
const enhancedError = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const curves = ref<CompareCurves | null>(null)
const correlationData = ref<{ strategies: StrategyData[]; dates: string[] } | null>(null)
const heatmapStrategies = ref<CompareHeatmapStrategy[]>([])
const enhancedCompare = ref<EnhancedCompareResponse | null>(null)
const comparedNames = ref<string[]>([])
const evaluationComparison = ref<EvaluationComparability>({
  status: 'unknown',
  label: '回测区间待确认',
  windowText: '',
  detail: '未获得完整的回测起止时间。',
})

let loadToken = 0
let enhancedRequestToken = 0
let pageController: AbortController | null = null
let enhancedController: AbortController | null = null

onBeforeUnmount(() => {
  pickerController?.abort()
  loadToken += 1
  enhancedRequestToken += 1
  pageController?.abort()
  enhancedController?.abort()
})

watch(
  () => props.names.join(','),
  () => {
    void loadPage()
  },
  { immediate: true },
)

const selectedEntries = computed<StrategyLibraryItem[]>(() => {
  const byName = new Map((catalog.value?.items ?? []).map((item) => [item.name, item]))
  return comparedNames.value
    .map((name) => byName.get(name))
    .filter((item): item is StrategyLibraryItem => Boolean(item))
})
const selectedEvaluationWindow = computed(() => {
  const windows = selectedEntries.value.map(formatEvaluationWindow).filter(Boolean)
  return new Set(windows).size === 1 ? windows[0] : ''
})
const unifiedDialog = ref(false),
  unifiedPending = ref(false),
  unifiedError = ref('')
const unifiedTaskId = ref(new URLSearchParams(window.location.search).get('task') || '')
const unifiedTask = computed(() =>
  workspaceTasks.value.find((task) => task.kind === 'backtest' && task.id === unifiedTaskId.value),
)
const unifiedDates = computed(() => {
  const windows = selectedEntries.value.map(itemEvaluationWindow)
  const starts = windows
    .map((item) => item.start)
    .filter(Boolean)
    .sort()
  const ends = windows
    .map((item) => item.end)
    .filter(Boolean)
    .sort()
  const start = starts.at(-1) || '',
    end = ends[0] || ''
  return start <= end ? { start, end } : { start: '', end: '' }
})
function openUnifiedBacktest() {
  unifiedError.value = ''
  unifiedDialog.value = true
}
async function submitUnifiedBacktest(dates: { start_time?: string; end_time?: string }) {
  if (unifiedPending.value || !dates.start_time || !dates.end_time) return
  unifiedPending.value = true
  unifiedError.value = ''
  try {
    const names = [...comparedNames.value]
    const response = await startBacktestRun({
      names,
      date_overrides: Object.fromEntries(names.map((name) => [name, dates])),
    })
    if (!response.ok || !response.data?.progress?.task_id) {
      unifiedError.value =
        response.status === 409
          ? '已有回测任务正在执行，请在任务中心查看，结束后再提交本次对比回测。'
          : response.data?.error || '回测提交失败，请重试。'
      return
    }
    unifiedTaskId.value = response.data.progress.task_id
    const href = `${buildComparePath(names)}&task=${encodeURIComponent(unifiedTaskId.value)}`
    trackBacktest(response.data.progress, `${names.length} 个策略 · 统一区间回测`, href)
    window.history.replaceState(window.history.state, '', href)
    unifiedDialog.value = false
  } catch (reason) {
    unifiedError.value = reason instanceof Error ? reason.message : '无法提交回测，请重试。'
  } finally {
    unifiedPending.value = false
  }
}
watch(
  () => unifiedTask.value?.status,
  (status, previous) => {
    if (status === 'completed' && previous && previous !== 'completed') void loadPage()
  },
)
watch(
  () => props.names.join(','),
  () => {
    unifiedTaskId.value = ''
    unifiedDialog.value = false
  },
)
function restoreComparison(values: Record<string, string>) {
  const names = normalizeNames((values.names || '').split(',')).slice(0, 4)
  if (names.length < 2) return
  persistCompareSelection(names)
  navigateWithinApp(buildComparePath(names))
}
interface CompareConclusionItem {
  label: string
  title: string
  value: string
  valueClass: string
  detail: string
}

function metricDirectionClass(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value === 0) return ''
  return value > 0 ? 'metric-up' : 'metric-down'
}

const compareQuickConclusion = computed<{ items: CompareConclusionItem[]; sentence: string }>(() => {
  const entries = selectedEntries.value
  const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
  const highestReturn = entries
    .filter((item) => finite(item.cum_return))
    .sort((left, right) => Number(right.cum_return) - Number(left.cum_return))[0]
  const lowestDrawdown = entries
    .filter((item) => finite(item.max_drawdown))
    .sort((left, right) => Math.abs(Number(left.max_drawdown)) - Math.abs(Number(right.max_drawdown)))[0]
  const riskMetric = entries.some((item) => finite(item.calmar)) ? 'calmar' : 'sharpe'
  const bestRiskAdjusted = entries
    .filter((item) => finite(item[riskMetric]))
    .sort((left, right) => Number(right[riskMetric]) - Number(left[riskMetric]))[0]
  const items: CompareConclusionItem[] = []
  if (highestReturn) {
    items.push({
      label: '累计收益最高',
      title: highestReturn.title || highestReturn.name,
      value: formatPercent(highestReturn.cum_return),
      valueClass: metricDirectionClass(highestReturn.cum_return),
      detail: '按当前共同评估区间',
    })
  }
  if (lowestDrawdown) {
    items.push({
      label: '最大回撤最小',
      title: lowestDrawdown.title || lowestDrawdown.name,
      value: formatDrawdown(lowestDrawdown.max_drawdown),
      valueClass: metricDirectionClass(-Math.abs(Number(lowestDrawdown.max_drawdown))),
      detail: '回撤绝对值较低',
    })
  }
  if (bestRiskAdjusted) {
    items.push({
      label: riskMetric === 'calmar' ? 'Calmar 最优' : 'Sharpe 最优',
      title: bestRiskAdjusted.title || bestRiskAdjusted.name,
      value: formatNumber(bestRiskAdjusted[riskMetric], 2),
      valueClass: '',
      detail: riskMetric === 'calmar' ? '收益与回撤的综合参考' : '收益与波动的综合参考',
    })
  }
  const sentence = items.length
    ? `先看这 ${items.length} 项结果，再进入曲线和明细分析。`
    : '当前指标不足以生成摘要，请直接查看下方对比数据。'
  return { items, sentence }
})
const compareSectionLinks = [
  { id: 'compare-curves', label: '净值曲线' },
  { id: 'compare-summary', label: '策略指标' },
  { id: 'compare-score', label: '评分' },
  { id: 'compare-heatmap', label: '收益热力图' },
  { id: 'compare-correlation', label: '相关性' },
]
const enhancedCompareRows = computed<TableRow[]>(() => {
  const rows = enhancedCompare.value?.rankings ?? enhancedCompare.value?.strategies ?? []
  return rows.map((item, index) => ({
    rank: index + 1,
    strategy: `${String(item.title || item.name)} (${item.name})`,
    score: formatNumber(item.score, 1),
    grade: item.grade || '-',
    cum_return: formatPercent(item.cum_return),
    ann_return: formatPercent(item.ann_return),
    max_drawdown: formatDrawdown(item.max_drawdown),
    sharpe: formatNumber(item.sharpe, 3),
    calmar: formatNumber(item.calmar, 3),
    positive_month_ratio: formatPercent(item.positive_month_ratio),
  }))
})
const catalogReturnHref = computed(() => resolveCatalogReturnHref())

function normalizeNames(names: string[]): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  for (const raw of names) {
    const name = String(raw || '').trim()
    if (!name || seen.has(name)) continue
    seen.add(name)
    out.push(name)
  }
  return out
}

async function loadPage() {
  pageController?.abort()
  enhancedController?.abort()
  enhancedRequestToken += 1
  const currentToken = ++loadToken
  let storedNames: string[] = []
  if (!props.names.length) {
    try {
      const stored: unknown = JSON.parse(window.sessionStorage.getItem(COMPARE_SELECTION_KEY) || '[]')
      if (Array.isArray(stored))
        storedNames = stored.filter((name): name is string => typeof name === 'string').slice(0, 4)
    } catch {
      /* A comparison can still be started with the visible picker. */
    }
  }
  const normalized = normalizeNames(props.names.length ? props.names : storedNames)
  emptySelection.value = normalized.length === 0
  loading.value = true
  error.value = ''
  curves.value = null
  correlationData.value = null
  heatmapStrategies.value = []
  enhancedCompare.value = null
  enhancedLoading.value = false
  enhancedError.value = ''
  comparedNames.value = []
  evaluationComparison.value = {
    status: 'unknown',
    label: '回测区间待确认',
    windowText: '',
    detail: '未获得完整的回测起止时间。',
  }

  if (normalized.length < 2) {
    if (!emptySelection.value) error.value = '请至少选择 2 个策略后再进入对比页。'
    loading.value = false
    return
  }
  if (normalized.length > 4) {
    error.value = '最多同时对比 4 个策略。'
    loading.value = false
    return
  }

  const controller = new AbortController()
  pageController = controller
  try {
    const catalogPayload = await fetchLibraryCatalog(controller.signal)
    if (currentToken !== loadToken) return
    catalog.value = catalogPayload
    const knownNames = new Set(catalogPayload.items.map((item) => item.name))
    const validNames = normalized.filter((name) => knownNames.has(name))
    const unknownNames = normalized.filter((name) => !knownNames.has(name))
    if (validNames.length < 2) {
      const suffix = unknownNames.length ? ` 未找到：${unknownNames.join('、')}。` : ''
      error.value = `至少需要 2 个存在的策略才能对比。${suffix}`
      return
    }

    const payloadResults = await Promise.allSettled(
      validNames.map((name) => fetchLibraryNetValue(name, controller.signal)),
    )
    if (currentToken !== loadToken) return
    const successful: Array<{ name: string; payload: NetValuePayload }> = []
    const failedNames: string[] = [...unknownNames]
    payloadResults.forEach((result, index) => {
      if (result.status === 'fulfilled' && hasUsableNetValue(result.value)) {
        successful.push({ name: validNames[index], payload: result.value })
      } else {
        failedNames.push(validNames[index])
      }
    })
    if (successful.length < 2) {
      const suffix = failedNames.length ? ` 无有效净值：${failedNames.join('、')}。` : ''
      error.value = `至少需要 2 条有效净值曲线才能对比。${suffix}`
      return
    }

    const activeNames = successful.map((item) => item.name)
    const payloads = successful.map((item) => item.payload)
    comparedNames.value = activeNames
    const activeItems = activeNames
      .map((name) => catalogPayload.items.find((item) => item.name === name))
      .filter((item): item is StrategyLibraryItem => Boolean(item))
    evaluationComparison.value = analyzeEvaluationComparability(activeItems)
    curves.value = buildCompareCurves(activeNames, catalogPayload.items, payloads)
    correlationData.value = buildCorrelationData(activeNames, payloads)
    heatmapStrategies.value = buildCompareHeatmapStrategies(
      activeNames,
      catalogPayload.items,
      payloads,
      curves.value.dates,
    )
    if (!curves.value.dates.length) {
      error.value = '所选策略暂无可对比的净值数据，请先完成回测或刷新缓存。'
      return
    }
    loading.value = false
    if (evaluationComparison.value.status === 'incompatible') {
      enhancedError.value = '回测起始日或截止日不一致，增强评分已停用。请先统一回测区间。'
      enhancedLoading.value = false
    } else {
      void loadEnhancedCompare(activeNames, currentToken)
    }
  } catch (err) {
    if (currentToken !== loadToken) return
    if (isAbortError(err)) return
    error.value = err instanceof Error ? err.message : 'compare_load_failed'
  } finally {
    if (pageController === controller) pageController = null
    if (currentToken === loadToken) {
      loading.value = false
    }
  }
}

async function loadEnhancedCompare(names: string[], currentToken = loadToken) {
  enhancedController?.abort()
  const controller = new AbortController()
  enhancedController = controller
  const currentRequestToken = ++enhancedRequestToken
  enhancedLoading.value = true
  enhancedError.value = ''
  enhancedCompare.value = null
  try {
    const result = await fetchEnhancedCompare([...names], controller.signal)
    if (currentToken !== loadToken || currentRequestToken !== enhancedRequestToken) return
    enhancedCompare.value = result
  } catch (reason) {
    if (currentToken !== loadToken || currentRequestToken !== enhancedRequestToken || isAbortError(reason)) return
    enhancedError.value = reason instanceof Error ? reason.message : '增强评分加载失败'
  } finally {
    if (enhancedController === controller) enhancedController = null
    if (currentToken === loadToken && currentRequestToken === enhancedRequestToken) {
      enhancedLoading.value = false
    }
  }
}

function retryEnhancedCompare() {
  if (enhancedLoading.value || comparedNames.value.length < 2 || evaluationComparison.value.status === 'incompatible')
    return
  void loadEnhancedCompare(comparedNames.value)
}

function isAbortError(reason: unknown): boolean {
  return reason instanceof DOMException && reason.name === 'AbortError'
}

function resolveCatalogReturnHref(): string {
  const rawTarget = props.returnTo
  if (!rawTarget) return '/'
  try {
    const target = new URL(rawTarget, window.location.origin)
    if (target.origin !== window.location.origin || !['/', '/strategies'].includes(target.pathname)) return '/'
    return `${target.pathname}${target.search}${target.hash}`
  } catch {
    return '/'
  }
}

function buildComparePath(names: string[]): string {
  const params = new URLSearchParams({ names: names.join(',') })
  if (catalogReturnHref.value !== '/') params.set('returnTo', catalogReturnHref.value)
  return `/strategies/compare?${params.toString()}`
}

function buildStrategyDetailHref(name: string): string {
  const params = new URLSearchParams({ returnTo: buildComparePath(comparedNames.value) })
  return `/strategies/${encodeURIComponent(name)}?${params.toString()}`
}

function persistCompareSelection(names: string[]) {
  try {
    window.sessionStorage.setItem(COMPARE_SELECTION_KEY, JSON.stringify(names))
  } catch {
    // Navigation remains available when session storage is restricted.
  }
}

function navigateWithinApp(target: string) {
  window.history.pushState(window.history.state, '', target)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function removeComparedStrategy(name: string) {
  const nextNames = comparedNames.value.filter((item) => item !== name)
  persistCompareSelection(nextNames)
  if (nextNames.length < 2) {
    navigateWithinApp(catalogReturnHref.value)
    return
  }
  navigateWithinApp(buildComparePath(nextNames))
}

function hasUsableNetValue(payload: NetValuePayload): boolean {
  const dates = Array.isArray(payload?.dates) ? payload.dates : []
  const values = Array.isArray(payload?.net_value) ? payload.net_value : []
  if (dates.length < 2 || dates.length !== values.length) return false
  // The API/cache contract requires strictly positive net values. Accepting
  // zero or negative values here produces a curve that cannot be normalized
  // against its first point and leaves the comparison charts blank/NaN.
  return values.every((value) => {
    const normalized = Number(value)
    return Number.isFinite(normalized) && normalized > 0
  })
}

function buildCompareCurves(
  names: string[],
  items: StrategyLibraryItem[],
  payloads: Array<NetValuePayload | null>,
): CompareCurves {
  const byName = new Map(items.map((item) => [item.name, item]))
  const dateSets = payloads.map((payload) => new Set(Array.isArray(payload?.dates) ? payload.dates.map(String) : []))
  const dates = dateSets.length
    ? Array.from(dateSets[0])
        .filter((date) => dateSets.every((set) => set.has(date)))
        .sort((left, right) => left.localeCompare(right))
    : []
  const palette = ['#0079c2', '#ba7b32', '#2b9081', '#9566ac']
  const benchmarkLabels = new Set<string>()

  const netSeries: CompareSeries[] = []
  const excessSeries: CompareSeries[] = []
  names.forEach((name, index) => {
    const payload = payloads[index] || {}
    const entry = byName.get(name)
    const title = entry?.title || name
    const color = palette[index % palette.length]
    const dateList = Array.isArray(payload?.dates) ? payload.dates.map(String) : []
    const netList = Array.isArray(payload?.net_value) ? payload.net_value : []
    const excessList = Array.isArray(payload?.excess_net_value) ? payload.excess_net_value : []
    const netMap = new Map<string, number | null>()
    const excessMap = new Map<string, number | null>()
    dateList.forEach((date, dateIndex) => {
      const netValue = Number(netList[dateIndex])
      const excessValue = Number(excessList[dateIndex])
      netMap.set(date, Number.isFinite(netValue) ? netValue : null)
      excessMap.set(date, Number.isFinite(excessValue) ? excessValue : null)
    })

    if (payload?.benchmark_label) benchmarkLabels.add(String(payload.benchmark_label))
    const baseNet = dates
      .map((date) => netMap.get(date))
      .find((value) => typeof value === 'number' && Number.isFinite(value) && value > 0)
    const baseExcess = dates
      .map((date) => excessMap.get(date))
      .find((value) => typeof value === 'number' && Number.isFinite(value) && value > 0)
    netSeries.push({
      name: title,
      color,
      data: dates.map((date) => {
        const value = netMap.get(date)
        return value != null && baseNet ? value / baseNet : null
      }),
    })
    excessSeries.push({
      name: title,
      color,
      data: dates.map((date) => {
        const value = excessMap.get(date)
        return value != null && baseExcess ? value / baseExcess : null
      }),
    })
  })

  return {
    dates,
    netSeries,
    excessSeries,
    benchmarkLabel: Array.from(benchmarkLabels).join(' / ') || '创业板指 399006.SZ',
  }
}

function buildCorrelationData(
  names: string[],
  payloads: Array<NetValuePayload | null>,
): { strategies: StrategyData[]; dates: string[] } {
  const valueMaps = payloads.map((payload) => {
    const dateList = Array.isArray(payload?.dates) ? payload.dates.map(String) : []
    const netList = Array.isArray(payload?.net_value) ? payload.net_value : []
    const netMap = new Map<string, number>()

    dateList.forEach((date, dateIndex) => {
      const netValue = Number(netList[dateIndex])
      if (Number.isFinite(netValue)) {
        netMap.set(date, netValue)
      }
    })
    return netMap
  })

  const commonDates = valueMaps.length
    ? Array.from(valueMaps[0].keys()).filter((date) => valueMaps.every((netMap) => netMap.has(date)))
    : []
  commonDates.sort((left, right) => left.localeCompare(right))
  const returnDates = commonDates.slice(1)

  const strategies: StrategyData[] = names.map((name, index) => {
    const netMap = valueMaps[index] || new Map<string, number>()
    return {
      name,
      values: returnDates.map((date, dateIndex) => {
        const prevDate = commonDates[dateIndex]
        const prev = Number(netMap.get(prevDate))
        const cur = Number(netMap.get(date))
        return Number.isFinite(prev) && prev > 0 && Number.isFinite(cur) ? cur / prev - 1 : Number.NaN
      }),
    }
  })

  return { strategies, dates: returnDates }
}

function buildCompareHeatmapStrategies(
  names: string[],
  items: StrategyLibraryItem[],
  payloads: Array<NetValuePayload | null>,
  commonDates: string[],
): CompareHeatmapStrategy[] {
  const byName = new Map(items.map((item) => [item.name, item]))
  return names.map((name, index) => {
    const entry = byName.get(name)
    const payload = payloads[index]
    const dateSet = new Set(commonDates)
    const dateList = Array.isArray(payload?.dates) ? payload.dates.map(String) : []
    const values = Array.isArray(payload?.net_value) ? payload.net_value : []
    const excess = Array.isArray(payload?.excess_net_value) ? payload.excess_net_value : []
    const selectedIndexes = dateList
      .map((date, dateIndex) => ({ date, dateIndex }))
      .filter(({ date }) => dateSet.has(date))
    return {
      name,
      title: entry?.title || name,
      data: payload
        ? {
            ...payload,
            dates: selectedIndexes.map((item) => item.date),
            net_value: selectedIndexes.map((item) => values[item.dateIndex]),
            excess_net_value: selectedIndexes.map((item) => excess[item.dateIndex]),
          }
        : null,
    }
  })
}

function formatPercent(value?: number | null): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `${(value * 100).toFixed(2)}%`
}

function formatDrawdown(value?: number | null): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `-${(Math.abs(value) * 100).toFixed(2)}%`
}

function formatTradeCount(value?: number | null): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return String(Math.round(value))
}

function formatNumber(value?: number | null, digits = 2): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return value.toFixed(digits)
}
</script>

<template>
  <section class="detail-layout repository-compare-page">
    <WorkspaceHeading class="compare-page-head" title="净值与超额对比" :icon="GitCompareArrows"
      ><template #meta>在共同区间内比较净值、超额收益与风险表现。</template>
      <div class="compare-page-actions">
        <SavedResearchViews
          compact
          kind="comparison"
          :values="{ names: normalizeNames(props.names).join(',') }"
          :disabled="normalizeNames(props.names).length < 2"
          @select="restoreComparison"
        />
        <a class="secondary-btn" :href="catalogReturnHref"><ArrowLeft :size="16" aria-hidden="true" />返回策略列表</a>
        <button
          v-if="!emptySelection || pickerOpen"
          class="primary-btn repository-pick-strategies"
          type="button"
          :aria-expanded="pickerOpen"
          aria-controls="repository-compare-picker"
          @click="pickerOpen ? (pickerOpen = false) : openPicker()"
        >
          <SlidersHorizontal :size="15" />{{ selectedEntries.length ? '调整对比策略' : '选择策略' }}
        </button>
      </div>
    </WorkspaceHeading>

    <p v-if="unifiedTask" class="compare-evaluation-notice" role="status">
      {{ unifiedTask.message }}<span v-if="unifiedTask.syncError">{{ unifiedTask.syncError }}</span>
    </p>
    <BacktestPeriodDialog
      :open="unifiedDialog"
      :title="selectedEntries.map((item) => item.title || item.name).join('、')"
      :start="unifiedDates.start"
      :end="unifiedDates.end"
      :pending="unifiedPending"
      :error="unifiedError"
      require-dates
      @close="unifiedDialog = false"
      @submit="submitUnifiedBacktest"
    />
    <section
      v-if="pickerOpen"
      id="repository-compare-picker"
      class="repository-compare-picker"
      aria-label="选择对比策略"
    >
      <header>
        <strong>选择 2–4 个策略</strong
        ><input v-model="pickerQuery" type="search" aria-label="搜索对比策略" placeholder="搜索策略名称或标识" />
      </header>
      <p v-if="pickerLoading" aria-live="polite">正在载入策略目录…</p>
      <div v-else-if="pickerError" role="alert">
        {{ pickerError }}<button class="secondary-btn" @click="openPicker">重新加载</button>
      </div>
      <div v-else class="repository-picker-list">
        <label v-for="item in visiblePickerItems" :key="item.name"
          ><input
            v-model="pickerNames"
            type="checkbox"
            :value="item.name"
            :disabled="!pickerNames.includes(item.name) && pickerNames.length >= 4"
          /><span
            >{{ item.title || item.name }}<small>{{ item.name }}</small></span
          ><em>{{ item.status_label || '待回测' }}</em></label
        >
        <p v-if="!visiblePickerItems.length">没有匹配的策略</p>
      </div>
      <footer>
        <span>已选 {{ pickerNames.length }} / 4</span
        ><button class="secondary-btn" @click="pickerOpen = false">取消</button
        ><button
          class="primary-btn"
          :disabled="pickerLoading || Boolean(pickerError) || pickerNames.length < 2"
          @click="confirmPicker"
        >
          开始对比
        </button>
      </footer>
    </section>

    <section v-if="loading" class="panel">
      <div class="loading-state detail-page-feedback">正在加载对比数据...</div>
    </section>

    <template v-else-if="emptySelection">
      <section v-if="!pickerOpen" class="compare-start workspace-empty">
        <GitCompareArrows :size="27" aria-hidden="true" />
        <h2>选择对比组合</h2>
        <p>选取 2–4 个策略，查看共同区间的净值、超额收益与风险。</p>
        <button
          type="button"
          class="primary-btn repository-pick-strategies"
          aria-controls="repository-compare-picker"
          :aria-expanded="false"
          @click="openPicker"
        >
          <SlidersHorizontal :size="15" />选择策略
        </button>
      </section>
    </template>

    <section v-else-if="error" class="panel">
      <div class="error-state detail-page-feedback">{{ error }}</div>
    </section>

    <template v-else>
      <section class="compare-selected">
        <div class="page-count">已选 {{ selectedEntries.length }} 个策略</div>
        <div class="compare-chip-list">
          <span v-for="item in selectedEntries" :key="item.name" class="compare-chip">
            <span>{{ item.title || item.name }}</span>
            <button
              type="button"
              :title="`移除 ${item.title || item.name}`"
              :aria-label="`移除 ${item.title || item.name}`"
              @click="removeComparedStrategy(item.name)"
            >
              <X :size="13" aria-hidden="true" />
            </button>
          </span>
        </div>
      </section>

      <section class="compare-evaluation-notice" :class="`is-${evaluationComparison.status}`" aria-live="polite">
        <strong>{{ evaluationComparison.label }}</strong>
        <button
          type="button"
          class="secondary-btn"
          :disabled="unifiedPending || unifiedTask?.running"
          @click="openUnifiedBacktest"
        >
          统一区间并回测
        </button>
        <span>{{ evaluationComparison.detail }}</span>
        <span v-if="evaluationComparison.windowText || selectedEvaluationWindow">
          共同评估区间：{{ evaluationComparison.windowText || selectedEvaluationWindow }}
        </span>
      </section>

      <section v-if="compareQuickConclusion.items.length" class="compare-conclusion" aria-label="对比结论">
        <header class="compare-conclusion-head">
          <div>
            <h2>先看结论</h2>
            <p>{{ compareQuickConclusion.sentence }}</p>
          </div>
          <span>{{ selectedEntries.length }} 个策略 · {{ selectedEvaluationWindow || '区间待确认' }}</span>
        </header>
        <dl class="compare-conclusion-grid">
          <div v-for="item in compareQuickConclusion.items" :key="item.label">
            <dt>{{ item.label }}</dt>
            <dd>
              <strong>{{ item.title }}</strong>
              <span :class="item.valueClass">{{ item.value }}</span>
              <small>{{ item.detail }}</small>
            </dd>
          </div>
        </dl>
      </section>

      <nav class="compare-section-nav workspace-sections" aria-label="对比分析导航">
        <span>分析目录</span>
        <a v-for="link in compareSectionLinks" :key="link.id" :href="`#${link.id}`">{{ link.label }}</a>
      </nav>

      <section id="compare-curves" class="compare-analysis-section"><CompareChartsPanel :curves="curves" /></section>

      <div
        id="compare-summary"
        class="compare-summary-grid compare-analysis-section"
        :style="{ '--compare-strategy-count': selectedEntries.length || 1 }"
        aria-label="策略指标摘要"
      >
        <article v-for="item in selectedEntries" :key="item.name" class="compare-summary-card">
          <h3 class="compare-summary-title">
            <a :href="buildStrategyDetailHref(item.name)" :title="item.title || item.name">
              <span class="compare-summary-name">{{ item.title || item.name }}</span
              ><ArrowUpRight :size="15" aria-hidden="true" />
            </a>
          </h3>
          <p class="compare-summary-note">{{ item.name }}</p>
          <p v-if="formatEvaluationWindow(item)" class="compare-summary-note">
            评估区间：{{ formatEvaluationWindow(item) }}
          </p>
          <div class="compare-summary-metrics">
            <div>
              <span class="metric-label">累计收益</span>
              <span class="compare-summary-value" :class="metricDirectionClass(item.cum_return)">
                {{ formatPercent(item.cum_return) }}
              </span>
            </div>
            <div>
              <span class="metric-label">最大回撤</span>
              <span
                class="compare-summary-value"
                :class="metricDirectionClass(item.max_drawdown == null ? null : -Math.abs(item.max_drawdown))"
                >{{ formatDrawdown(item.max_drawdown) }}</span
              >
            </div>
            <div>
              <span class="metric-label">交易笔数</span>
              <span class="compare-summary-value">{{ formatTradeCount(item.trade_count as number | null) }}</span>
            </div>
            <div>
              <span class="metric-label">胜率</span>
              <span class="compare-summary-value">{{ formatPercent(item.win_rate) }}</span>
            </div>
          </div>
        </article>
      </div>

      <section id="compare-score" class="panel compare-analysis-section" :aria-busy="enhancedLoading">
        <header class="panel-head">
          <div>
            <h2 class="panel-title">增强对比评分</h2>
            <p class="panel-note">统一按收益、回撤、稳定性、交易质量、样本质量与市场状态稳健性排序。</p>
          </div>
          <button
            v-if="enhancedError && evaluationComparison.status !== 'incompatible'"
            class="secondary-btn"
            type="button"
            :disabled="enhancedLoading"
            @click="retryEnhancedCompare"
          >
            <RefreshCw :size="15" aria-hidden="true" />重试评分
          </button>
        </header>
        <div v-if="enhancedLoading" class="loading-state detail-page-feedback" aria-live="polite">
          正在计算增强评分，基础对比可继续查看...
        </div>
        <div v-else-if="enhancedError" class="error-state detail-page-feedback" role="alert">
          {{ enhancedError }}
        </div>
        <DataTable
          v-else
          :columns="ENHANCED_COMPARE_COLUMNS"
          :rows="enhancedCompareRows"
          empty-text="暂无增强对比数据。"
          aria-label="增强策略对比评分"
          sortable
          column-chooser
          sticky-first-column
          compact
        />
      </section>

      <section id="compare-heatmap" class="compare-analysis-section">
        <CompareReturnHeatmapPanel :strategies="heatmapStrategies" />
      </section>

      <section id="compare-correlation" class="compare-analysis-section">
        <CorrelationMatrixPanel
          v-if="correlationData"
          :strategies="correlationData.strategies"
          :dates="correlationData.dates"
        />
      </section>
    </template>
  </section>
</template>

<style src="./repository-compare.css"></style>
