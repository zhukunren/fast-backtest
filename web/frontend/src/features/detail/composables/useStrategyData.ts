import { computed, ref, shallowRef } from 'vue'
import {
  fetchLibraryAnalysis,
  fetchLibraryDetail,
  fetchLibraryHoldingsHistory,
  fetchLibraryHoldingsSummary,
  fetchLibraryMetrics,
  fetchLibraryNetValue,
  fetchLibraryReview,
  fetchLibraryTradeRecords,
  fetchLibraryTradeSummary,
  libraryReportUrl,
} from '../../../api/strategies'
import { HttpError } from '../../../api/http'
import type {
  DailyHoldingsPayload,
  DailyHoldingsSummaryPayload,
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  LibraryReviewResponse,
  NetValuePayload,
  TradesPayload,
  TradeSummaryPayload,
} from '../../../types/library'
import { formatDateText, isRecord, normalizeDateKey, readNumber, readString } from '../detailFormatters'

export interface DetailEntryView {
  name: string
  title: string
  status: string
  status_label: string
  timestamp: string | null
  cum_return: number | null
  max_drawdown: number | null
  win_rate: number | null
  trade_count: number | null
  final_net_value: number | null
  error: string
}

function statusClass(status: string): string {
  const normalized = String(status || '')
    .trim()
    .toLowerCase()
  if (normalized === 'completed' || normalized === 'cached') return 'status-completed'
  if (normalized === 'failed' || normalized === 'config_failed' || normalized === 'error') return 'status-failed'
  if (normalized === 'no_signal') return 'status-no-signal'
  return 'status-idle'
}

function mergeDetailEntry(payload: LibraryDetailResponse | null, fallbackName: string): DetailEntryView {
  const data = payload && typeof payload === 'object' ? payload : {}
  const catalogEntry = isRecord(data.catalog_entry) ? data.catalog_entry : {}
  const result = isRecord(data.result) ? data.result : {}
  const extra = isRecord(data.extra) ? data.extra : {}
  return {
    name: readString(data.name) || readString(catalogEntry.name) || fallbackName,
    title: readString(catalogEntry.title) || readString(data.title) || fallbackName,
    status: readString(data.status) || readString(extra.status) || readString(catalogEntry.status) || 'idle',
    status_label: readString(data.status_label) || readString(catalogEntry.status_label) || '策略详情',
    timestamp: readString(data.timestamp) || readString(catalogEntry.timestamp) || null,
    cum_return: readNumber(data.cum_return) ?? readNumber(catalogEntry.cum_return) ?? readNumber(result.cum_return),
    max_drawdown:
      readNumber(data.max_drawdown) ?? readNumber(catalogEntry.max_drawdown) ?? readNumber(result.max_drawdown),
    win_rate:
      readNumber(data.win_rate) ?? readNumber(catalogEntry.win_rate) ?? readNumber(result.actual_segment_win_rate),
    trade_count:
      readNumber(data.trade_count) ??
      readNumber(catalogEntry.trade_count) ??
      readNumber(result.actual_segment_trade_count),
    final_net_value:
      readNumber(data.final_net_value) ??
      readNumber(catalogEntry.final_net_value) ??
      readNumber(result.final_net_value),
    error:
      readString(data.error) || readString(catalogEntry.error) || readString(extra.error) || readString(result.error),
  }
}

function projectTradeSummary(summary: TradeSummaryPayload): TradesPayload {
  const executionCount = summary.summary.execution_record_count
  const orderCount = summary.summary.order_record_count
  return {
    columns: summary.columns,
    records: summary.records_preview,
    execution_columns: summary.execution_columns,
    execution_records: summary.execution_records_preview,
    execution_meta: {
      ...(summary.execution_meta || {}),
      record_count: executionCount,
    },
    order_columns: summary.order_columns,
    order_records: summary.order_records_preview,
    order_meta: {
      ...(summary.order_meta || {}),
      record_count: orderCount,
    },
  }
}

function projectHoldingsSummary(summary: DailyHoldingsSummaryPayload): DailyHoldingsPayload {
  const latestDate = summary.latest_date || summary.dates[summary.dates.length - 1] || ''
  return {
    dates: summary.dates,
    holdings_by_date: latestDate ? { [latestDate]: summary.latest_holdings_preview } : {},
    summary_by_date: summary.summary_by_date,
  }
}

function readFailure(fallback: string, ...reasons: unknown[]): string {
  return reasons.some((reason) => reason instanceof HttpError && reason.status === 409)
    ? '此回测版本不可用，请刷新策略详情。'
    : fallback
}

