import { computed, ref, watch, type Ref, type ComputedRef } from 'vue'
import type {
  DailyHoldingRow,
  DailyHoldingHistoryRow,
  DailyHoldingsPayload,
  DailyHoldingsSummary,
  DailyHoldingsSummaryPayload,
  HoldingsCurrentView,
  HoldingsDisplayMode,
  LibraryDetailResponse,
  SlotAggregatedHoldingRow,
  StockAggregatedHoldingRow,
  TableRow,
  TradesPayload,
} from '../../../types/library'
import {
  buildEffectiveDailyHoldings,
  buildHoldingsRowsBySlot,
  buildHoldingsRowsByStock,
  flattenDailyHoldings,
  getDailyHoldingsRowsForDate,
  getEffectiveHoldingsCurrentView,
  historyRowMatchesFilters,
  holdingDirectionLabel,
  holdingSharesScaled,
  normalizeHoldingsCurrentView,
  normalizeHoldingsDirectionFilterValue,
  normalizeHoldingsSlotFilterValue,
  resolveHoldingsSlotOptions,
} from '../holdingsAggregation'
import {
  buildHoldingStockText,
  buildSlotStockListText,
  formatCurrencyUnit,
  formatHoldingRatio,
  formatHoldingShares,
  formatInteger,
  formatMoney,
  formatPercent,
  formatPlainNumber,
  formatSignedMoney,
  isRecord,
  metricTrendClass,
  normalizeDateKey,
  readNumber,
  readString,
} from '../detailFormatters'
import type { DetailExposureRow, DetailMetricCell } from '../detailPageContext'

export interface TableColumn {
  key: string
  label: string
  align?: 'left' | 'center' | 'right'
}

const CURRENT_HOLDING_DETAIL_COLUMNS: TableColumn[] = [
  { key: 'slot', label: '槽位' },
  { key: 'stock', label: '股票' },
  { key: 'direction', label: '方向' },
  { key: 'close', label: '收盘价', align: 'right' },
  { key: 'cost_price', label: '成本价', align: 'right' },
  { key: 'shares', label: '有效股数', align: 'right' },
  { key: 'original_shares', label: '原始股数', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'position_ratio', label: '合计仓位', align: 'right' },
]

const CURRENT_HOLDING_STOCK_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'slots_text', label: '涉及组合' },
  { key: 'close', label: '收盘价', align: 'right' },
  { key: 'cost_price', label: '成本价', align: 'right' },
  { key: 'shares', label: '有效股数', align: 'right' },
  { key: 'original_shares', label: '原始股数', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'position_ratio', label: '合计仓位', align: 'right' },
]

const CURRENT_HOLDING_STOCK_SIMPLE_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'shares', label: '当前股数', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
]

const CURRENT_HOLDING_SLOT_COLUMNS: TableColumn[] = [
  { key: 'slot', label: '槽位' },
  { key: 'stock_count', label: '持仓只数', align: 'right' },
  { key: 'stocks_text', label: '股票列表' },
  { key: 'shares', label: '有效股数', align: 'right' },
  { key: 'original_shares', label: '原始股数', align: 'right' },
  { key: 'cost_value', label: '成本市值', align: 'right' },
  { key: 'holding_value', label: '持仓市值', align: 'right' },
  { key: 'unrealized_pnl', label: '浮动盈亏', align: 'right' },
  { key: 'unrealized_pnl_pct', label: '盈亏比例', align: 'right' },
  { key: 'nv', label: '净值', align: 'right' },
  { key: 'position_ratio', label: '合计仓位', align: 'right' },
]

export const DYNAMIC_PORTFOLIO_COLUMNS: TableColumn[] = [
  { key: 'stock', label: '股票' },
  { key: 'target_weight', label: '目标仓位', align: 'right' },
  { key: 'actual_weight', label: '实际仓位', align: 'right' },
  { key: 'weight_deviation', label: '仓位偏离', align: 'right' },
  { key: 'actual_qty', label: '实际股数', align: 'right' },
  { key: 'actual_value', label: '实际市值', align: 'right' },
  { key: 'close', label: '收盘价', align: 'right' },
]

export const HOLDING_HISTORY_COLUMNS: TableColumn[] = [
  { key: 'date', label: '日期' },
  ...CURRENT_HOLDING_DETAIL_COLUMNS,
]

function normalizeHoldingsTradeDirection(direction: unknown, source: unknown): '' | 'buy' | 'sell' {
  const rawDirection = String(direction || '').trim()
  const rawSource = String(source || '').trim()
  if (rawDirection === '买入' || rawDirection === '加仓' || rawDirection === '恢复') return 'buy'
  if (rawDirection === '卖出' || rawDirection === '减仓') return 'sell'
  if (rawSource === '风控') {
    const lowered = rawDirection.toLowerCase()
    if (lowered === 'buy') return 'buy'
    if (lowered === 'sell') return 'sell'
  }
  return ''
}

function getExecutionTaxCost(row: TableRow): number | null {
  return readNumber(row['手续费+印花税']) ?? readNumber(row['总成本'])
}

