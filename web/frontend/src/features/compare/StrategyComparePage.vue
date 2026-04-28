<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { fetchLibraryCatalog, fetchLibraryNetValue } from '../../api/library'
import { buildLegacyCompareUrl, hasSeparateLegacyOrigin } from '../../utils/legacy'
import type { LibraryCatalogResponse, NetValuePayload, StrategyLibraryItem } from '../../types/library'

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

const props = defineProps<{
  names: string[]
}>()

const loading = ref(true)
const error = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const curves = ref<CompareCurves | null>(null)
const correlationData = ref<{ strategies: StrategyData[]; dates: string[] } | null>(null)
const heatmapStrategies = ref<CompareHeatmapStrategy[]>([])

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
  return normalizeNames(props.names)
    .map(name => byName.get(name) || ({ name, title: name } as StrategyLibraryItem))
})
const showLegacyCompareLink = computed(() => hasSeparateLegacyOrigin())
const legacyCompareUrl = computed(() => buildLegacyCompareUrl(props.names))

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

  if (normalized.length < 2) {
    error.value = '请至少选择 2 个策略后再进入对比页。'
    loading.value = false
    return
  }

  try {
    const [catalogPayload, payloadResults] = await Promise.all([
      fetchLibraryCatalog(),
      Promise.allSettled(normalized.map(name => fetchLibraryNetValue(name))),
    ])
    if (currentToken !== loadToken) return
    const payloads = payloadResults.map(result => result.status === 'fulfilled' ? result.value : null)
    catalog.value = catalogPayload
    curves.value = buildCompareCurves(normalized, catalogPayload.items, payloads)
    correlationData.value = buildCorrelationData(normalized, payloads)
    heatmapStrategies.value = buildCompareHeatmapStrategies(normalized, catalogPayload.items, payloads)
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
