import { computed, type ComputedRef, type Ref } from 'vue'
import type { LibraryAnalysisResponse, TableRow, TradesPayload, TradeSummaryPayload } from '../../../types/library'
import { formatInteger, formatPercent, formatPlainNumber, isRecord, readNumber, readString } from '../detailFormatters'
import type { CurveMetricSnapshot } from '../detailMetrics'
import type {
  DetailMetricCell,
  DetailSignalCard,
  DetailSignalItem,
  DetailSignalSummary,
  InvestorConditionGroup,
  InvestorConditionItem,
  InvestorConditionSection,
  InvestorIndicator,
} from '../detailPageContext'

function readInvestorExplanationItem(value: unknown): InvestorConditionItem | null {
  if (!isRecord(value)) return null
  const description = readString(value.description)
  if (!description) return null
  const title = readString(value.title)
  const example = readString(value.example)
  return { description, title: title || undefined, example: example || undefined }
}

function readInvestorExplanationGroups(value: unknown): InvestorConditionGroup[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((rawGroup) => {
    if (!isRecord(rawGroup)) return []
    const title = readString(rawGroup.title)
    const items = Array.isArray(rawGroup.items)
      ? rawGroup.items.map(readInvestorExplanationItem).filter((item): item is InvestorConditionItem => item != null)
      : []
    if (!title || !items.length) return []
    const logic = readString(rawGroup.logic)
    return [{ title, items, logic: logic || undefined }]
  })
}

function readInvestorExplanation(value: unknown): InvestorConditionSection[] | null {
  if (!isRecord(value)) return null
  const buy = isRecord(value.buy) ? value.buy : {}
  const sell = isRecord(value.sell) ? value.sell : {}
  const buyGroups = readInvestorExplanationGroups(buy.groups)
  const sellGroups = readInvestorExplanationGroups(sell.groups)
  if (!buyGroups.length || !sellGroups.length) return null
  return [
    {
      key: 'buy',
      label: '什么情况下买入',
      summary: readString(buy.summary) || '策略描述未提供买入摘要。',
      groups: buyGroups,
    },
    {
      key: 'sell',
      label: '什么情况下卖出',
      summary: readString(sell.summary) || '策略描述未提供卖出摘要。',
      groups: sellGroups,
    },
  ]
}

function readDescriptionList(value: unknown): string[] {
  if (typeof value === 'string') {
    const text = value.trim()
    return text ? [text] : []
  }
  if (!Array.isArray(value)) return []
  return value.map((item) => String(item || '').trim()).filter(Boolean)
}

function readInvestorIndicators(value: unknown): InvestorIndicator[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((item) => {
    if (!isRecord(item)) return []
    const name = readString(item.name)
    if (!name) return []
    return [
      {
        name,
        purpose: readString(item.purpose) || undefined,
        formula: readDescriptionList(item.formula),
        variables: readDescriptionList(item.variables),
        parameters: readDescriptionList(item.parameters),
        usage: readDescriptionList(item.usage),
        notes: readDescriptionList(item.notes),
      },
    ]
  })
}

function signalDateKey(value: unknown): string {
  const text = String(value || '').trim()
  if (!text || text === '-' || text.toLowerCase() === 'nan' || text.toLowerCase() === 'none') {
    return ''
  }
  const digits = text.replace(/\D/g, '')
  if (digits.length >= 8) {
    return digits.slice(0, 8)
  }
  return text
}

