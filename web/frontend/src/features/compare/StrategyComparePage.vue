<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { fetchEnhancedCompare, fetchLibraryCatalog, fetchLibraryNetValue } from '../../api/library'
import { buildLegacyCompareUrl, hasSeparateLegacyOrigin } from '../../utils/legacy'
import DataTable from '../../components/DataTable.vue'
import type { EnhancedCompareResponse, LibraryCatalogResponse, NetValuePayload, StrategyLibraryItem, TableRow } from '../../types/library'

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
}>()

const loading = ref(true)
const error = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const curves = ref<CompareCurves | null>(null)
const correlationData = ref<{ strategies: StrategyData[]; dates: string[] } | null>(null)
const heatmapStrategies = ref<CompareHeatmapStrategy[]>([])
const enhancedCompare = ref<EnhancedCompareResponse | null>(null)
const comparedNames = ref<string[]>([])

let loadToken = 0

watch(
  () => props.names.join(','),
  () => {
    void loadPage()
  },
  { immediate: true },
)

const selectedEntries = computed<StrategyLibraryItem[]>(() => {
  const byName = new Map((catalog.value?.items ?? []).map(item => [item.name, item]))
  return comparedNames.value
    .map(name => byName.get(name))
    .filter((item): item is StrategyLibraryItem => Boolean(item))
})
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
const showLegacyCompareLink = computed(() => hasSeparateLegacyOrigin())
const legacyCompareUrl = computed(() => buildLegacyCompareUrl(comparedNames.value))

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
  loadToken += 1
  const currentToken = loadToken
  const normalized = normalizeNames(props.names)
  loading.value = true
  error.value = ''
  curves.value = null
  correlationData.value = null
  heatmapStrategies.value = []
  enhancedCompare.value = null
  comparedNames.value = []

  if (normalized.length < 2) {
    error.value = '请至少选择 2 个策略后再进入对比页。'
    loading.value = false
    return
  }
  if (normalized.length > 4) {
    error.value = '最多同时对比 4 个策略。'
    loading.value = false
    return
  }

  try {
    const catalogPayload = await fetchLibraryCatalog()
    if (currentToken !== loadToken) return
    catalog.value = catalogPayload
    const knownNames = new Set(catalogPayload.items.map(item => item.name))
    const validNames = normalized.filter(name => knownNames.has(name))
    const unknownNames = normalized.filter(name => !knownNames.has(name))
    if (validNames.length < 2) {
      const suffix = unknownNames.length ? ` 未找到：${unknownNames.join('、')}。` : ''
      error.value = `至少需要 2 个存在的策略才能对比。${suffix}`
      return
    }

    const payloadResults = await Promise.allSettled(validNames.map(name => fetchLibraryNetValue(name)))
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

    const activeNames = successful.map(item => item.name)
    const payloads = successful.map(item => item.payload)
    comparedNames.value = activeNames
    curves.value = buildCompareCurves(activeNames, catalogPayload.items, payloads)
    correlationData.value = buildCorrelationData(activeNames, payloads)
    heatmapStrategies.value = buildCompareHeatmapStrategies(activeNames, catalogPayload.items, payloads)
    const enhancedResult = await fetchEnhancedCompare(activeNames).catch(() => null)
    if (currentToken !== loadToken) return
    enhancedCompare.value = enhancedResult
    if (!curves.value.dates.length) {
      error.value = '所选策略暂无可对比的净值数据，请先完成回测或刷新缓存。'
    }
  } catch (err) {
    if (currentToken !== loadToken) return
    error.value = err instanceof Error ? err.message : 'compare_load_failed'
  } finally {
    if (currentToken === loadToken) {
      loading.value = false
    }
  }
}

function hasUsableNetValue(payload: NetValuePayload): boolean {
  const dates = Array.isArray(payload?.dates) ? payload.dates : []
  const values = Array.isArray(payload?.net_value) ? payload.net_value : []
  if (dates.length < 2 || dates.length !== values.length) return false
  return values.every(value => Number.isFinite(Number(value)))
}

