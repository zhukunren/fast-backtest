<script setup lang="ts">
import { AlertTriangle, ArrowLeft, ChevronDown, GitCompareArrows, Search } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchFactorCatalog, fetchFactorCompare } from '../../api/factors'
import type { FactorCatalogItem, FactorCompareResponse, FactorDecayMetric } from '../../types/factors'
import { safeWorkspaceReturnTarget } from '../../app/researchRoutes'
import FactorComparisonChart from './components/FactorComparisonChart.vue'
import FactorStatusBadge from './components/FactorStatusBadge.vue'
import { FACTOR_SERIES_COLORS, factorMetric as metric } from './factorPresentation'
import { FACTOR_COMPARE_SELECTION_KEY } from './useFactorSelection'

const props = defineProps<{ names: string[]; returnTo?: string | null }>()
const payload = ref<FactorCompareResponse | null>(null)
const loading = ref(true)
const error = ref('')
const catalog = ref<FactorCatalogItem[]>([])
const catalogLoading = ref(true)
const catalogError = ref('')
const selectorOpen = ref(false)
const selectedNames = ref<string[]>([])
const selectorSearch = ref('')
const selectorInput = ref<HTMLInputElement | null>(null)
const selectorButton = ref<HTMLButtonElement | null>(null)
const selectedHorizon = ref<number | null>(null)
let requestVersion = 0
let catalogController: AbortController | null = null
const validNames = computed(() => [...new Set(props.names.map((name) => name.trim()).filter(Boolean))].slice(0, 4))
const returnHref = computed(() => safeWorkspaceReturnTarget(props.returnTo || null, 'factors') || '/factors')
const detailReturnTo = computed(() => encodeURIComponent(`${window.location.pathname}${window.location.search}`))
const compareHref = computed(
  () =>
    `/factors/compare?names=${encodeURIComponent(selectedNames.value.join(','))}&returnTo=${encodeURIComponent(returnHref.value)}`,
)
const selectorItems = computed(() =>
  catalog.value.filter((item) =>
    `${item.name} ${item.title}`.toLocaleLowerCase().includes(selectorSearch.value.trim().toLocaleLowerCase()),
  ),
)
const compareHorizons = computed(() =>
  [
    ...new Set(
      (payload.value?.items || []).flatMap((item) => [
        ...(typeof item.objective_horizon === 'number' ? [item.objective_horizon] : []),
        ...(payload.value?.daily_ic?.[item.name]?.records.map((record) => record.horizon) || []),
      ]),
    ),
  ].sort((a, b) => a - b),
)
const compareSeries = computed(() =>
  (payload.value?.items || []).map((item) => ({
    name: item.name,
    title: item.title,
    records: payload.value?.daily_ic?.[item.name]?.records || [],
  })),
)
const decayHorizons = computed(() =>
  [...new Set((payload.value?.items || []).flatMap((item) => decayRows(item.name).map((row) => row.horizon)))].sort(
    (a, b) => a - b,
  ),
)
const decayAbsolute = computed(() =>
  Math.max(
    0.05,
    ...(payload.value?.items || []).flatMap((item) =>
      decayRows(item.name).map((row) =>
        typeof row.mean_rank_ic === 'number' && Number.isFinite(row.mean_rank_ic) ? Math.abs(row.mean_rank_ic) : 0,
      ),
    ),
  ),
)