function dateText(value: string): string {
  return /^\d{8}$/.test(value) ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}` : value
}

function collectLatestSignal(
  records: TableRow[],
  dateColumn: string,
  codeColumn: string,
  nameColumn: string | null,
): DetailSignalSummary {
  let latestKey = ''
  for (const row of records) {
    const dateKey = signalDateKey(row?.[dateColumn])
    if (dateKey && dateKey > latestKey) {
      latestKey = dateKey
    }
  }

  if (!latestKey) {
    return {
      date: '',
      items: [],
    }
  }

  const itemsByCode = new Map<string, DetailSignalItem>()
  for (const row of records) {
    if (signalDateKey(row?.[dateColumn]) !== latestKey) continue
    const code = String(row?.[codeColumn] || '').trim()
    if (!code) continue
    const name = nameColumn ? String(row?.[nameColumn] || '').trim() : ''
    itemsByCode.set(code, { code, name })
  }

  return {
    date: dateText(latestKey),
    items: Array.from(itemsByCode.values()).sort((left, right) => left.code.localeCompare(right.code, 'zh-CN')),
  }
}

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

function csvEscapeCell(value: unknown): string {
  const text = String(value ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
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

export function useStrategyRulesAndSignals(options: {
  name: () => string
  strategyDescriptionManifest: ComputedRef<Record<string, unknown> | null>
  analysis: Ref<LibraryAnalysisResponse | null>
  tradeSummary: Ref<TradeSummaryPayload | null>
  trades: Ref<TradesPayload | null>
  fullCurveMetrics: ComputedRef<CurveMetricSnapshot>
  totalTrades: ComputedRef<number | null>
  avgHoldingDays: ComputedRef<number | null>
}) {
  const {
    name,
    strategyDescriptionManifest,
    analysis,
    tradeSummary,
    trades,
    fullCurveMetrics,
    totalTrades,
    avgHoldingDays,
  } = options

  const investorConditionSections = computed<InvestorConditionSection[]>(() => {
    const description = strategyDescriptionManifest.value
    return readInvestorExplanation(description?.investor_explanation) || []
  })

  const investorIndicators = computed<InvestorIndicator[]>(() => {
    const description = strategyDescriptionManifest.value
    return readInvestorIndicators(description?.indicators)
  })

  const researchScore = computed(() => analysis.value?.score ?? null)

  const researchScoreClass = computed(() => {
    const score = readNumber(researchScore.value?.value)
    if (score == null) return ''
    if (score >= 65) return 'metric-up'
    if (score < 50) return 'metric-down'
    return ''
  })

  const researchFactCards = computed<DetailMetricCell[]>(() => {
    const quality = analysis.value?.sample_quality ?? {}
    const profile = analysis.value?.return_profile ?? {}
    return [
      { label: '持仓覆盖率', value: formatPercent(quality.holding_coverage) },
      { label: '正收益交易日', value: formatPercent(profile.positive_day_ratio) },
      { label: '交易次数', value: formatInteger(totalTrades.value) },
      { label: '平均持仓', value: `${formatPlainNumber(avgHoldingDays.value, 2)} 天` },
    ]
  })

  const researchDiagnostics = computed(() => analysis.value?.diagnostics ?? [])
  const researchWarnings = computed(() => analysis.value?.sample_quality?.warnings ?? [])

  const displayResearchDiagnostics = computed(() => {
    const rows = [...researchDiagnostics.value]
    const hasVolatilityWarning = rows.some(
      (item) => item.code === 'high_volatility' || String(item.label || '').includes('波动'),
    )
    const annualizedVolatility = fullCurveMetrics.value.ann_volatility
    if (!hasVolatilityWarning && annualizedVolatility != null && annualizedVolatility >= 0.45) {
      rows.push({
        code: 'derived_high_volatility',
        label: '年化波动率偏高',
        detail: `全周期年化波动率为 ${formatPercent(annualizedVolatility)}。`,
        severity: 'warning',
      })
    }
    return rows
  })

  const latestSignalData = computed(() => {
    const summarySignals = tradeSummary.value?.latest_signals
    if (summarySignals) {
      const normalizeSignal = (signal: typeof summarySignals.buy): DetailSignalSummary => ({
        date: String(signal?.date || ''),
        items: Array.isArray(signal?.items)
          ? signal.items
              .map((item) => ({
                code: String(item?.code || '').trim(),
                name: String(item?.name || '').trim(),
              }))
              .filter((item) => item.code)
          : [],
      })
      return {
        missingCode: Boolean(summarySignals.missing_code),
        buy: normalizeSignal(summarySignals.buy),
        sell: normalizeSignal(summarySignals.sell),
      }
    }

    const records = Array.isArray(trades.value?.records) ? trades.value.records : []
    const emptySignal: DetailSignalSummary = {
      date: '',
      items: [],
    }
    if (!records.length) {
      return {
        missingCode: false,
        buy: emptySignal,
        sell: emptySignal,
      }
    }

    const columns = resolveTradeColumns(records, Array.isArray(trades.value?.columns) ? trades.value.columns : [])
    if (!columns.code) {
      return {
        missingCode: true,
        buy: emptySignal,
        sell: emptySignal,
      }
    }

    return {
      missingCode: false,
      buy: columns.buyDate ? collectLatestSignal(records, columns.buyDate, columns.code, columns.name) : emptySignal,
      sell: columns.sellDate ? collectLatestSignal(records, columns.sellDate, columns.code, columns.name) : emptySignal,
    }
  })

  const latestSignalCards = computed<DetailSignalCard[]>(() => [
    {
      label: '最近买入信号',
      kind: 'buy' as const,
      emptyText: '暂无最近买入信号。',
      signal: latestSignalData.value.buy,
    },
    {
      label: '最近卖出信号',
      kind: 'sell' as const,
      emptyText: '暂无最近卖出信号。',
      signal: latestSignalData.value.sell,
    },
  ])

  function formatSignalItem(item: DetailSignalItem): string {
    return item.name ? `${item.code} ${item.name}` : item.code
  }

  function exportConditionCsv(kind: 'buy' | 'sell') {
    const targetSection = investorConditionSections.value.find((section) => section.key === kind)
    if (!targetSection || !targetSection.groups.length) return
    const exportRows: Array<Record<string, string>> = []
    for (const group of targetSection.groups) {
      for (const item of group.items) {
        exportRows.push({
          类别: targetSection.label,
          条件分组: group.title,
          分组逻辑: group.logic || '',
          条件名称: item.title || '',
          规则描述: item.description,
          示例: item.example || '',
        })
      }
    }
    if (!exportRows.length) return
    const columns = ['类别', '条件分组', '分组逻辑', '条件名称', '规则描述', '示例']
    const content = `\uFEFF${[
      columns.map(csvEscapeCell).join(','),
      ...exportRows.map((row) => columns.map((column) => csvEscapeCell(row[column])).join(',')),
    ].join('\r\n')}`
    downloadTextFile(`${safeDownloadName(name())}_${kind}_conditions.csv`, content, 'text/csv;charset=utf-8;')
  }

  return {
    investorConditionSections,
    investorIndicators,
    researchScore,
    researchScoreClass,
    researchFactCards,
    displayResearchDiagnostics,
    researchWarnings,
    latestSignalData,
    latestSignalCards,
    formatSignalItem,
    exportConditionCsv,
  }
}
