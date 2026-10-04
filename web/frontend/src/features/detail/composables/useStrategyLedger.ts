import { computed, ref, type Ref } from 'vue'
import type { TableRow, TradesPayload, TradeSummaryPayload } from '../../../types/library'
import { normalizeDateKey } from '../detailFormatters'
import type { DetailMetricCell } from '../detailPageContext'

export const LEDGER_PAGE_SIZE = 25

export interface TableColumn {
  key: string
  label: string
  align?: 'left' | 'center' | 'right'
}

function filterLedgerRows(rows: TableRow[], queryValue: string): TableRow[] {
  const query = String(queryValue || '')
    .trim()
    .toLowerCase()
  if (!query) return rows
  return rows.filter((row) =>
    Object.values(row).some((value) =>
      String(value ?? '')
        .toLowerCase()
        .includes(query),
    ),
  )
}

function ledgerRowValue(row: TableRow, keys: string[]): unknown {
  for (const key of keys) {
    const value = row[key]
    if (value !== null && value !== undefined && String(value).trim()) return value
  }
  return null
}

function ledgerRowDate(row: TableRow): string {
  return normalizeDateKey(ledgerRowValue(row, ['日期', '成交日期', 'trade_date', 'date', 'timestamp', 'datetime']))
}

function ledgerRowDirection(row: TableRow): 'buy' | 'sell' | 'other' {
  const value = String(ledgerRowValue(row, ['方向', '成交方向', 'direction', 'side', 'action']) ?? '')
    .trim()
    .toLowerCase()
  if (value.includes('买') || value === 'buy') return 'buy'
  if (value.includes('卖') || value === 'sell') return 'sell'
  return 'other'
}

function ledgerPanelSummary(label: string, visible: number, total: number): string {
  return visible === total ? `${label}：${total} 条` : `${label}：${visible}/${total} 条`
}