function buildDailyTradeSummary(rows: TableRow[]) {
  let buyCount = 0
  let sellCount = 0
  let riskCount = 0
  let totalCost = 0
  let netCashDelta = 0
  for (const row of rows) {
    const direction = String(row['方向'] || '').trim()
    const source = String(row['来源'] || '').trim()
    const normalizedDirection = normalizeHoldingsTradeDirection(direction, source)
    const totalCostValue = getExecutionTaxCost(row)
    const cashDeltaValue = readNumber(row['资金变动'])
    if (normalizedDirection === 'buy') buyCount += 1
    if (normalizedDirection === 'sell') sellCount += 1
    if (source === '风控' || direction === '减仓' || direction === '加仓' || direction === '恢复') riskCount += 1
    if (totalCostValue != null) totalCost += totalCostValue
    if (cashDeltaValue != null) netCashDelta += cashDeltaValue
  }
  return {
    recordCount: rows.length,
    buyCount,
    sellCount,
    riskCount,
    totalCost: Number(totalCost.toFixed(2)),
    netCashDelta: Number(netCashDelta.toFixed(2)),
  }
}

export function resolveInitialFocusDate(payload: DailyHoldingsPayload | null): string {
  const dates = payload?.dates ?? []
  if (!dates.length) return ''
  for (let index = dates.length - 1; index >= 0; index -= 1) {
    const dateKey = dates[index]
    const rows = getDailyHoldingsRowsForDate(payload, dateKey)
    if (rows.length) return dateKey
  }
  return dates[dates.length - 1]
}

function holdingsCurrentViewLabel(value: HoldingsCurrentView): string {
  if (value === 'stock') return '按股票汇总'
  if (value === 'slot') return '按槽位汇总'
  return '原始明细'
}

function buildDetailHoldingDisplayRow(row: DailyHoldingRow, dateKey: string): TableRow {
  const code = String(row.code || '').trim()
  const name = String(row.name || '').trim()
  const scaled = holdingSharesScaled(row)
  return {
    date: dateKey,
    slot: row.slot ? String(row.slot) : '-',
    stock: buildHoldingStockText(code, name, row.unrealized_pnl),
    direction: holdingDirectionLabel(row.dir),
    shares: formatHoldingShares(row.shares, scaled),
    close: formatCurrencyUnit(row.close, 2),
    cost_price: formatCurrencyUnit(row.cost_price, 4),
    original_shares: formatInteger(row.original_shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    nv: formatPlainNumber(row.nv, 4),
    position_ratio: formatHoldingRatio(row.effective_position_ratio ?? row.utilization_rate),
  }
}

function buildStockHoldingDisplayRow(row: StockAggregatedHoldingRow, simple: boolean): TableRow {
  const scaled = holdingSharesScaled({
    shares_scaled: row.shares_scaled,
    shares: row.shares,
    original_shares: row.original_shares,
  })
  return {
    stock: buildHoldingStockText(row.code, row.name, row.unrealized_pnl),
    slots_text: String(row.slots_text || '-'),
    close: formatCurrencyUnit(row.close, 2),
    cost_price: formatCurrencyUnit(row.cost_price, 4),
    shares: formatHoldingShares(row.shares, scaled),
    original_shares: formatInteger(row.original_shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    position_ratio: simple ? undefined : formatHoldingRatio(row.position_ratio),
  }
}

function buildSlotHoldingDisplayRow(row: SlotAggregatedHoldingRow): TableRow {
  const scaled = holdingSharesScaled({
    shares_scaled: row.shares_scaled,
    shares: row.shares,
    original_shares: row.original_shares,
  })
  return {
    slot: String(row.slot || '-'),
    stock_count: formatInteger(row.stock_count),
    stocks_text: buildSlotStockListText(row.stock_items, row.stocks_text),
    shares: formatHoldingShares(row.shares, scaled),
    original_shares: formatInteger(row.original_shares),
    cost_value: formatMoney(row.cost_value),
    holding_value: formatMoney(row.holding_value),
    unrealized_pnl: formatSignedMoney(row.unrealized_pnl),
    unrealized_pnl_pct: formatPercent(row.unrealized_pnl_pct),
    nv: formatPlainNumber(row.nv, 4),
    position_ratio: formatHoldingRatio(row.position_ratio),
  }
}

function buildCurrentHoldingDisplayRows(
  rows: Array<DailyHoldingRow | StockAggregatedHoldingRow | SlotAggregatedHoldingRow>,
  view: HoldingsCurrentView,
  mode: HoldingsDisplayMode,
  dateKey: string,
): TableRow[] {
  if (view === 'stock') {
    return rows.map((row) => buildStockHoldingDisplayRow(row as StockAggregatedHoldingRow, mode === 'simple'))
  }
  if (view === 'slot') {
    return rows.map((row) => buildSlotHoldingDisplayRow(row as SlotAggregatedHoldingRow))
  }
  return rows.map((row) => buildDetailHoldingDisplayRow(row as DailyHoldingRow, dateKey))
}

function csvEscapeCell(value: unknown): string {
  const text = String(value ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

const HTML_ESCAPE_MAP: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

function htmlEscapeCell(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, (char) => HTML_ESCAPE_MAP[char] || char)
}

function downloadTextFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType })
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => window.URL.revokeObjectURL(url), 0)
}

