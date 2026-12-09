import { computed, ref, type ComputedRef, type Ref } from 'vue'
import type {
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  LibraryReviewResponse,
  NetValuePayload,
  TableRow,
  TradesPayload,
} from '../../../types/library'
import {
  computeCurveMetrics,
  sliceNetValuePayload,
  trimNetValuePayloadEnd,
  type CurveMetricSnapshot,
} from '../detailMetrics'
import {
  buildDrawdownTone,
  buildHoldingStockText,
  buildReturnTone,
  buildSampleTone,
  buildSharpeTone,
  buildWinRateTone,
  formatDateForInput,
  formatDrawdown,
  formatInteger,
  formatMoney,
  formatPercent,
  formatPlainNumber,
  formatSignedMoney,
  inferHoldingDays,
  metricQualityClass,
  metricTrendClass,
  normalizeDateKey,
  normalizeDrawdownValue,
  parseLooseDate,
  readNumber,
  readRateValue,
  readString,
  scaleMetricProgress,
} from '../detailFormatters'
import type { DetailEntryView } from './useStrategyData'
import type { DetailMetricCell, DetailTableColumn, DetailTradeDistributionRecord } from '../detailPageContext'

export type DetailRangeId = '1m' | '3m' | '6m' | '1y' | 'all'

export interface DetailRangeOption {
  value: DetailRangeId
  label: string
  days: number | null
}

export const DETAIL_RANGE_OPTIONS: readonly DetailRangeOption[] = [
  { value: 'all', label: '全周期', days: null },
  { value: '1y', label: '近1年', days: 365 },
  { value: '6m', label: '近6个月', days: 180 },
  { value: '3m', label: '近3个月', days: 90 },
  { value: '1m', label: '近1个月', days: 30 },
]

export interface DashboardMetricCard {
  key: string
  label: string
  value: string
  valueClass?: string
  note: string
  accent: 'return' | 'risk' | 'quality' | 'trade'
  tone: string
  progress: number
}

export interface PerformanceMetricCell {
  label: string
  value: string
  note: string
  valueClass?: string
}

export interface MetricSnapshot {
  cum_return: number | null
  max_drawdown: number | null
  ann_return: number | null
  sharpe: number | null
  win_rate: number | null
  total_trades: number | null
  avg_holding_days: number | null
}

export const RESEARCH_YEARLY_COLUMNS: DetailTableColumn[] = [
  { key: 'period', label: '年度' },
  { key: 'return', label: '收益', align: 'right' },
  { key: 'max_drawdown', label: '最大回撤', align: 'right' },
  { key: 'day_count', label: '交易日', align: 'right' },
  { key: 'positive_days', label: '上涨日', align: 'right' },
  { key: 'negative_days', label: '下跌日', align: 'right' },
]

export const MARKET_STATE_COLUMNS: DetailTableColumn[] = [
  { key: 'label', label: '市场状态' },
  { key: 'day_count', label: '样本日', align: 'right' },
  { key: 'return', label: '策略收益', align: 'right' },
  { key: 'benchmark_return', label: '基准收益', align: 'right' },
  { key: 'excess_return', label: '超额', align: 'right' },
  { key: 'max_drawdown', label: '最大回撤', align: 'right' },
  { key: 'positive_day_ratio', label: '正收益日', align: 'right' },
]

export const SCORE_COMPONENT_COLUMNS: DetailTableColumn[] = [
  { key: 'component', label: '评分维度' },
  { key: 'score', label: '得分', align: 'right' },
  { key: 'weight', label: '权重', align: 'right' },
]

export const REVIEW_STOCK_COLUMNS: DetailTableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'holding_days', label: '持仓日', align: 'right' },
  { key: 'date_range', label: '区间' },
  { key: 'latest_holding_value', label: '最新市值', align: 'right' },
  { key: 'max_holding_value', label: '最大市值', align: 'right' },
  { key: 'latest_unrealized_pnl', label: '最新浮盈', align: 'right' },
  { key: 'realized_return_sum', label: '交易收益和', align: 'right' },
  { key: 'avg_position_ratio', label: '平均仓位', align: 'right' },
  { key: 'trade_count', label: '交易数', align: 'right' },
]