function csvEscapeCell(value: unknown): string {
  const text = String(value ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

function buildTableCsv(rows: ReadonlyArray<Record<string, unknown>>, columnKeys?: string[]): string {
  if (!rows.length) return ''
  const columns = columnKeys?.length ? columnKeys : Object.keys(rows[0])
  return `\uFEFF${[
    columns.map(csvEscapeCell).join(','),
    ...rows.map((row) => columns.map((column) => csvEscapeCell(row[column])).join(',')),
  ].join('\r\n')}`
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

export function useStrategyLedger(options: {
  name: () => string
  trades: Ref<TradesPayload | null>
  tradeSummary: Ref<TradeSummaryPayload | null>
  fullTradesLoaded: Ref<boolean>
  getLoadToken: () => number
  ensureFullDataForSection: (sectionId: string, currentToken?: number) => Promise<void>
  setDetailViewMode: (mode: 'simple' | 'advanced') => void
  scrollToSubsection: (subsectionId: string, options?: any) => Promise<void>
}) {
  const {
    name,
    trades,
    tradeSummary,
    fullTradesLoaded,
    getLoadToken,
    ensureFullDataForSection,
    setDetailViewMode,
    scrollToSubsection,
  } = options

  const executionSearch = ref('')
  const orderSearch = ref('')

  const executionColumns = computed<TableColumn[]>(() => {
    const rawColumns = Array.isArray(trades.value?.execution_columns) ? trades.value.execution_columns : []
    if (rawColumns.length) return rawColumns.map((column) => ({ key: column, label: column }))
    const sample = Array.isArray(trades.value?.execution_records) ? trades.value?.execution_records?.[0] : null
    return sample ? Object.keys(sample).map((column) => ({ key: column, label: column })) : []
  })

  const executionRows = computed<TableRow[]>(() =>
    Array.isArray(trades.value?.execution_records) ? trades.value.execution_records : [],
  )

  const latestExecutionRows = computed<TableRow[]>(() =>
    executionRows.value
      .map((row, index) => ({ row, index, date: ledgerRowDate(row) }))
      .sort((left, right) => right.date.localeCompare(left.date) || right.index - left.index)
      .slice(0, 5)
      .map((item) => item.row),
  )

  const filteredExecutionRows = computed<TableRow[]>(() => filterLedgerRows(executionRows.value, executionSearch.value))
  const canExportExecutionCsv = computed(() => filteredExecutionRows.value.length > 0)

  const orderColumns = computed<TableColumn[]>(() => {
    const rawColumns = Array.isArray(trades.value?.order_columns) ? trades.value.order_columns : []
    if (rawColumns.length) return rawColumns.map((column) => ({ key: column, label: column }))
    const sample = Array.isArray(trades.value?.order_records) ? trades.value?.order_records?.[0] : null
    return sample ? Object.keys(sample).map((column) => ({ key: column, label: column })) : []
  })

  const orderRows = computed<TableRow[]>(() =>
    Array.isArray(trades.value?.order_records) ? trades.value.order_records : [],
  )
  const filteredOrderRows = computed<TableRow[]>(() => filterLedgerRows(orderRows.value, orderSearch.value))
  const canExportOrderCsv = computed(() => filteredOrderRows.value.length > 0)

  const totalExecutionCount = computed(() =>
    fullTradesLoaded.value
      ? executionRows.value.length
      : (tradeSummary.value?.summary.execution_record_count ?? executionRows.value.length),
  )

  const totalOrderCount = computed(() =>
    fullTradesLoaded.value
      ? orderRows.value.length
      : (tradeSummary.value?.summary.order_record_count ?? orderRows.value.length),
  )

  const ledgerDateRangeText = computed(() => {
    if (!fullTradesLoaded.value) {
      const range = tradeSummary.value?.summary.execution_date_range
      if (range?.first && range.last) {
        return range.first === range.last ? `成交日期 ${range.first}` : `成交区间 ${range.first} 至 ${range.last}`
      }
    }
    const dates = executionRows.value
      .map(ledgerRowDate)
      .filter((value): value is string => Boolean(value))
      .sort()
    if (!dates.length) return '暂无可用成交日期'
    return dates[0] === dates[dates.length - 1]
      ? `成交日期 ${dates[0]}`
      : `成交区间 ${dates[0]} 至 ${dates[dates.length - 1]}`
  })

  const ledgerSummaryCards = computed<DetailMetricCell[]>(() => {
    const directions = executionRows.value.map(ledgerRowDirection)
    const previewBuyCount = directions.filter((value) => value === 'buy').length
    const previewSellCount = directions.filter((value) => value === 'sell').length
    const buyCount = fullTradesLoaded.value ? previewBuyCount : null
    const sellCount = fullTradesLoaded.value ? previewSellCount : null
    return [
      { label: '全周期逐笔成交', value: `${totalExecutionCount.value} 条` },
      { label: '全周期买入', value: buyCount == null ? '完整数据后统计' : `${buyCount} 条` },
      { label: '全周期卖出', value: sellCount == null ? '完整数据后统计' : `${sellCount} 条` },
      { label: '全周期订单', value: `${totalOrderCount.value} 条` },
    ]
  })

  const executionPanelSummary = computed(() =>
    ledgerPanelSummary('逐笔成交', filteredExecutionRows.value.length, totalExecutionCount.value),
  )
  const executionPreviewSummary = computed(() =>
    totalExecutionCount.value
      ? `最近 ${latestExecutionRows.value.length} 条 · 共 ${totalExecutionCount.value} 条成交${fullTradesLoaded.value ? '' : ' · 摘要预览'}`
      : '暂无逐笔成交记录',
  )
  const orderPanelSummary = computed(() =>
    ledgerPanelSummary('订单流水', filteredOrderRows.value.length, totalOrderCount.value),
  )

  async function openAllExecutionRecords() {
    setDetailViewMode('advanced')
    executionSearch.value = ''
    void ensureFullDataForSection('details', getLoadToken())
    await scrollToSubsection('details/executions', { focus: false, intent: 'explicit' })
  }

  async function exportExecutionRecordsCsv() {
    if (!filteredExecutionRows.value.length) return
    const content = buildTableCsv(
      filteredExecutionRows.value,
      executionColumns.value.map((c) => c.key),
    )
    downloadTextFile(`${safeDownloadName(name())}_executions.csv`, content, 'text/csv;charset=utf-8;')
  }

  async function exportOrderRecordsCsv() {
    if (!filteredOrderRows.value.length) return
    const content = buildTableCsv(
      filteredOrderRows.value,
      orderColumns.value.map((c) => c.key),
    )
    downloadTextFile(`${safeDownloadName(name())}_orders.csv`, content, 'text/csv;charset=utf-8;')
  }

  return {
    executionSearch,
    orderSearch,
    ledgerPageSize: LEDGER_PAGE_SIZE,
    executionColumns,
    executionRows,
    latestExecutionRows,
    filteredExecutionRows,
    canExportExecutionCsv,
    orderColumns,
    orderRows,
    filteredOrderRows,
    canExportOrderCsv,
    totalExecutionCount,
    totalOrderCount,
    ledgerDateRangeText,
    ledgerSummaryCards,
    executionPanelSummary,
    executionPreviewSummary,
    orderPanelSummary,
    openAllExecutionRecords,
    exportExecutionRecordsCsv,
    exportOrderRecordsCsv,
  }
}