function buildCompareCurves(names: string[], items: StrategyLibraryItem[], payloads: Array<NetValuePayload | null>): CompareCurves {
  const byName = new Map(items.map(item => [item.name, item]))
  const allDates = new Set<string>()
  for (const payload of payloads) {
    for (const date of Array.isArray(payload?.dates) ? payload.dates : []) {
      allDates.add(String(date))
    }
  }
  const dates = Array.from(allDates).sort((left, right) => left.localeCompare(right))
  const palette = ['#2563eb', '#0f766e', '#c2410c', '#7c3aed']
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
    netSeries.push({
      name: title,
      color,
      data: dates.map(date => netMap.has(date) ? (netMap.get(date) ?? null) : null),
    })
    excessSeries.push({
      name: title,
      color,
      data: dates.map(date => excessMap.has(date) ? (excessMap.get(date) ?? null) : null),
    })
  })

  return {
    dates,
    netSeries,
    excessSeries,
    benchmarkLabel: Array.from(benchmarkLabels).join(' / ') || '创业板指 399006.SZ',
  }
}

function buildCorrelationData(names: string[], payloads: Array<NetValuePayload | null>): { strategies: StrategyData[]; dates: string[] } {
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
    ? Array.from(valueMaps[0].keys()).filter(date => valueMaps.every(netMap => netMap.has(date)))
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
): CompareHeatmapStrategy[] {
  const byName = new Map(items.map(item => [item.name, item]))
  return names.map((name, index) => {
    const entry = byName.get(name)
    return {
      name,
      title: entry?.title || name,
      data: payloads[index] || null,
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
  <section class="detail-layout">
    <div class="detail-page-nav">
      <a class="secondary-btn" href="/">返回策略列表</a>
    </div>

    <section v-if="loading" class="panel">
      <div class="loading-state detail-page-feedback">正在加载对比数据...</div>
    </section>

    <section v-else-if="error" class="panel">
      <div class="error-state detail-page-feedback">{{ error }}</div>
    </section>

    <template v-else>
      <section class="page-head compare-page-head">
        <div class="page-head-main">
          <p class="eyebrow">Strategy Compare</p>
          <h1>净值与超额对比</h1>
          <p class="intro">同一页面查看多个策略的净值曲线、超额曲线、收益热力图、相关性分析与核心绩效指标。</p>
        </div>
        <div class="page-side compare-head-side">
          <div class="page-count">已选 {{ selectedEntries.length }} 个策略</div>
          <div class="compare-chip-list">
            <span
              v-for="item in selectedEntries"
              :key="item.name"
              class="compare-chip"
            >
              {{ item.title || item.name }}
            </span>
          </div>
          <a
            v-if="showLegacyCompareLink"
            class="secondary-btn"
            :href="legacyCompareUrl"
            target="_blank"
            rel="noreferrer"
          >
            打开旧版对比页
          </a>
        </div>
      </section>

      <div class="compare-summary-grid">
        <article
          v-for="item in selectedEntries"
          :key="item.name"
          class="compare-summary-card"
        >
          <h3 class="compare-summary-title">{{ item.title || item.name }}</h3>
          <p class="compare-summary-note">{{ item.name }}</p>
          <div class="compare-summary-metrics">
            <div>
              <span class="metric-label">累计收益</span>
              <span class="compare-summary-value" :class="{ 'metric-up': (item.cum_return ?? 0) >= 0, 'metric-down': (item.cum_return ?? 0) < 0 }">
                {{ formatPercent(item.cum_return) }}
              </span>
            </div>
            <div>
              <span class="metric-label">最大回撤</span>
              <span class="compare-summary-value">{{ formatDrawdown(item.max_drawdown) }}</span>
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

      <section class="panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title">增强对比评分</h2>
            <p class="panel-note">统一按收益、回撤、稳定性、交易质量、样本质量与市场状态稳健性排序。</p>
          </div>
        </header>
        <DataTable
          :columns="ENHANCED_COMPARE_COLUMNS"
          :rows="enhancedCompareRows"
          empty-text="暂无增强对比数据。"
          compact
        />
      </section>

      <CompareChartsPanel :curves="curves" />
      <CompareReturnHeatmapPanel :strategies="heatmapStrategies" />

      <CorrelationMatrixPanel
        v-if="correlationData"
        :strategies="correlationData.strategies"
        :dates="correlationData.dates"
      />
    </template>
  </section>
</template>