function decayRows(name: string): FactorDecayMetric[] {
  const decay = payload.value?.horizon_decay[name]
  const rows: FactorDecayMetric[] = decay?.horizons?.length ? decay.horizons : decay?.metrics || []
  return [...rows].sort((left, right) => left.horizon - right.horizon)
}
function decayRow(name: string, horizon: number) {
  return decayRows(name).find((row) => row.horizon === horizon)
}
function heatColor(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'var(--ui-surface-subtle)'
  const amount = Math.round((Math.abs(value) / decayAbsolute.value) * 34)
  return `color-mix(in srgb, ${value < 0 ? '#96556e' : '#1769db'} ${amount}%, var(--ui-surface))`
}
function toggleSelection(name: string) {
  if (selectedNames.value.includes(name)) selectedNames.value = selectedNames.value.filter((item) => item !== name)
  else if (selectedNames.value.length < 4) selectedNames.value = [...selectedNames.value, name]
}
async function toggleSelector() {
  selectorOpen.value = !selectorOpen.value
  await nextTick()
  if (selectorOpen.value) selectorInput.value?.focus()
  else selectorButton.value?.focus()
}
function persistSelection() {
  if (selectedNames.value.length < 2 || selectedNames.value.length > 4) return
  window.sessionStorage.setItem(FACTOR_COMPARE_SELECTION_KEY, JSON.stringify(selectedNames.value))
}
async function loadCatalog() {
  catalogController?.abort()
  catalogController = new AbortController()
  catalogLoading.value = true
  catalogError.value = ''
  try {
    const response = await fetchFactorCatalog(catalogController.signal)
    catalog.value = response.items
    selectedNames.value = validNames.value.filter((name) => catalog.value.some((item) => item.name === name))
  } catch (cause) {
    if ((cause as Error).name !== 'AbortError')
      catalogError.value = cause instanceof Error ? cause.message : '可选因子加载失败'
  } finally {
    catalogLoading.value = false
  }
}
async function load() {
  const request = ++requestVersion
  loading.value = true
  error.value = ''
  payload.value = null
  selectedHorizon.value = null
  selectedNames.value = [...validNames.value]
  if (validNames.value.length < 2) {
    loading.value = false
    return
  }
  try {
    const response = await fetchFactorCompare(validNames.value)
    if (request === requestVersion) {
      payload.value = response
      const objective = response.items[0]?.objective_horizon
      selectedHorizon.value = typeof objective === 'number' ? objective : (compareHorizons.value[0] ?? null)
    }
  } catch (cause) {
    if (request === requestVersion) error.value = cause instanceof Error ? cause.message : '因子对比加载失败'
  } finally {
    if (request === requestVersion) loading.value = false
  }
}
watch(
  () => validNames.value.join('\0'),
  () => void load(),
  { immediate: true },
)
onMounted(() => void loadCatalog())
onBeforeUnmount(() => {
  ++requestVersion
  catalogController?.abort()
})
</script>