function safeDownloadName(value: string): string {
  return (value || 'strategy').replace(/[<>:"/\\|?*\x00-\x1F]+/g, '_')
}

function buildTableCsv(rows: ReadonlyArray<Record<string, unknown>>, columnKeys?: string[]): string {
  if (!rows.length) return ''
  const columns = columnKeys?.length ? columnKeys : Object.keys(rows[0])
  return `\uFEFF${[
    columns.map(csvEscapeCell).join(','),
    ...rows.map((row) => columns.map((column) => csvEscapeCell(row[column])).join(',')),
  ].join('\r\n')}`
}

function buildHoldingsCsv(rows: Array<Record<string, string | number | null>>): string {
  return buildTableCsv(rows)
}

function buildHoldingsExcelHtml(rows: Array<Record<string, string | number | null>>): string {
  if (!rows.length) return ''
  const columns = Object.keys(rows[0])
  return `
    <html xmlns:o="urn:schemas-microsoft-com:office:office"
          xmlns:x="urn:schemas-microsoft-com:office:excel"
          xmlns="http://www.w3.org/TR/REC-html40">
      <head>
        <meta charset="UTF-8">
        <style>
          table { border-collapse: collapse; font-family: sans-serif; font-size: 12px; }
          th { background: #f3f6fa; font-weight: bold; border: 1px solid #d5deea; padding: 6px 10px; }
          td { border: 1px solid #e2eaf4; padding: 6px 10px; }
        </style>
      </head>
      <body>
        <table>
          <thead>
            <tr>${columns.map((column) => `<th>${htmlEscapeCell(column)}</th>`).join('')}</tr>
          </thead>
          <tbody>
            ${rows.map((row) => `<tr>${columns.map((column) => `<td>${htmlEscapeCell(row[column])}</td>`).join('')}</tr>`).join('')}
          </tbody>
        </table>
      </body>
    </html>
  `.trim()
}

export function useStrategyHoldings(options: {
  name: () => string
  detail: Ref<LibraryDetailResponse | null>
  holdings: Ref<DailyHoldingsPayload | null>
  holdingsSummaryPayload: Ref<DailyHoldingsSummaryPayload | null>
  trades: Ref<TradesPayload | null>
  cacheActualEndDate: ComputedRef<string>
  fullHoldingsLoaded: Ref<boolean>
  fullHoldingsLoading: Ref<boolean>
  loading: Ref<boolean>
  supportingDataLoading: Ref<boolean>
  ensureFullDataForSection: (sectionId: string, currentToken?: number) => Promise<void>
  getLoadToken: () => number
  setDetailViewMode: (mode: 'simple' | 'advanced') => void
  setPanelExpanded: (panelId: string, expanded: boolean) => void
}) {
  const {
    name,
    holdings,
    holdingsSummaryPayload,
    trades,
    cacheActualEndDate,
    fullHoldingsLoaded,
    fullHoldingsLoading,
    loading,
    supportingDataLoading,
    ensureFullDataForSection,
    getLoadToken,
    setDetailViewMode,
    setPanelExpanded,
  } = options

  const focusDate = ref('')
  const showcaseFocusDate = ref('')
  const holdingsDisplayMode = ref<HoldingsDisplayMode>('simple')
  const holdingsCurrentView = ref<HoldingsCurrentView>('detail')
  const holdingsHistorySearchInput = ref('')
  const holdingsHistorySearch = ref('')
  const holdingsSlotFilter = ref('all')
  const holdingsDirectionFilter = ref<'all' | 'buy' | 'sell' | 'hold'>('all')

  let holdingHistorySearchTimer: number | null = null

  watch(holdingsHistorySearchInput, (nextQuery) => {
    if (holdingHistorySearchTimer) window.clearTimeout(holdingHistorySearchTimer)
    holdingHistorySearchTimer = window.setTimeout(() => {
      holdingsHistorySearch.value = nextQuery.trim()
    }, 150)
  })

  const effectiveHoldings = computed<DailyHoldingsPayload | null>(() =>
    buildEffectiveDailyHoldings(holdings.value, cacheActualEndDate.value),
  )

  const isDynamicTargetWeight = computed(
    () =>
      String(effectiveHoldings.value?.portfolio_mode || '')
        .trim()
        .toLowerCase() === 'target_weight',
  )

  const holdingsDates = computed(() => effectiveHoldings.value?.dates ?? [])

  const latestHoldingDate = computed(() =>
    holdingsDates.value.reduce((latest, date) => {
      if (!latest) return date
      return normalizeDateKey(date) > normalizeDateKey(latest) ? date : latest
    }, ''),
  )

  const effectiveHoldingsView = computed<HoldingsCurrentView>(() =>
    isDynamicTargetWeight.value
      ? 'stock'
      : getEffectiveHoldingsCurrentView(holdingsDisplayMode.value, holdingsCurrentView.value),
  )

  const holdingsStatusText = computed(() => {
    if (loading.value) return '正在加载每日持仓...'
    if (supportingDataLoading.value) return '正在加载持仓摘要...'
    if (fullHoldingsLoading.value) return '正在加载完整持仓历史...'
    if (!effectiveHoldings.value) return '暂无每日持仓缓存，请先重新回测生成新版数据。'
    if (!holdingsDates.value.length) return '当前每日持仓缓存为空。'
    if (!fullHoldingsLoaded.value) return `已加载 ${holdingsDates.value.length} 个交易日摘要，进入本区后读取完整快照。`
    return `已加载 ${holdingsDates.value.length} 个交易日，可按日期查看账户摘要、持仓与成交。`
  })

  const holdingsSummary = computed<DailyHoldingsSummary | null>(() => {
    if (!effectiveHoldings.value || !focusDate.value) return null
    return effectiveHoldings.value.summary_by_date?.[focusDate.value] ?? null
  })

  function formatSignedPercent(value: unknown): string {
    const numeric = readNumber(value)
    if (numeric == null) return '-'
    return `${numeric > 0 ? '+' : ''}${formatPercent(numeric)}`
  }

  const dynamicPortfolioSnapshot = computed(() => {
    if (!isDynamicTargetWeight.value || !focusDate.value) return null
    return effectiveHoldings.value?.dynamic_portfolio?.snapshots_by_date?.[focusDate.value] ?? null
  })

  const dynamicPortfolioRows = computed<TableRow[]>(() => {
    const rows = dynamicPortfolioSnapshot.value?.rows
    if (!Array.isArray(rows)) return []
    return rows
      .map((row) => {
        const code = readString(row?.stock_code)
        return {
          stock: code || '-',
          target_weight: formatPercent(row?.target_weight),
          actual_weight: formatPercent(row?.actual_weight),
          weight_deviation: formatSignedPercent(row?.weight_deviation),
          actual_qty: formatInteger(row?.actual_qty),
          actual_value: formatMoney(row?.actual_value),
          close: formatPlainNumber(row?.close, 2),
        }
      })
      .filter((row) => row.stock !== '-')
  })

  const dynamicPortfolioReasons = computed(() => {
    const reasons = dynamicPortfolioSnapshot.value?.deviation?.reasons
    if (!Array.isArray(reasons)) return []
    return Array.from(
      new Set(
        reasons.flatMap((item) => {
          if (!isRecord(item)) return []
          const reason = readString(item.reason)
          if (!reason) return []
          const details = [readString(item.stock_code), readString(item.side), readString(item.status), reason]
          const remaining = readNumber(item.remaining_qty)
          if (remaining != null) details.push(`剩余 ${formatInteger(remaining)} 股`)
          return [details.filter(Boolean).join(' · ')]
        }),
      ),
    )
  })

  const dynamicPortfolioCashCards = computed(() => {
    const snapshot = dynamicPortfolioSnapshot.value
    const cash = snapshot?.cash
    if (!cash) return []
    return [
      { label: '目标现金仓位', value: formatPercent(cash.target_weight), valueClass: '' },
      { label: '实际现金仓位', value: formatPercent(cash.actual_weight), valueClass: '' },
      { label: '现金仓位偏离', value: formatSignedPercent(cash.weight_deviation), valueClass: '' },
      { label: '实际现金', value: formatMoney(cash.actual_value), valueClass: '' },
      {
        label: '总绝对偏离',
        value: formatPercent(snapshot?.deviation?.absolute_weight),
        valueClass: readNumber(snapshot?.deviation?.absolute_weight) ? 'metric-down' : '',
      },
    ]
  })

  const dynamicPortfolioNote = computed(() => {
    const snapshot = dynamicPortfolioSnapshot.value
    if (!snapshot) return '当前交易日没有动态目标快照。'
    const details = [
      snapshot.target_id ? `目标 ${snapshot.target_id}` : '',
      snapshot.decision_date ? `决策日 ${snapshot.decision_date}` : '',
      snapshot.execution_date ? `执行日 ${snapshot.execution_date}` : '',
    ].filter(Boolean)
    return details.join(' · ') || '当前交易日的目标与实际账户快照。'
  })

  const currentHoldingRawRows = computed<DailyHoldingRow[]>(() =>
    getDailyHoldingsRowsForDate(effectiveHoldings.value, focusDate.value),
  )

  const currentHoldingViewRows = computed<
    Array<DailyHoldingRow | StockAggregatedHoldingRow | SlotAggregatedHoldingRow>
  >(() => {
    const rows = currentHoldingRawRows.value
    if (effectiveHoldingsView.value === 'stock') {
      return buildHoldingsRowsByStock(rows)
    }
    if (effectiveHoldingsView.value === 'slot') {
      return buildHoldingsRowsBySlot(rows)
    }
    return rows
  })

  const currentHoldingDisplayRows = computed<TableRow[]>(() =>
    buildCurrentHoldingDisplayRows(
      currentHoldingViewRows.value,
      effectiveHoldingsView.value,
      holdingsDisplayMode.value,
      focusDate.value,
    ),
  )

  const currentHoldingColumns = computed<TableColumn[]>(() => {
    if (effectiveHoldingsView.value === 'stock') {
      return holdingsDisplayMode.value === 'simple'
        ? CURRENT_HOLDING_STOCK_SIMPLE_COLUMNS
        : CURRENT_HOLDING_STOCK_COLUMNS
    }
    if (effectiveHoldingsView.value === 'slot') {
      return CURRENT_HOLDING_SLOT_COLUMNS
    }
    return CURRENT_HOLDING_DETAIL_COLUMNS
  })

  const holdingsViewOptions = computed(() => {
    if (isDynamicTargetWeight.value) return []
    return [
      { value: 'detail' as HoldingsCurrentView, label: '原始明细' },
      { value: 'stock' as HoldingsCurrentView, label: '按股票汇总' },
      { value: 'slot' as HoldingsCurrentView, label: '按槽位汇总' },
    ]
  })

  const showHoldingsViewToggle = computed(() => holdingsDisplayMode.value === 'pro' && !isDynamicTargetWeight.value)
  const showHoldingsSlotFilter = computed(() => !isDynamicTargetWeight.value)
  const showHoldingsHistory = computed(() => holdingsDisplayMode.value === 'pro')
  const showHoldingsExport = computed(() => holdingsDisplayMode.value === 'pro')
  const canExportFocusedHoldings = computed(() =>
    Boolean(showHoldingsExport.value && focusDate.value && currentHoldingViewRows.value.length),
  )

  const holdingsCurrentNote = computed(() => {
    if (!focusDate.value) return '当前没有可定位的交易日。'
    if (!currentHoldingRawRows.value.length) return `当前焦点日：${focusDate.value} · 该交易日没有持仓，视为当日空仓。`
    if (holdingsDisplayMode.value === 'simple') {
      return `当前焦点日：${focusDate.value} · 普通模式 · 默认按股票汇总展示`
    }
    return `当前焦点日：${focusDate.value} · ${holdingsCurrentViewLabel(effectiveHoldingsView.value)}视图 · 导出跟随当前视图`
  })

  const holdingsSlotOptions = computed(() => resolveHoldingsSlotOptions(effectiveHoldings.value))

  const holdingHistoryRows = computed<DailyHoldingHistoryRow[]>(() => flattenDailyHoldings(effectiveHoldings.value))
  const holdingHistoryFilteredRows = computed<DailyHoldingHistoryRow[]>(() => {
    const slotFilter = normalizeHoldingsSlotFilterValue(holdingsSlotFilter.value, effectiveHoldings.value)
    const directionFilter = normalizeHoldingsDirectionFilterValue(holdingsDirectionFilter.value)
    return holdingHistoryRows.value.filter((row) =>
      historyRowMatchesFilters(row, {
        searchValue: holdingsHistorySearch.value,
        slotFilter,
        directionFilter,
      }),
    )
  })

  const holdingHistoryDisplayRows = computed<TableRow[]>(() => {
    return holdingHistoryFilteredRows.value.map((row) => buildDetailHoldingDisplayRow(row, row.trade_date || ''))
  })

  const latestHoldingsSummary = computed<DailyHoldingsSummary | null>(() => {
    if (!effectiveHoldings.value || !latestHoldingDate.value) return null
    return effectiveHoldings.value.summary_by_date?.[latestHoldingDate.value] ?? null
  })

  const overviewHoldingRawRows = computed<DailyHoldingRow[]>(() => {
    return getDailyHoldingsRowsForDate(effectiveHoldings.value, latestHoldingDate.value)
  })

  const overviewHoldingStockRows = computed<StockAggregatedHoldingRow[]>(() => {
    return buildHoldingsRowsByStock(overviewHoldingRawRows.value)
  })

  const latestPositionRatio = computed(() => {
    const positionValue = readNumber(latestHoldingsSummary.value?.position_value)
    const asset = readNumber(latestHoldingsSummary.value?.asset)
    if (positionValue != null && asset != null && asset > 0) return positionValue / asset
    const ratios = overviewHoldingStockRows.value
      .map((row) => readNumber(row.position_ratio))
      .filter((value): value is number => value != null)
    return ratios.length ? ratios.reduce((sum, value) => sum + value, 0) : null
  })

  const latestCashRatio = computed(() => {
    const cash = readNumber(latestHoldingsSummary.value?.cash)
    const asset = readNumber(latestHoldingsSummary.value?.asset)
    if (cash != null && asset != null && asset > 0) return cash / asset
    const positionRatio = latestPositionRatio.value
    return positionRatio == null ? null : Math.max(0, 1 - positionRatio)
  })

  const overviewExposureRows = computed<DetailExposureRow[]>(() => {
    const asset = readNumber(latestHoldingsSummary.value?.asset)
    return overviewHoldingStockRows.value
      .map((row) => {
        const holdingValue = readNumber(row.holding_value)
        const fallbackRatio = readNumber(row.position_ratio)
        const weight = holdingValue != null && asset != null && asset > 0 ? holdingValue / asset : fallbackRatio
        const code = readString(row.code)
        const name = readString(row.name)
        return {
          key: `${code}-${name}`,
          label: [code, name].filter(Boolean).join(' ') || '未命名持仓',
          weight: weight == null ? 0 : Math.max(0, weight),
          value: formatMoney(holdingValue),
        }
      })
      .filter((row) => row.weight > 0)
      .sort((left, right) => right.weight - left.weight)
      .slice(0, 5)
  })

  const overviewExecutionFacts = computed(() => [
    {
      label: '总资产',
      value: formatMoney(latestHoldingsSummary.value?.asset),
      valueClass: '',
    },
    {
      label: '最新净值',
      value: formatPlainNumber(latestHoldingsSummary.value?.net_value, 4),
      valueClass: '',
    },
    {
      label: '当前仓位',
      value: formatPercent(latestPositionRatio.value),
      valueClass: '',
    },
    {
      label: '现金比例',
      value: formatPercent(latestCashRatio.value),
      valueClass: '',
    },
    {
      label: '持仓股票',
      value: `${overviewHoldingStockRows.value.length} 只`,
      valueClass: '',
    },
    {
      label: '浮动盈亏',
      value: formatSignedMoney(latestHoldingsSummary.value?.unrealized_pnl),
      valueClass: metricTrendClass(latestHoldingsSummary.value?.unrealized_pnl),
    },
  ])

  const overviewExecutionState = computed(() => {
    if (!latestHoldingDate.value) return { label: '等待持仓数据', tone: 'is-idle' }
    if (!overviewHoldingStockRows.value.length) return { label: '当前空仓', tone: 'is-idle' }
    return { label: '持仓运行中', tone: 'is-active' }
  })

  const holdingHistoryNote = computed(() => {
    if (!effectiveHoldings.value) return '当前策略还没有可展示的按日持仓历史表。'
    if (!fullHoldingsLoaded.value) return '正在准备完整按日持仓历史表...'
    if (!holdingHistoryRows.value.length) return '暂无按日持仓历史记录'
    if (holdingHistoryFilteredRows.value.length === holdingHistoryRows.value.length) {
      return `${holdingHistoryRows.value.length} 条按日持仓记录`
    }
    return `${holdingHistoryFilteredRows.value.length}/${holdingHistoryRows.value.length} 条按日持仓记录`
  })

  const holdingHistoryEmptyText = computed(() => {
    if (!fullHoldingsLoaded.value) return '正在加载完整按日持仓历史。'
    if (!effectiveHoldings.value || !holdingHistoryRows.value.length) return '当前策略还没有可展示的按日持仓历史表。'
    if (!holdingHistoryFilteredRows.value.length) return '当前筛选条件下没有匹配的持仓记录。'
    return '暂无按日持仓历史。'
  })

  const holdingHistoryPanelSummary = computed(() => {
    if (!fullHoldingsLoaded.value) {
      const count = holdingsSummaryPayload.value?.summary.holding_row_count ?? 0
      return count ? `按日持仓历史：摘要已就绪，完整 ${count} 条` : '按日持仓历史：等待完整数据'
    }
    if (!holdingHistoryRows.value.length) return '按日持仓历史：暂无数据'
    if (holdingHistoryFilteredRows.value.length === holdingHistoryRows.value.length) {
      return `按日持仓历史：${holdingHistoryRows.value.length} 条`
    }
    return `按日持仓历史：${holdingHistoryFilteredRows.value.length}/${holdingHistoryRows.value.length} 条`
  })

  const holdingsHeatmapSummary = computed(() => {
    return holdingsDates.value.length ? `${holdingsDates.value.length} 个交易日仓位` : '暂无持仓缓存'
  })

  const flattenedHoldings = computed(() => {
    if (!effectiveHoldings.value) return null
    const result: Array<{ trade_date: string; position_ratio: number }> = []
    for (const date of effectiveHoldings.value.dates) {
      const summary = effectiveHoldings.value.summary_by_date?.[date]
      const positionValue = readNumber(summary?.position_value) ?? 0
      const asset = readNumber(summary?.asset) ?? 0
      result.push({
        trade_date: date,
        position_ratio: asset > 0 ? Number((positionValue / asset).toFixed(6)) : 0,
      })
    }
    return result.length > 0 ? result : null
  })

  const focusDateIndex = computed(() => holdingsDates.value.indexOf(focusDate.value))
  const canShiftBackward = computed(() => focusDateIndex.value > 0)
  const canShiftForward = computed(
    () => focusDateIndex.value >= 0 && focusDateIndex.value < holdingsDates.value.length - 1,
  )

  const dailyTradeRows = computed<TableRow[]>(() => {
    const records = Array.isArray(trades.value?.execution_records) ? trades.value.execution_records : []
    if (!focusDate.value) return []
    const targetDate = normalizeDateKey(focusDate.value)
    return records.filter((record) => normalizeDateKey(record['日期']) === targetDate)
  })

  const dailyTradeSummary = computed(() => buildDailyTradeSummary(dailyTradeRows.value))

  const dailyTradeColumns = computed<TableColumn[]>(() => {
    const rawColumns = Array.isArray(trades.value?.execution_columns) ? trades.value.execution_columns : []
    if (rawColumns.length) return rawColumns.map((column) => ({ key: column, label: column }))
    const sample = dailyTradeRows.value[0]
    return sample ? Object.keys(sample).map((column) => ({ key: column, label: column })) : []
  })

  const dailyTradeCards = computed(() => {
    const summary = dailyTradeSummary.value
    return [
      { label: '当日记录', value: `${summary.recordCount} 条`, valueClass: '' },
      { label: '当日买入', value: `${summary.buyCount} 条`, valueClass: '' },
      { label: '当日卖出', value: `${summary.sellCount} 条`, valueClass: '' },
      {
        label: '当日风控/调仓',
        value: `${summary.riskCount} 条`,
        valueClass: summary.riskCount > 0 ? 'metric-down' : '',
      },
      {
        label: '当日净资金变动',
        value: formatSignedMoney(summary.netCashDelta),
        valueClass: metricTrendClass(summary.netCashDelta),
      },
      { label: '当日手续费+印花税', value: formatMoney(summary.totalCost), valueClass: '' },
    ]
  })

  const holdingsSummaryCards = computed<DetailMetricCell[]>(() => {
    if (holdingsDisplayMode.value === 'simple') {
      return [
        { label: '总资产', value: formatMoney(holdingsSummary.value?.asset), valueClass: '' },
        {
          label: '今日盈亏',
          value: formatSignedMoney(holdingsSummary.value?.daily_pnl),
          valueClass: metricTrendClass(holdingsSummary.value?.daily_pnl),
        },
        {
          label: '持仓盈亏',
          value: formatSignedMoney(holdingsSummary.value?.unrealized_pnl),
          valueClass: metricTrendClass(holdingsSummary.value?.unrealized_pnl),
        },
        { label: '今日交易', value: `${dailyTradeSummary.value.recordCount} 笔`, valueClass: '' },
      ]
    }
    return [
      { label: '当日净值', value: formatPlainNumber(holdingsSummary.value?.net_value, 4), valueClass: '' },
      { label: '总资产', value: formatMoney(holdingsSummary.value?.asset), valueClass: '' },
      { label: '现金', value: formatMoney(holdingsSummary.value?.cash), valueClass: '' },
      { label: '持仓市值', value: formatMoney(holdingsSummary.value?.position_value), valueClass: '' },
      {
        label: '累计盈亏',
        value: formatSignedMoney(holdingsSummary.value?.cum_pnl),
        valueClass: metricTrendClass(holdingsSummary.value?.cum_pnl),
      },
      {
        label: '当日盈亏',
        value: formatSignedMoney(holdingsSummary.value?.daily_pnl),
        valueClass: metricTrendClass(holdingsSummary.value?.daily_pnl),
      },
      {
        label: '已实现盈亏',
        value: formatSignedMoney(holdingsSummary.value?.realized_pnl),
        valueClass: metricTrendClass(holdingsSummary.value?.realized_pnl),
      },
      {
        label: '浮动盈亏',
        value: formatSignedMoney(holdingsSummary.value?.unrealized_pnl),
        valueClass: metricTrendClass(holdingsSummary.value?.unrealized_pnl),
      },
      {
        label: '当日收益率',
        value: formatPercent(holdingsSummary.value?.daily_return),
        valueClass: metricTrendClass(holdingsSummary.value?.daily_return),
      },
      { label: '持仓数量', value: formatInteger(holdingsSummary.value?.holding_count), valueClass: '' },
    ]
  })

  function shiftFocus(step: number) {
    const currentIndex = focusDateIndex.value
    if (currentIndex < 0) return
    const nextIndex = currentIndex + step
    if (nextIndex < 0 || nextIndex >= holdingsDates.value.length) return
    focusDate.value = holdingsDates.value[nextIndex]
  }

  function handleHoldingHistoryPanelToggle(isExpanded: boolean) {
    if (isExpanded) setDetailViewMode('advanced')
    if (isExpanded) void ensureFullDataForSection('holdings', getLoadToken())
    setPanelExpanded('holdingHistory', isExpanded)
  }

  function resetHoldingsHistoryFilters() {
    holdingsHistorySearchInput.value = ''
    holdingsHistorySearch.value = ''
    holdingsSlotFilter.value = 'all'
    holdingsDirectionFilter.value = 'all'
  }

  function holdingHistoryRowKey(row: TableRow, index: number): string {
    return `${row.date || ''}-${row.slot || ''}-${row.code || row.stock || index}`
  }

  function buildFocusedExportData(dateKey: string): Array<Record<string, string | number | null>> {
    const safeView = effectiveHoldingsView.value
    if (safeView === 'stock') {
      return (currentHoldingViewRows.value as StockAggregatedHoldingRow[]).map((row) => ({
        日期: dateKey,
        视图: holdingsCurrentViewLabel(safeView),
        股票代码: String(row.code || ''),
        股票名称: String(row.name || ''),
        涉及组合: String(row.slots_text || ''),
        收盘价: row.close ?? null,
        成本价: row.cost_price ?? null,
        有效股数: row.shares ?? null,
        原始股数: row.original_shares ?? null,
        股数说明: holdingSharesScaled({
          shares_scaled: row.shares_scaled,
          shares: row.shares,
          original_shares: row.original_shares,
        })
          ? '风控缩放'
          : '',
        成本市值: row.cost_value ?? null,
        持仓市值: row.holding_value ?? null,
        浮动盈亏: row.unrealized_pnl ?? null,
        浮动盈亏比: row.unrealized_pnl_pct ?? null,
        合计仓位: row.position_ratio ?? null,
      }))
    }
    if (safeView === 'slot') {
      return (currentHoldingViewRows.value as SlotAggregatedHoldingRow[]).map((row) => ({
        日期: dateKey,
        视图: holdingsCurrentViewLabel(safeView),
        槽位: String(row.slot || ''),
        持仓只数: row.stock_count ?? null,
        股票列表: buildSlotStockListText(row.stock_items, row.stocks_text),
        有效股数: row.shares ?? null,
        原始股数: row.original_shares ?? null,
        股数说明: holdingSharesScaled({
          shares_scaled: row.shares_scaled,
          shares: row.shares,
          original_shares: row.original_shares,
        })
          ? '风控缩放'
          : '',
        成本市值: row.cost_value ?? null,
        持仓市值: row.holding_value ?? null,
        浮动盈亏: row.unrealized_pnl ?? null,
        浮动盈亏比: row.unrealized_pnl_pct ?? null,
        净值: row.nv ?? null,
        合计仓位: row.position_ratio ?? null,
      }))
    }
    return (currentHoldingViewRows.value as DailyHoldingRow[]).map((row) => ({
      日期: dateKey,
      视图: holdingsCurrentViewLabel(safeView),
      槽位: String(row.slot || ''),
      股票代码: String(row.code || ''),
      股票名称: String(row.name || ''),
      方向: holdingDirectionLabel(row.dir),
      收盘价: row.close ?? null,
      成本价: row.cost_price ?? null,
      有效股数: row.shares ?? null,
      原始股数: row.original_shares ?? null,
      股数说明: holdingSharesScaled(row) ? '风控缩放' : '',
      成本市值: row.cost_value ?? null,
      持仓市值: row.holding_value ?? null,
      浮动盈亏: row.unrealized_pnl ?? null,
      浮动盈亏比: row.unrealized_pnl_pct ?? null,
      净值: row.nv ?? null,
      仓位: row.effective_position_ratio ?? row.utilization_rate ?? null,
    }))
  }

  async function exportFocusedHoldings(format: 'csv' | 'xls') {
    const dateKey = focusDate.value
    if (!dateKey) return
    const exportRows = buildFocusedExportData(dateKey)
    if (!exportRows.length) return
    const safeName = safeDownloadName(name())
    const filename = `${safeName}_holdings_${dateKey}_${effectiveHoldingsView.value}.${format}`
    if (format === 'xls') {
      const content = buildHoldingsExcelHtml(exportRows)
      downloadTextFile(filename, content, 'application/vnd.ms-excel;charset=utf-8')
    } else {
      const content = buildHoldingsCsv(exportRows)
      downloadTextFile(filename, content, 'text/csv;charset=utf-8;')
    }
  }

  return {
    focusDate,
    showcaseFocusDate,
    holdingsDisplayMode,
    holdingsCurrentView,
    holdingsHistorySearchInput,
    holdingsHistorySearch,
    holdingsSlotFilter,
    holdingsDirectionFilter,
    effectiveHoldings,
    isDynamicTargetWeight,
    holdingsDates,
    latestHoldingDate,
    effectiveHoldingsView,
    holdingsStatusText,
    holdingsSummary,
    dynamicPortfolioSnapshot,
    dynamicPortfolioCashCards,
    dynamicPortfolioReasons,
    dynamicPortfolioNote,
    dynamicPortfolioRows,
    dynamicPortfolioColumns: DYNAMIC_PORTFOLIO_COLUMNS,
    currentHoldingDisplayRows,
    currentHoldingColumns,
    holdingsViewOptions,
    showHoldingsViewToggle,
    showHoldingsSlotFilter,
    showHoldingsHistory,
    showHoldingsExport,
    canExportFocusedHoldings,
    holdingsCurrentNote,
    holdingsSlotOptions,
    holdingHistoryDisplayRows,
    holdingHistoryColumns: HOLDING_HISTORY_COLUMNS,
    holdingHistoryNote,
    holdingHistoryEmptyText,
    holdingHistoryPanelSummary,
    holdingsHeatmapSummary,
    flattenedHoldings,
    dailyTradeRows,
    dailyTradeColumns,
    dailyTradeCards,
    holdingsSummaryCards,
    overviewExecutionState,
    overviewExecutionFacts,
    overviewExposureRows,
    focusDateIndex,
    canShiftBackward,
    canShiftForward,
    shiftFocus,
    handleHoldingHistoryPanelToggle,
    resetHoldingsHistoryFilters,
    holdingHistoryRowKey,
    exportFocusedHoldings,
    normalizeHoldingsCurrentView,
  }
}