function resolveTradeColumns(records: TableRow[], columns: string[]) {
  const tradeColumns = columns.length ? columns : records[0] ? Object.keys(records[0]) : []
  const normalizeKey = (value: unknown) =>
    String(value || '')
      .trim()
      .toLowerCase()
      .replace(/[\s_-]+/g, '')
  const findColumn = (matchers: Array<(normalized: string, raw: string) => boolean>) => {
    for (const column of tradeColumns) {
      const raw = String(column || '')
      const normalized = normalizeKey(raw)
      if (matchers.some((matcher) => matcher(normalized, raw))) return raw
    }
    return null
  }
  return {
    code: findColumn([
      (key) => ['stockcode', 'securitycode', 'code', 'tscode', 'symbol', 'ticker'].includes(key),
      (_, raw) => raw.includes('股票代码') || raw.includes('证券代码'),
    ]),
    name: findColumn([
      (key) => ['stockname', 'securityname', 'name'].includes(key),
      (_, raw) => raw.includes('股票名称') || raw === '名称',
    ]),
    buyDate: findColumn([
      (key) =>
        key === 'buydate' || key === 'entrydate' || key === 'buyday' || key === 'entryday' || key.includes('buy'),
      (_, raw) => raw.includes('买入') || raw.includes('入场'),
    ]),
    sellDate: findColumn([
      (key) =>
        key === 'selldate' ||
        key === 'exitdate' ||
        key === 'sellday' ||
        key === 'exitday' ||
        key.includes('sell') ||
        key.includes('exit'),
      (_, raw) => raw.includes('卖出') || raw.includes('出场'),
    ]),
  }
}