export function useStrategyData(getName: () => string) {
  const loading = ref(true)
  const error = ref('')
  const detail = shallowRef<LibraryDetailResponse | null>(null)
  const trades = shallowRef<TradesPayload | null>(null)
  const holdings = shallowRef<DailyHoldingsPayload | null>(null)
  const tradeSummary = shallowRef<TradeSummaryPayload | null>(null)
  const holdingsSummaryPayload = shallowRef<DailyHoldingsSummaryPayload | null>(null)
  const metrics = shallowRef<LibraryMetricsResponse | null>(null)
  const analysis = shallowRef<LibraryAnalysisResponse | null>(null)
  const review = shallowRef<LibraryReviewResponse | null>(null)
  const netValue = shallowRef<NetValuePayload | null>(null)

  const supportingDataLoading = ref(false)
  const supportingDataError = ref('')
  const fullTradesLoading = ref(false)
  const fullHoldingsLoading = ref(false)
  const fullTradesError = ref('')
  const fullHoldingsError = ref('')
  const fullTradesLoaded = ref(false)
  const fullHoldingsLoaded = ref(false)
  const reviewDataLoading = ref(false)
  const reviewDataError = ref('')
  const coreDataWarning = ref('')

  let loadToken = 0
  let fullTradesRequest: Promise<void> | null = null
  let fullHoldingsRequest: Promise<void> | null = null

  const entry = computed<DetailEntryView>(() => mergeDetailEntry(detail.value, getName()))
  const pageTitle = computed(() => entry.value.title || getName())
  const detailStatusClass = computed(() => statusClass(entry.value.status))

  const strategyDescriptionManifest = computed(() => {
    const direct = detail.value?.strategy_description
    if (isRecord(direct)) return direct
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    const catalogDescription = catalogEntry.strategy_description
    return isRecord(catalogDescription) ? catalogDescription : null
  })

  const strategyDescription = computed(() => {
    const description = strategyDescriptionManifest.value
    const profile = isRecord(description?.profile) ? description.profile : {}
    return readString(profile.summary) || '暂无策略简介'
  })

  const cacheActualEndDate = computed(() => {
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    const cacheConfig = isRecord(detail.value?.cache_config) ? detail.value.cache_config : {}
    const effectiveWindow = isRecord(cacheConfig.effective_window) ? cacheConfig.effective_window : {}
    return normalizeDateKey(readString(catalogEntry.cache_actual_end_time) || readString(effectiveWindow.end_time))
  })

  const netValueDates = computed(() => (Array.isArray(netValue.value?.dates) ? netValue.value.dates.map(String) : []))

  const detailCreatedDate = computed(() => {
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    return formatDateText(
      readString(catalogEntry.created_at) ||
        readString(catalogEntry.create_time) ||
        readString(detail.value?.timestamp) ||
        netValueDates.value[0],
    )
  })

  const initialCapitalText = computed(() => {
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    const config = isRecord(detail.value?.config) ? detail.value.config : {}
    const portfolio = isRecord(config.portfolio) ? config.portfolio : {}
    const rawValue =
      readNumber(catalogEntry.initial_cash) ??
      readNumber(catalogEntry.initial_capital) ??
      readNumber(detail.value?.initial_cash) ??
      readNumber(detail.value?.initial_capital) ??
      readNumber(portfolio.initial_capital)
    return rawValue == null
      ? '-'
      : rawValue.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  })

  const benchmarkLabel = computed(() => {
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    return (
      readString(netValue.value?.benchmark_label) ||
      readString(netValue.value?.benchmark_name) ||
      readString(catalogEntry.benchmark_label) ||
      readString(catalogEntry.benchmark) ||
      '基准'
    )
  })

  const benchmarkDisplayText = computed(() => {
    const config = isRecord(detail.value?.config) ? detail.value.config : {}
    const backtest = isRecord(config.backtest) ? config.backtest : {}
    const code = readString(backtest.benchmark_code)
    const label = benchmarkLabel.value
    return code && !label.includes(code) ? `${label} ${code}` : label
  })

  const strategyPortfolioText = computed(() => {
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    return readString(catalogEntry.portfolio_label) || readString(catalogEntry.position_text) || '-'
  })

  const strategyFrequencyText = computed(() => {
    const description = strategyDescriptionManifest.value
    const semantics = isRecord(description?.semantics) ? description.semantics : {}
    return readString(semantics.timeframe) || '未提供'
  })

  const strategyCacheLabel = computed(() => {
    const catalogEntry = isRecord(detail.value?.catalog_entry) ? detail.value.catalog_entry : {}
    const status = readString(catalogEntry.cache_status).toLowerCase()
    if (status === 'valid') return '回测结果可用'
    if (status === 'stale') return '回测结果不可用'
    return entry.value.status_label || '暂无回测结果'
  })

  const strategyMetaItems = computed(() => [
    { label: '初始资金', value: initialCapitalText.value },
    { label: '基准', value: benchmarkDisplayText.value },
    { label: '组合', value: strategyPortfolioText.value },
    { label: '频率', value: strategyFrequencyText.value },
  ])

  const pageGeneration = computed(() => {
    const opened = detail.value
    if (!opened || opened.view === 'definition') return ''
    return readString(opened.cache_generation_id) || readString(opened.catalog_entry?.cache_generation_id)
  })
  const strategyReportUrl = computed(() =>
    pageGeneration.value ? libraryReportUrl(getName(), pageGeneration.value) : '',
  )

  async function loadCoreData(currentToken: number) {
    const name = getName()
    const results = await Promise.allSettled([
      fetchLibraryNetValue(name, undefined, pageGeneration.value),
      fetchLibraryMetrics(name, undefined, pageGeneration.value),
      fetchLibraryAnalysis(name, pageGeneration.value),
    ])

    if (currentToken !== loadToken) return
    const [netValueResult, metricsResult, analysisResult] = results

    if (netValueResult.status === 'fulfilled') netValue.value = netValueResult.value
    if (metricsResult.status === 'fulfilled') metrics.value = metricsResult.value
    if (analysisResult.status === 'fulfilled') analysis.value = analysisResult.value

    const failedCoreSources = [
      netValueResult.status === 'rejected' ? '净值' : '',
      metricsResult.status === 'rejected' ? '指标' : '',
      analysisResult.status === 'rejected' ? '研究分析' : '',
    ].filter(Boolean)
    if (failedCoreSources.length) {
      coreDataWarning.value = readFailure(
        `部分核心数据加载失败：${failedCoreSources.join('、')}`,
        ...results.filter((r) => r.status === 'rejected').map((r) => r.reason),
      )
    }
  }

  async function loadSupportingSummary(
    currentToken: number,
    onFocusReady?: (payload: DailyHoldingsPayload | null) => void,
  ) {
    if (!pageGeneration.value || currentToken !== loadToken) return
    const name = getName()
    supportingDataLoading.value = true
    supportingDataError.value = ''

    const results = await Promise.allSettled([
      fetchLibraryTradeSummary(name, undefined, pageGeneration.value),
      fetchLibraryHoldingsSummary(name, undefined, pageGeneration.value),
    ])

    if (currentToken !== loadToken) return
    const [tradeSummaryResult, holdingsSummaryResult] = results

    if (tradeSummaryResult.status === 'fulfilled') {
      tradeSummary.value = tradeSummaryResult.value
      if (!fullTradesLoaded.value) trades.value = projectTradeSummary(tradeSummaryResult.value)
    }
    if (holdingsSummaryResult.status === 'fulfilled') {
      holdingsSummaryPayload.value = holdingsSummaryResult.value
      if (!fullHoldingsLoaded.value) holdings.value = projectHoldingsSummary(holdingsSummaryResult.value)
    }

    const failedSources = [
      tradeSummaryResult.status === 'rejected' ? '交易摘要' : '',
      holdingsSummaryResult.status === 'rejected' ? '持仓摘要' : '',
    ].filter(Boolean)
    if (failedSources.length) {
      supportingDataError.value = readFailure(
        `部分摘要数据加载失败：${failedSources.join('、')}`,
        ...results.filter((r) => r.status === 'rejected').map((r) => r.reason),
      )
    }

    if (onFocusReady) {
      onFocusReady(holdings.value)
    }
    supportingDataLoading.value = false
  }

  async function loadFullTrades(currentToken: number): Promise<void> {
    const name = getName()
    if (fullTradesLoaded.value || fullTradesRequest) return fullTradesRequest || Promise.resolve()
    fullTradesLoading.value = true
    fullTradesError.value = ''
    let request!: Promise<void>
    request = (async () => {
      try {
        const result = await fetchLibraryTradeRecords(name, pageGeneration.value)
        if (currentToken !== loadToken) return
        trades.value = result
        fullTradesLoaded.value = true
      } catch (reason) {
        if (currentToken === loadToken)
          fullTradesError.value = readFailure('完整交易账单加载失败，请稍后重试。', reason)
      } finally {
        if (fullTradesRequest !== request) return
        fullTradesRequest = null
        if (currentToken === loadToken) fullTradesLoading.value = false
      }
    })()
    fullTradesRequest = request
    return request
  }

  async function loadFullHoldings(currentToken: number): Promise<void> {
    const name = getName()
    if (fullHoldingsLoaded.value || fullHoldingsRequest) return fullHoldingsRequest || Promise.resolve()
    fullHoldingsLoading.value = true
    fullHoldingsError.value = ''
    let request!: Promise<void>
    request = (async () => {
      try {
        const result = await fetchLibraryHoldingsHistory(name, undefined, pageGeneration.value)
        if (currentToken !== loadToken) return
        holdings.value = result
        fullHoldingsLoaded.value = true
      } catch (reason) {
        if (currentToken === loadToken)
          fullHoldingsError.value = readFailure('完整持仓历史加载失败，请稍后重试。', reason)
      } finally {
        if (fullHoldingsRequest !== request) return
        fullHoldingsRequest = null
        if (currentToken === loadToken) fullHoldingsLoading.value = false
      }
    })()
    fullHoldingsRequest = request
    return request
  }

  async function ensureFullDataForSection(sectionId: string, currentToken = loadToken) {
    if (!pageGeneration.value || currentToken !== loadToken) return
    if (sectionId === 'holdings') {
      await Promise.all([loadFullHoldings(currentToken), loadFullTrades(currentToken)])
    } else if (sectionId === 'chart') {
      await loadFullHoldings(currentToken)
    } else if (sectionId === 'details' || sectionId === 'performance') {
      await loadFullTrades(currentToken)
    }
  }

  async function loadSupportingData(currentToken: number, activeSection = 'overview') {
    await loadSupportingSummary(currentToken)
    await ensureFullDataForSection(activeSection, currentToken)
  }

  async function loadReviewData(currentToken: number) {
    if (!pageGeneration.value || currentToken !== loadToken) return
    const name = getName()
    if (reviewDataLoading.value || review.value) return
    reviewDataLoading.value = true
    reviewDataError.value = ''

    try {
      const result = await fetchLibraryReview(name, pageGeneration.value)
      if (currentToken !== loadToken) return
      review.value = result
    } catch (reason) {
      if (currentToken !== loadToken) return
      reviewDataError.value = readFailure('持仓交易复盘加载失败，请稍后重试。', reason)
    } finally {
      if (currentToken === loadToken) reviewDataLoading.value = false
    }
  }

  async function loadPage(onFocusReady?: (payload: DailyHoldingsPayload | null) => void) {
    const name = getName()
    loadToken += 1
    const currentToken = loadToken
    loading.value = true
    error.value = ''
    coreDataWarning.value = ''
    supportingDataError.value = ''
    supportingDataLoading.value = false
    reviewDataError.value = ''
    reviewDataLoading.value = false
    detail.value = null
    trades.value = null
    holdings.value = null
    tradeSummary.value = null
    holdingsSummaryPayload.value = null
    metrics.value = null
    analysis.value = null
    review.value = null
    netValue.value = null
    fullTradesLoaded.value = false
    fullHoldingsLoaded.value = false
    fullTradesLoading.value = false
    fullHoldingsLoading.value = false
    fullTradesError.value = ''
    fullHoldingsError.value = ''
    fullTradesRequest = null
    fullHoldingsRequest = null

    const detailResult = await Promise.allSettled([fetchLibraryDetail(name)]).then((results) => results[0])

    if (currentToken !== loadToken) return

    if (detailResult.status === 'fulfilled') {
      detail.value = detailResult.value
    }

    if (!detail.value) {
      error.value = '暂时无法读取策略详情，请重试或返回策略库确认策略是否存在。'
    }

    loading.value = false
    if (!detail.value) return

    if (detail.value.view === 'definition') {
      netValue.value = { dates: [], net_value: [] }
      metrics.value = {}
      onFocusReady?.(null)
      return
    }

    if (!pageGeneration.value) {
      coreDataWarning.value = '这份回测缺少结果版本，请重新加载策略详情。'
      return
    }
    void loadCoreData(currentToken)
    void loadSupportingSummary(currentToken, onFocusReady)
  }

  return {
    loading,
    error,
    detail,
    trades,
    holdings,
    tradeSummary,
    holdingsSummaryPayload,
    metrics,
    analysis,
    review,
    netValue,
    supportingDataLoading,
    supportingDataError,
    fullTradesLoading,
    fullHoldingsLoading,
    fullTradesError,
    fullHoldingsError,
    fullTradesLoaded,
    fullHoldingsLoaded,
    reviewDataLoading,
    reviewDataError,
    coreDataWarning,
    getLoadToken: () => loadToken,
    entry,
    pageTitle,
    detailStatusClass,
    detailCreatedDate,
    strategyDescription,
    strategyDescriptionManifest,
    strategyMetaItems,
    strategyCacheLabel,
    pageGeneration,
    strategyReportUrl,
    cacheActualEndDate,
    benchmarkLabel,
    loadPage,
    loadSupportingData,
    loadReviewData,
    ensureFullDataForSection,
  }
}