<template>
  <section class="factor-page factor-compare-page" aria-labelledby="factor-compare-title">
    <header class="factor-page-header">
      <div class="factor-heading-with-back">
        <a class="factor-icon-button" :href="returnHref" title="返回因子库" aria-label="返回因子库"
          ><ArrowLeft :size="18"
        /></a>
        <div>
          <p class="factor-kicker">FACTOR COMPARISON</p>
          <h1 id="factor-compare-title">因子对比</h1>
          <p class="factor-page-summary">
            {{ validNames.length ? validNames.join(' · ') : '选择因子，在统一研究窗口与周期下比较证据' }}
          </p>
        </div>
      </div>
      <button
        ref="selectorButton"
        type="button"
        class="factor-command"
        :aria-expanded="selectorOpen"
        aria-controls="factor-compare-selector"
        @click="toggleSelector"
      >
        <GitCompareArrows :size="16" />{{ validNames.length >= 2 ? '调整因子' : '选择因子' }}<ChevronDown :size="14" />
      </button>
    </header>

    <section v-if="selectorOpen" id="factor-compare-selector" class="factor-compare-selector" aria-label="选择对比因子">
      <div class="factor-section-heading">
        <div>
          <h2>选择 2 至 4 个因子</h2>
          <p>
            已选 {{ selectedNames.length }} / 4 ·
            {{ catalogLoading ? '正在加载目录' : `目录可选 ${catalog.length} 个` }}
          </p>
        </div>
        <label class="factor-search"
          ><Search :size="15" aria-hidden="true" /><input
            ref="selectorInput"
            v-model="selectorSearch"
            type="search"
            aria-label="搜索对比因子"
            placeholder="搜索名称或标题"
        /></label>
      </div>
      <div v-if="catalogError" class="factor-inline-error" role="alert">
        {{ catalogError }}<button type="button" class="factor-text-button" @click="loadCatalog">重试</button>
      </div>
      <div v-if="catalogLoading" class="factor-state is-inline" aria-busy="true">正在加载可选因子...</div>
      <template v-else>
        <p v-if="catalog.length < 2 && !catalogError" class="factor-selector-note">
          当前目录仅有 {{ catalog.length }} 个因子，至少需要 2 个才能对比。可先进入因子详情阅读已有研究结果。
        </p>
        <div class="factor-selector-grid">
          <label v-for="item in selectorItems" :key="item.name" class="factor-selector-option"
            ><input
              type="checkbox"
              :checked="selectedNames.includes(item.name)"
              :disabled="!selectedNames.includes(item.name) && selectedNames.length >= 4"
              :aria-label="`对比选择 ${item.title}`"
              @change="toggleSelection(item.name)"
            /><span
              ><strong>{{ item.title }}</strong
              ><small>{{ item.name }}</small
              ><FactorStatusBadge :classification="item.classification" :status="item.status" /></span
            ><a :href="`/factors/${encodeURIComponent(item.name)}?returnTo=${detailReturnTo}`">详情</a></label
          >
        </div>
        <p v-if="catalog.length && !selectorItems.length" class="factor-selector-note">没有符合搜索条件的因子</p>
        <div class="factor-selector-actions">
          <span>仅研究合同一致的结果展示对比图。</span
          ><a
            class="factor-command"
            :class="{ 'is-disabled': selectedNames.length < 2 }"
            :aria-disabled="selectedNames.length < 2"
            :href="selectedNames.length >= 2 ? compareHref : undefined"
            @click="persistSelection"
            >开始对比</a
          >
        </div>
      </template>
    </section>

    <div v-if="validNames.length < 2" class="factor-state factor-compare-empty">
      <GitCompareArrows :size="30" aria-hidden="true" /><strong>选择因子后开始对比</strong>
      <p>需要 2 至 4 个因子。{{ catalogLoading ? '正在读取可选数量...' : `当前目录可选 ${catalog.length} 个。` }}</p>
      <button v-if="!selectorOpen" type="button" class="factor-command" @click="toggleSelector">选择因子</button
      ><a class="factor-text-link" :href="returnHref">浏览因子库</a>
    </div>
    <div v-else-if="loading" class="factor-state" aria-busy="true">正在校验研究合同...</div>
    <div v-else-if="error" class="factor-state is-error" role="alert">
      <strong>对比结果暂不可用</strong><span>{{ error }}</span
      ><button type="button" class="factor-command" @click="load">重新加载</button>
    </div>
    <template v-else-if="payload">
      <section class="factor-compare-context" aria-label="因子对比上下文">
        <div>
          <span>已选因子</span><strong>{{ payload.items.length }} 个</strong>
        </div>
        <div>
          <span>研究合同</span
          ><strong :class="payload.comparable ? 'is-positive' : 'is-warning'">{{
            payload.comparable ? '可比' : '不可比'
          }}</strong>
        </div>
        <div>
          <span>共同图表周期</span><strong>{{ selectedHorizon === null ? '未生成' : `${selectedHorizon} 日` }}</strong>
        </div>
      </section>
      <div v-if="!payload.comparable" class="factor-comparability-alert" role="alert">
        <AlertTriangle :size="18" aria-hidden="true" />
        <div>
          <strong>研究合同不可比</strong>
          <p>数据范围、评价配置或研究周期不一致，请调整选择后比较。</p>
          <details class="factor-diagnostics">
            <summary>查看不一致字段</summary>
            <p>{{ payload.diagnostics.flatMap((item) => item.fields || []).join('、') }}</p>
          </details>
        </div>
      </div>
      <template v-if="payload.comparable">
        <section class="factor-detail-section factor-compare-chart-section">
          <div class="factor-section-heading">
            <div>
              <h2>每日 RankIC 对比</h2>
              <p>共享日期轴、数值刻度和因子色标</p>
            </div>
            <label class="factor-horizon-select"
              >周期<select v-model="selectedHorizon" aria-label="对比 RankIC 周期">
                <option v-for="horizon in compareHorizons" :key="horizon" :value="horizon">{{ horizon }} 日</option>
              </select></label
            >
          </div>
          <FactorComparisonChart :series="compareSeries" :horizon="selectedHorizon" />
        </section>
        <section class="factor-detail-section">
          <div class="factor-section-heading">
            <div>
              <h2>周期衰减热图</h2>
              <p>相同周期与颜色刻度，数值为 Mean RankIC</p>
            </div>
          </div>
          <div class="factor-heatmap-scale">
            <span>负值</span><i aria-hidden="true" /><span>0</span><i aria-hidden="true" /><span>正值</span
            ><small>共同幅度 ±{{ metric(decayAbsolute) }}</small>
          </div>
          <div v-if="decayHorizons.length" class="factor-table-wrap compact">
            <table class="factor-decay-heatmap">
              <thead>
                <tr>
                  <th>因子 / 周期</th>
                  <th v-for="horizon in decayHorizons" :key="horizon">{{ horizon }} 日</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, index) in payload.items" :key="item.name">
                  <th>
                    <i
                      :style="{ background: FACTOR_SERIES_COLORS[index % FACTOR_SERIES_COLORS.length] }"
                      aria-hidden="true"
                    /><a :href="`/factors/${encodeURIComponent(item.name)}?returnTo=${detailReturnTo}`">{{
                      item.title
                    }}</a>
                  </th>
                  <td
                    v-for="horizon in decayHorizons"
                    :key="horizon"
                    :style="{ background: heatColor(decayRow(item.name, horizon)?.mean_rank_ic) }"
                  >
                    {{ metric(decayRow(item.name, horizon)?.mean_rank_ic)
                    }}<small
                      v-if="
                        decayRow(item.name, horizon)?.rank_ic_retention !== undefined &&
                        decayRow(item.name, horizon)?.rank_ic_retention !== null
                      "
                      >保留 {{ metric(decayRow(item.name, horizon)?.rank_ic_retention, true) }}</small
                    >
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="factor-state is-inline">周期衰减数据未生成</div>
        </section>
      </template>
      <section class="factor-detail-section">
        <h2>研究指标与单因子下钻</h2>
        <div class="factor-table-wrap">
          <table class="factor-table factor-compare-table">
            <thead>
              <tr>
                <th>因子</th>
                <th>状态</th>
                <th>目标周期</th>
                <th>Mean RankIC</th>
                <th>RankIC IR</th>
                <th>多空</th>
                <th>覆盖率</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in payload.items" :key="item.name">
                <td class="factor-name-cell">
                  <a :href="`/factors/${encodeURIComponent(item.name)}?returnTo=${detailReturnTo}`">{{ item.title }}</a
                  ><span>{{ item.name }}</span>
                </td>
                <td class="factor-status-cell">
                  <FactorStatusBadge :classification="item.classification" :status="item.status" />
                </td>
                <td class="factor-number" data-label="目标周期">{{ item.objective_horizon ?? '未生成' }}</td>
                <td class="factor-number" data-label="Mean RankIC">{{ metric(item.mean_rank_ic) }}</td>
                <td class="factor-number" data-label="RankIC IR">{{ metric(item.rank_ic_ir) }}</td>
                <td class="factor-number" data-label="多空收益">{{ metric(item.mean_long_short, true) }}</td>
                <td class="factor-number" data-label="覆盖率">{{ metric(item.coverage, true) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </section>
</template>

<style src="./factor-workspace.css"></style>