export function useStrategyPerformance(options: {
  entry: ComputedRef<DetailEntryView>
  detail: Ref<LibraryDetailResponse | null>
  metrics: Ref<LibraryMetricsResponse | null>
  analysis: Ref<LibraryAnalysisResponse | null>
  review: Ref<LibraryReviewResponse | null>
  netValue: Ref<NetValuePayload | null>
  benchmarkLabel: ComputedRef<string>
  cacheActualEndDate: ComputedRef<string>
  trades: Ref<TradesPayload | null>
}) {
  const { entry, detail, metrics, analysis, review, netValue, benchmarkLabel, cacheActualEndDate, trades } = options

  const activeRange = ref<DetailRangeId>('all')

  const effectiveNetValue = computed<NetValuePayload | null>(() => {
    return trimNetValuePayloadEnd(netValue.value, cacheActualEndDate.value)
  })

  const netValueDates = computed(() =>
    Array.isArray(effectiveNetValue.value?.dates) ? effectiveNetValue.value.dates.map(String) : [],
  )

  const activeRangeOption = computed<DetailRangeOption>(() => {
    return DETAIL_RANGE_OPTIONS.find((option) => option.value === activeRange.value) || DETAIL_RANGE_OPTIONS[0]
  })

  const rangeStartDate = computed(() => {
    const days = activeRangeOption.value.days
    if (!days || !netValueDates.value.length) return ''
    const lastDateText = netValueDates.value[netValueDates.value.length - 1]
    const lastDate = parseLooseDate(lastDateText)
    if (!lastDate) return ''
    const startDate = new Date(lastDate.getTime() - (days - 1) * 86_400_000)
    return formatDateForInput(startDate)
  })

  const visibleNetValue = computed<NetValuePayload | null>(() => {
    return sliceNetValuePayload(effectiveNetValue.value, rangeStartDate.value)
  })

  const visibleNetValueDates = computed(() =>
    Array.isArray(visibleNetValue.value?.dates) ? visibleNetValue.value.dates.map(String) : [],
  )

  const visibleDateRangeText = computed(() => {
    const dates = visibleNetValueDates.value.length ? visibleNetValueDates.value : netValueDates.value
    if (!dates.length) return '-'
    return `${dates[0]} ~ ${dates[dates.length - 1]}`
  })

  const visibleCurveMetrics = computed<CurveMetricSnapshot>(() => computeCurveMetrics(visibleNetValue.value))
  const fullCurveMetrics = computed<CurveMetricSnapshot>(() => computeCurveMetrics(effectiveNetValue.value, 1))

  const fullMetricSnapshot = computed<MetricSnapshot>(() => ({
    cum_return: fullCurveMetrics.value.cum_return ?? entry.value.cum_return,
    max_drawdown:
      fullCurveMetrics.value.max_drawdown ??
      normalizeDrawdownValue(readNumber(metrics.value?.max_drawdown)) ??
      normalizeDrawdownValue(entry.value.max_drawdown),
    ann_return:
      detail.value?.ann_return === undefined
        ? (fullCurveMetrics.value.ann_return ?? readNumber(metrics.value?.ann_return))
        : detail.value.ann_return,
    sharpe: fullCurveMetrics.value.sharpe ?? readNumber(metrics.value?.sharpe),
    win_rate: readNumber(metrics.value?.win_rate) ?? entry.value.win_rate,
    total_trades: readNumber(metrics.value?.total_trades) ?? entry.value.trade_count,
    avg_holding_days: readNumber(metrics.value?.avg_holding_days),
  }))

  const performanceMetricSnapshot = computed<MetricSnapshot>(() => {
    if (activeRange.value === 'all') return fullMetricSnapshot.value
    const curveMetrics = visibleCurveMetrics.value
    return {
      cum_return: curveMetrics.cum_return ?? fullMetricSnapshot.value.cum_return,
      max_drawdown: curveMetrics.max_drawdown ?? fullMetricSnapshot.value.max_drawdown,
      ann_return: curveMetrics.ann_return,
      sharpe: curveMetrics.sharpe ?? fullMetricSnapshot.value.sharpe,
      win_rate: readNumber(metrics.value?.win_rate) ?? entry.value.win_rate,
      total_trades: readNumber(metrics.value?.total_trades) ?? entry.value.trade_count,
      avg_holding_days: readNumber(metrics.value?.avg_holding_days),
    }
  })

  function buildReturnMetricNote(): string {
    const monthlyTrend = analysis.value?.period_stats?.monthly
    if (Array.isArray(monthlyTrend) && monthlyTrend.length) {
      const latest = monthlyTrend[monthlyTrend.length - 1]
      const period = String(latest?.period || '').trim()
      return `${period || '最近月'} ${formatPercent(latest?.return)}`
    }
    return `累计 ${formatPercent(fullMetricSnapshot.value.cum_return)}`
  }

  function buildDrawdownMetricNote(): string {
    const endDate = readString(metrics.value?.max_drawdown_end_date)
    const recoveryDays = readNumber(metrics.value?.max_dd_recovery_days)
    const recoveryText = recoveryDays == null ? '未恢复' : `${formatInteger(recoveryDays)} 天恢复`
    return endDate ? `${endDate} · ${recoveryText}` : recoveryText
  }

  function buildSharpeMetricNote(value: unknown = fullMetricSnapshot.value.sharpe): string {
    const sharpe = readNumber(value)
    if (sharpe == null) return '等待净值波动率样本'
    if (sharpe >= 2) return '评级：卓越'
    if (sharpe >= 1.5) return '评级：优秀'
    if (sharpe >= 1) return '评级：良好'
    if (sharpe >= 0.5) return '评级：一般'
    return '评级：偏弱'
  }

  function buildWinRateMetricNote(): string {
    const winRate = readNumber(metrics.value?.win_rate) ?? entry.value.win_rate
    const totalTrades = readNumber(metrics.value?.total_trades) ?? entry.value.trade_count
    if (winRate == null || totalTrades == null) return '等待交易样本'
    const wins = Math.round(winRate * totalTrades)
    return `${wins}/${Math.round(totalTrades)} 笔盈利`
  }

  const headlineMetricCards = computed<DashboardMetricCard[]>(() => {
    const snapshot = fullMetricSnapshot.value
    return [
      {
        key: 'cum_return',
        label: '累计收益',
        value: formatPercent(snapshot.cum_return),
        valueClass: metricTrendClass(snapshot.cum_return),
        note: `最终净值 ${formatPlainNumber(entry.value.final_net_value, 4)}`,
        accent: 'return',
        tone: buildReturnTone(snapshot.cum_return),
        progress: scaleMetricProgress(snapshot.cum_return, -0.1, 0.5),
      },
      {
        key: 'max_drawdown',
        label: '最大回撤',
        value: formatDrawdown(snapshot.max_drawdown),
        valueClass: 'metric-down',
        note: buildDrawdownMetricNote(),
        accent: 'risk',
        tone: buildDrawdownTone(snapshot.max_drawdown),
        progress: scaleMetricProgress(Math.abs(readNumber(snapshot.max_drawdown) ?? 0), 0.35, 0.05),
      },
      {
        key: 'ann_return',
        label: '年化收益',
        value: formatPercent(snapshot.ann_return),
        valueClass: metricTrendClass(snapshot.ann_return),
        note: buildReturnMetricNote(),
        accent: 'return',
        tone: buildReturnTone(snapshot.ann_return),
        progress: scaleMetricProgress(snapshot.ann_return, -0.1, 0.5),
      },
      {
        key: 'sharpe',
        label: '夏普比率',
        value: formatPlainNumber(snapshot.sharpe, 2),
        valueClass: metricQualityClass(snapshot.sharpe, 1.5, 0.5),
        note: buildSharpeMetricNote(),
        accent: 'quality',
        tone: buildSharpeTone(snapshot.sharpe),
        progress: scaleMetricProgress(snapshot.sharpe, 0, 2.5),
      },
      {
        key: 'win_rate',
        label: '胜率（全周期）',
        value: formatPercent(snapshot.win_rate),
        valueClass: metricQualityClass(snapshot.win_rate, 0.55, 0.45),
        note: buildWinRateMetricNote(),
        accent: 'quality',
        tone: buildWinRateTone(snapshot.win_rate),
        progress: scaleMetricProgress(snapshot.win_rate, 0.35, 0.7),
      },
      {
        key: 'total_trades',
        label: '交易次数（全周期）',
        value: formatInteger(snapshot.total_trades),
        valueClass: '',
        note: `成交样本 ${formatInteger(snapshot.total_trades)} 笔`,
        accent: 'trade',
        tone: buildSampleTone(snapshot.total_trades),
        progress: scaleMetricProgress(snapshot.total_trades, 0, 300),
      },
    ]
  })

  const decisionMetricCards = computed(() => {
    const labels: Record<string, string> = {
      cum_return: '累计收益',
      max_drawdown: '最大回撤',
      ann_return: '年化收益',
      sharpe: '夏普比率',
      win_rate: '胜率',
    }
    return headlineMetricCards.value
      .filter((card) => card.key in labels)
      .map((card) => ({ ...card, label: labels[card.key] }))
  })

  const researchConclusion = computed(() => {
    const cumulativeReturn = readNumber(fullMetricSnapshot.value.cum_return)
    const maxDrawdownValue = readNumber(fullMetricSnapshot.value.max_drawdown)
    if (cumulativeReturn == null) return '数据不足 · 待评估'
    if (maxDrawdownValue == null) {
      return cumulativeReturn > 0 ? '正收益 · 风险待评估' : '收益承压 · 风险待评估'
    }
    const maxDrawdown = Math.abs(maxDrawdownValue)
    const highReturn = cumulativeReturn != null && cumulativeReturn >= 0.5
    const elevatedRisk = maxDrawdown >= 0.25
    if (highReturn && elevatedRisk) return '高收益 · 高波动'
    if (highReturn) return '高收益 · 风险可控'
    if (cumulativeReturn != null && cumulativeReturn > 0 && elevatedRisk) return '正收益 · 回撤偏高'
    if (cumulativeReturn != null && cumulativeReturn > 0) return '正收益 · 表现稳健'
    return '收益承压 · 需要复核'
  })

  const researchConclusionTone = computed(() => {
    const cumulativeReturn = readNumber(fullMetricSnapshot.value.cum_return)
    const maxDrawdown = Math.abs(readNumber(fullMetricSnapshot.value.max_drawdown) ?? 0)
    if (cumulativeReturn == null) return 'is-neutral'
    if (cumulativeReturn <= 0) return 'is-negative'
    if (maxDrawdown >= 0.25) return 'is-caution'
    return 'is-positive'
  })

  const researchConclusionNote = computed(() => {
    const grade = readString(analysis.value?.score?.grade) || '-'
    const score = readNumber(analysis.value?.score?.value)
    return `评级 ${grade} · 研究评分 ${score == null ? '-' : score.toFixed(1)}`
  })

  const performanceMetricCells = computed<PerformanceMetricCell[]>(() => [
    {
      label: '卡玛比率',
      value: formatPlainNumber(metrics.value?.calmar, 2),
      note: '全周期年化收益 / 最大回撤',
      valueClass: metricQualityClass(metrics.value?.calmar, 1.5, 0.5),
    },
    {
      label: '索提诺比率',
      value: formatPlainNumber(readNumber(metrics.value?.sortino) ?? fullCurveMetrics.value.sortino, 2),
      note: '全周期下行风险调整收益',
      valueClass: metricQualityClass(readNumber(metrics.value?.sortino) ?? fullCurveMetrics.value.sortino, 1.5, 0.5),
    },
    {
      label: '信息比率',
      value: formatPlainNumber(
        readNumber(metrics.value?.information_ratio) ?? fullCurveMetrics.value.information_ratio,
        2,
      ),
      note: `全周期相对 ${benchmarkLabel.value}`,
      valueClass: metricQualityClass(
        readNumber(metrics.value?.information_ratio) ?? fullCurveMetrics.value.information_ratio,
        0.8,
        0,
      ),
    },
    {
      label: '回撤修复期',
      value:
        metrics.value?.max_dd_recovery_days == null ? '-' : `${formatInteger(metrics.value.max_dd_recovery_days)} 天`,
      note: readString(metrics.value?.max_dd_recovery_date) || '未记录恢复日期',
    },
    {
      label: '盈亏比',
      value: formatPlainNumber(metrics.value?.profit_loss_ratio, 2),
      note: '全周期盈利交易 / 亏损交易',
      valueClass: metricQualityClass(metrics.value?.profit_loss_ratio, 1.5, 1),
    },
    {
      label: '平均持仓',
      value: `${formatPlainNumber(fullMetricSnapshot.value.avg_holding_days, 2)} 天`,
      note: `全周期 ${formatInteger(fullMetricSnapshot.value.total_trades)} 笔交易`,
    },
  ])

  const performanceIntervalMetrics = computed<PerformanceMetricCell[]>(() => [
    {
      label: '区间收益',
      value: formatPercent(performanceMetricSnapshot.value.cum_return),
      note: visibleDateRangeText.value,
      valueClass: metricTrendClass(performanceMetricSnapshot.value.cum_return),
    },
    {
      label: '年化收益',
      value: formatPercent(performanceMetricSnapshot.value.ann_return),
      note: activeRangeOption.value.label,
      valueClass: metricTrendClass(performanceMetricSnapshot.value.ann_return),
    },
    {
      label: '最大回撤',
      value: formatDrawdown(performanceMetricSnapshot.value.max_drawdown),
      note: '区间峰谷回撤',
      valueClass: 'metric-down',
    },
    {
      label: '年化波动',
      value: formatPercent(visibleCurveMetrics.value.ann_volatility),
      note: '由区间日收益推导',
    },
    {
      label: '夏普比率',
      value: formatPlainNumber(performanceMetricSnapshot.value.sharpe, 2),
      note: buildSharpeMetricNote(performanceMetricSnapshot.value.sharpe),
      valueClass: metricQualityClass(performanceMetricSnapshot.value.sharpe, 1.5, 0.5),
    },
    {
      label: '净值点',
      value: formatInteger(visibleNetValueDates.value.length),
      note: '当前区间有效样本',
    },
  ])

  const researchYearlyRows = computed<TableRow[]>(() => {
    const dates = Array.isArray(effectiveNetValue.value?.dates) ? effectiveNetValue.value.dates.map(String) : []
    const values = Array.isArray(effectiveNetValue.value?.net_value)
      ? effectiveNetValue.value.net_value.map(Number)
      : []
    const usableCount = Math.min(dates.length, values.length)
    if (!usableCount) {
      return (analysis.value?.period_stats?.yearly ?? []).map((row) => ({
        period: row.period,
        return: formatPercent(row.return),
        max_drawdown: formatDrawdown(row.max_drawdown),
        day_count: formatInteger(row.day_count),
        positive_days: formatInteger(row.positive_days),
        negative_days: formatInteger(row.negative_days),
      }))
    }

    const yearIndices = new Map<string, number[]>()
    for (let index = 0; index < usableCount; index += 1) {
      if (!Number.isFinite(values[index]) || values[index] <= 0) continue
      const dateKey = normalizeDateKey(dates[index])
      const year = dateKey.slice(0, 4)
      if (!/^\d{4}$/.test(year)) continue
      const indices = yearIndices.get(year) ?? []
      indices.push(index)
      yearIndices.set(year, indices)
    }

    let previousValue = 1
    return Array.from(yearIndices.entries())
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([year, indices]) => {
        const baseline = previousValue
        let peak = baseline
        let prior = baseline
        let maxDrawdown = 0
        let positiveDays = 0
        let negativeDays = 0

        for (const index of indices) {
          const value = values[index]
          if (value > prior) positiveDays += 1
          else if (value < prior) negativeDays += 1
          peak = Math.max(peak, value)
          if (peak > 0) maxDrawdown = Math.max(maxDrawdown, 1 - value / peak)
          prior = value
        }

        const lastValue = values[indices[indices.length - 1]]
        const yearlyReturn = baseline > 0 ? lastValue / baseline - 1 : null
        previousValue = lastValue
        return {
          period: year,
          return: formatPercent(yearlyReturn),
          max_drawdown: formatDrawdown(maxDrawdown),
          day_count: formatInteger(indices.length),
          positive_days: formatInteger(positiveDays),
          negative_days: formatInteger(negativeDays),
        }
      })
  })

  const scoreComponentRows = computed<TableRow[]>(() => {
    const components = analysis.value?.score?.components ?? {}
    const weights = analysis.value?.score?.weights ?? {}
    const labels: Record<string, string> = {
      return_quality: '收益能力',
      risk_control: '回撤控制',
      stability: '稳定性',
      trade_quality: '交易质量',
      sample_quality: '样本质量',
      regime_robustness: '市场状态稳健性',
    }
    return Object.entries(labels).map(([key, label]) => ({
      component: label,
      score: formatPlainNumber(components[key as keyof typeof components], 1),
      weight: formatPercent(weights[key as keyof typeof weights]),
    }))
  })

  const marketStateRows = computed<TableRow[]>(() => {
    const rows = analysis.value?.market_state?.states?.trend ?? []
    return rows.map((row) => ({
      label: row.label,
      day_count: formatInteger(row.day_count),
      return: formatPercent(row.return),
      benchmark_return: formatPercent(row.benchmark_return),
      excess_return: formatPercent(row.excess_return),
      max_drawdown: formatDrawdown(row.max_drawdown),
      positive_day_ratio: formatPercent(row.positive_day_ratio),
    }))
  })

  const marketStateBars = computed(() => {
    const rows = analysis.value?.market_state?.states?.trend ?? []
    const totalDays = rows.reduce((sum, row) => sum + Math.max(0, readNumber(row.day_count) ?? 0), 0)
    return rows.map((row, index) => {
      const dayCount = Math.max(0, readNumber(row.day_count) ?? 0)
      return {
        label: row.label || `状态 ${index + 1}`,
        percentage: totalDays > 0 ? (dayCount / totalDays) * 100 : 0,
        tone: ['bull', 'range', 'bear'][index] || 'range',
        dayCount,
        returnValue: readNumber(row.return),
        returnText: formatPercent(row.return),
        excessReturnText: formatPercent(row.excess_return),
        maxDrawdownText: formatDrawdown(row.max_drawdown),
      }
    })
  })

  const reviewMetricCards = computed<DetailMetricCell[]>(() => {
    const overview = review.value?.overview ?? {}
    return [
      { label: '覆盖交易日', value: formatInteger(overview.holding_date_count), valueClass: '' },
      { label: '涉及股票', value: formatInteger(overview.unique_stock_count), valueClass: '' },
      { label: '平均持仓数', value: formatPlainNumber(overview.avg_holding_count, 2), valueClass: '' },
      { label: '平均仓位', value: formatPercent(overview.avg_position_ratio), valueClass: '' },
      {
        label: '风控事件',
        value: formatInteger(overview.risk_event_count),
        valueClass: readNumber(overview.risk_event_count) ? 'metric-down' : '',
      },
      { label: '仓位变更', value: formatInteger(overview.position_change_count), valueClass: '' },
    ]
  })

  const reviewStockRows = computed<TableRow[]>(() => {
    const rows = review.value?.stocks ?? []
    return rows.slice(0, 30).map((row) => ({
      stock: buildHoldingStockText(row.code, row.name, row.latest_unrealized_pnl),
      holding_days: formatInteger(row.holding_days),
      date_range: [row.first_date, row.last_date].filter(Boolean).join(' ~ ') || '-',
      latest_holding_value: formatMoney(row.latest_holding_value),
      max_holding_value: formatMoney(row.max_holding_value),
      latest_unrealized_pnl: formatSignedMoney(row.latest_unrealized_pnl),
      realized_return_sum: formatPercent(row.realized_return_sum),
      avg_position_ratio: formatPercent(row.avg_position_ratio),
      trade_count: formatInteger(row.trade_count),
    }))
  })

  const scoreDetailsSummary = computed(() => {
    const validRows = scoreComponentRows.value.filter((row) => row.score !== '-')
    return validRows.length ? `回测全周期 · ${validRows.length} 个评分维度` : '回测全周期 · 暂无评分拆解'
  })

  const marketStateSummary = computed(() => {
    const labels = marketStateRows.value.map((row) => String(row.label || '').trim()).filter(Boolean)
    return labels.length ? `回测全周期 · ${labels.join('/')} ${labels.length} 类` : '回测全周期 · 暂无市场状态切片'
  })

  const yearlyPerformanceSummary = computed(() => {
    return researchYearlyRows.value.length
      ? `实际数据全周期 · ${researchYearlyRows.value.length} 个年度表现`
      : '实际数据全周期 · 暂无年度表现'
  })

  const returnHeatmapSummary = computed(() => {
    const points = visibleNetValueDates.value.length
    const rangeLabel = activeRange.value === 'all' ? '全周期' : activeRangeOption.value.label
    return points ? `${rangeLabel} · 基于 ${points} 个净值点聚合` : `${rangeLabel} · 等待净值数据`
  })

  const reviewStocksSummary = computed(() => {
    const total = review.value?.stocks?.length ?? 0
    if (!total) return '股票复盘：暂无数据'
    return `股票复盘：展示 Top ${reviewStockRows.value.length} / ${total}`
  })

  const tradeRecordsForDistribution = computed(() => {
    if (!trades.value?.records) return null
    const columns = resolveTradeColumns(
      trades.value.records,
      Array.isArray(trades.value.columns) ? trades.value.columns : [],
    )
    if (!columns.code || !columns.buyDate || !columns.sellDate) return null
    const result: DetailTradeDistributionRecord[] = []
    for (const row of trades.value.records) {
      const code = String(row[columns.code] || '').trim()
      const name = columns.name ? String(row[columns.name] || '').trim() : ''
      const buyDate = String(row[columns.buyDate] || '').trim()
      const sellDate = String(row[columns.sellDate] || '').trim()
      if (!code || !buyDate || !sellDate) continue
      const holdingDaysValue = row['持仓天数'] ?? row['持仓日'] ?? row['holding_days'] ?? row['hold_days']
      const holdingDays = readNumber(holdingDaysValue) ?? inferHoldingDays(buyDate, sellDate)
      const returnRateValue = row['收益率'] ?? row['return_rate'] ?? row['盈亏比例'] ?? row['盈亏'] ?? row['return']
      const returnRate = readRateValue(returnRateValue) ?? 0
      result.push({
        stock_code: code,
        stock_name: name,
        entry_date: buyDate,
        exit_date: sellDate,
        holding_days: holdingDays,
        return_rate: returnRate,
      })
    }
    return result.length > 0 ? result : null
  })

  const visibleTradeRecordsForDistribution = computed(() => {
    const records = tradeRecordsForDistribution.value
    const dates = visibleNetValueDates.value
    const startDate = normalizeDateKey(dates[0])
    const endDate = normalizeDateKey(dates[dates.length - 1])
    if (!records || !startDate || !endDate) return records
    const filtered = records.filter((record) => {
      const entryDate = normalizeDateKey(record.entry_date)
      const exitDate = normalizeDateKey(record.exit_date)
      if (!entryDate || !exitDate) return false
      return exitDate >= startDate && entryDate <= endDate
    })
    return filtered.length ? filtered : null
  })

  function setActiveRange(range: DetailRangeId) {
    activeRange.value = range
  }

  return {
    activeRange,
    activeRangeOption,
    netValueDates,
    rangeStartDate,
    visibleNetValue,
    visibleNetValueDates,
    visibleDateRangeText,
    visibleCurveMetrics,
    fullCurveMetrics,
    fullMetricSnapshot,
    performanceMetricSnapshot,
    headlineMetricCards,
    decisionMetricCards,
    researchConclusion,
    researchConclusionTone,
    researchConclusionNote,
    performanceMetricCells,
    performanceIntervalMetrics,
    researchYearlyRows,
    scoreComponentRows,
    marketStateRows,
    marketStateBars,
    reviewMetricCards,
    reviewStockRows,
    reviewStocksSummary,
    scoreDetailsSummary,
    marketStateSummary,
    yearlyPerformanceSummary,
    returnHeatmapSummary,
    visibleTradeRecordsForDistribution,
    setActiveRange,
  }
}
