<script setup lang="ts">
import ResearchDossierHeader from '../../components/ResearchDossierHeader.vue'
import { AlertTriangle, ArrowLeft, ChevronDown, FlaskConical, Info, RefreshCw } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchFactorDailyIc, fetchFactorDetail, fetchFactorExposures, fetchFactorLayers } from '../../api/factors'
import type {
  FactorDailyIcPayload,
  FactorDecayMetric,
  FactorDetailResponse,
  FactorExposurePayload,
  FactorLayerHorizonAnalysis,
  FactorLayersPayload,
} from '../../types/factors'
import { safeWorkspaceReturnTarget } from '../../app/researchRoutes'
import FactorSeriesChart from './components/FactorSeriesChart.vue'
import FactorStatusBadge from './components/FactorStatusBadge.vue'
import { decayTrendLabel, factorAvailability, factorMetric as metric, neutralizationLabel } from './factorPresentation'

const props = defineProps<{ name: string }>()
const emit = defineEmits<{ 'page-title': [payload: { name: string; title: string }] }>()
type DetailTab = 'overview' | 'ic' | 'decay' | 'layers' | 'exposures' | 'contract' | 'validity' | 'generations'

const detail = ref<FactorDetailResponse | null>(null)
const dailyIc = ref<FactorDailyIcPayload | null>(null)
const layers = ref<FactorLayersPayload | null>(null)
const exposures = ref<FactorExposurePayload | null>(null)
const loading = ref(true)
const resourceLoading = ref(false)
const error = ref('')
const resourceError = ref('')
const activeTab = ref<DetailTab>(readDetailTab())
const recordsOpen = ref(['contract', 'validity', 'generations'].includes(activeTab.value))
const selectedHorizon = ref<number | null>(null)
let detailRequest = 0
let resourceRequest = 0

const tabs: Array<{ id: DetailTab; label: string }> = [
  { id: 'overview', label: '概览' },
  { id: 'ic', label: 'IC' },
  { id: 'decay', label: '衰减' },
  { id: 'layers', label: '分层' },
  { id: 'exposures', label: '暴露' },
  { id: 'contract', label: '研究合同' },
  { id: 'validity', label: '有效性检查' },
  { id: 'generations', label: '结果版本' },
]

const researchTabs = tabs.slice(0, 5)
const recordTabs = tabs.slice(5)
const isRecordTab = computed(() => recordTabs.some((tab) => tab.id === activeTab.value))
const item = computed(() => detail.value?.item ?? null)
const dossierFacts = computed(() => {
  const factor = item.value
  if (!factor) return []
  const window = factor.evaluation_window
  return [
    {
      label: '评价区间',
      value: window?.start_date && window.end_date ? window.start_date + ' — ' + window.end_date : '',
    },
    { label: '因子标识', value: factor.name },
    { label: '因子家族', value: factor.family },
  ].filter((fact) => fact.value)
})
const availability = computed(() => (item.value ? factorAvailability(item.value) : null))
const dailyHorizons = computed(() =>
  [
    ...new Set([
      ...(item.value?.objective_horizon === null || item.value?.objective_horizon === undefined
        ? []
        : [item.value.objective_horizon]),
      ...(dailyIc.value?.records.map((record) => record.horizon) || []),
    ]),
  ].sort((left, right) => left - right),
)
const dailyRecords = computed(() =>
  (dailyIc.value?.records || [])
    .filter((record) => record.horizon === selectedHorizon.value)
    .slice()
    .sort((left, right) => left.horizon - right.horizon || left.trade_date.localeCompare(right.trade_date)),
)
const layerRecords = computed(() =>
  (layers.value?.records || [])
    .slice()
    .sort(
      (left, right) =>
        left.horizon - right.horizon || left.trade_date.localeCompare(right.trade_date) || left.layer - right.layer,
    ),
)
const layerAnalyses = computed(() =>
  (layers.value?.analysis?.horizons || []).slice().sort((left, right) => left.horizon - right.horizon),
)
const decayRows = computed<FactorDecayMetric[]>(() => {
  const payload = detail.value?.horizon_decay
  const rows = payload?.horizons?.length ? payload.horizons : payload?.metrics || []
  return [...rows].sort((left, right) => left.horizon - right.horizon)
})
const decaySummary = computed(() => detail.value?.horizon_decay?.summary)
const exposureRows = computed(() => exposures.value?.exposures || [])
const exposureSummary = computed(() => exposures.value?.summary)
const returnHref = computed(
  () => safeWorkspaceReturnTarget(new URLSearchParams(window.location.search).get('returnTo'), 'factors') || '/factors',
)

function readDetailTab(): DetailTab {
  const tab = new URLSearchParams(window.location.search).get('tab')
  return ['overview', 'ic', 'decay', 'layers', 'exposures', 'contract', 'validity', 'generations'].includes(tab || '')
    ? (tab as DetailTab)
    : 'overview'
}

function syncDetailTab() {
  if (window.location.pathname.replace(/\/$/, '') !== `/factors/${encodeURIComponent(props.name)}`) return
  const tab = readDetailTab()
  recordsOpen.value = ['contract', 'validity', 'generations'].includes(tab)
  void selectTab(tab)
}

function layerEdge(analysis: FactorLayerHorizonAnalysis, edge: 'high' | 'low') {
  return edge === 'high' ? analysis.layers[0] : analysis.layers[analysis.layers.length - 1]
}

async function loadDetail() {
  const request = ++detailRequest
  const name = props.name
  ++resourceRequest
  loading.value = true
  error.value = ''
  detail.value = null
  dailyIc.value = null
  layers.value = null
  exposures.value = null
  selectedHorizon.value = null
  resourceLoading.value = false
  resourceError.value = ''
  const isCurrent = () => request === detailRequest && name === props.name
  try {
    const response = await fetchFactorDetail(name)
    if (!isCurrent()) return
    detail.value = response
    if (response.item) emit('page-title', { name, title: response.item.title })
    selectedHorizon.value = response.item?.objective_horizon ?? null
  } catch (cause) {
    if (isCurrent()) error.value = cause instanceof Error ? cause.message : '因子详情加载失败'
  } finally {
    if (isCurrent()) loading.value = false
  }
  if (isCurrent() && detail.value?.item) await selectTab(activeTab.value)
}

async function selectTab(tab: DetailTab) {
  const request = ++resourceRequest
  const detailVersion = detailRequest
  const name = props.name
  activeTab.value = tab
  if (['contract', 'validity', 'generations'].includes(tab)) recordsOpen.value = true
  const url = new URL(window.location.href)
  if (tab === 'overview') url.searchParams.delete('tab')
  else url.searchParams.set('tab', tab)
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`)
  resourceError.value = ''
  resourceLoading.value = false
  if (loading.value || !item.value) return
  if (!(
    (tab === 'ic' && !dailyIc.value) ||
    (tab === 'layers' && !layers.value) ||
    (tab === 'exposures' && !exposures.value)
  ))
    return
  const isCurrent = () => request === resourceRequest && detailVersion === detailRequest && name === props.name
  resourceLoading.value = true
  try {
    if (tab === 'ic') {
      const response = await fetchFactorDailyIc(name, item.value.generation)
      if (isCurrent()) {
        dailyIc.value = response
        selectedHorizon.value ??= dailyHorizons.value[0] ?? null
      }
    } else if (tab === 'layers') {
      const response = await fetchFactorLayers(name, item.value.generation)
      if (isCurrent()) layers.value = response
    } else if (tab === 'exposures') {
      const response = await fetchFactorExposures(name, item.value.generation)
      if (isCurrent()) exposures.value = response
    }
  } catch (cause) {
    if (isCurrent()) resourceError.value = cause instanceof Error ? cause.message : '因子明细加载失败'
  } finally {
    if (isCurrent()) resourceLoading.value = false
  }
}

watch(
  () => props.name,
  () => {
    activeTab.value = readDetailTab()
    recordsOpen.value = ['contract', 'validity', 'generations'].includes(activeTab.value)
    void loadDetail()
  },
  { immediate: true },
)
window.addEventListener('popstate', syncDetailTab)
onBeforeUnmount(() => {
  window.removeEventListener('popstate', syncDetailTab)
  ++detailRequest
  ++resourceRequest
})
</script>

<template>
  <section class="factor-page factor-detail-page" aria-labelledby="factor-detail-title">
    <div v-if="loading" class="factor-state" aria-busy="true">正在加载因子详情...</div>
    <div v-else-if="error || !item" class="factor-state is-error" role="alert">
      <strong>因子详情不可用</strong><span>{{ error || detail?.error }}</span>
      <a class="factor-text-link" :href="returnHref"><ArrowLeft :size="15" />返回因子库</a>
    </div>
    <template v-else>
      <ResearchDossierHeader
        kind="因子档案"
        title-id="factor-detail-title"
        :title="item.title"
        :icon="FlaskConical"
        :facts="dossierFacts"
      >
        <template #meta>
          <FactorStatusBadge :classification="item.classification" :status="item.status" />
          <span v-if="item.hypothesis" class="factor-hypothesis">{{ item.hypothesis }}</span>
        </template>
        <template #back
          ><a :href="returnHref" aria-label="返回因子库"><ArrowLeft :size="15" />返回因子库</a></template
        >
        <template #actions
          ><button type="button" class="factor-command" aria-label="刷新详情" @click="loadDetail">
            <RefreshCw :size="15" />刷新详情
          </button></template
        >
      </ResearchDossierHeader>

      <div class="factor-dossier-layout">
        <aside class="factor-dossier-index">
          <span class="factor-index-label">档案目录</span>
          <nav class="factor-tabs workspace-sections" aria-label="因子详情视图">
            <button
              v-for="tab in researchTabs"
              :key="tab.id"
              type="button"
              :class="{ 'is-active': activeTab === tab.id }"
              :aria-current="activeTab === tab.id ? 'page' : undefined"
              @click="selectTab(tab.id)"
            >
              {{ tab.label }}
            </button>
            <button
              type="button"
              class="factor-records-toggle"
              :class="{ 'is-active': isRecordTab }"
              :aria-expanded="recordsOpen"
              aria-controls="factor-research-record-tabs"
              @click="recordsOpen = !recordsOpen"
            >
              研究记录<ChevronDown :size="13" />
            </button>
          </nav>
          <nav
            v-show="recordsOpen"
            id="factor-research-record-tabs"
            class="factor-tabs factor-record-tabs workspace-sections"
            aria-label="研究记录"
          >
            <button
              v-for="tab in recordTabs"
              :key="tab.id"
              type="button"
              :class="{ 'is-active': activeTab === tab.id }"
              :aria-current="activeTab === tab.id ? 'page' : undefined"
              @click="selectTab(tab.id)"
            >
              {{ tab.label }}
            </button>
          </nav>
        </aside>
        <div class="factor-dossier-reading">
          <section
            v-if="availability"
            class="factor-availability"
            :class="{ 'needs-attention': item.status !== 'ready' || item.classification === 'Invalid' }"
            aria-label="研究结果可用性"
          >
            <Info v-if="item.status === 'ready' && item.classification !== 'Invalid'" :size="18" aria-hidden="true" />
            <AlertTriangle v-else :size="18" aria-hidden="true" />
            <div>
              <strong>{{ availability.title }}</strong>
              <p>{{ availability.reason }}</p>
              <p>{{ availability.next }}</p>
              <details v-if="item.diagnostics.length" class="factor-diagnostics">
                <summary>查看检查详情</summary>
                <ul>
                  <li v-for="reason in item.diagnostics" :key="reason">{{ reason }}</li>
                </ul>
              </details>
            </div>
          </section>
          <div class="factor-evidence-banner">
            <AlertTriangle :size="17" aria-hidden="true" />
            <span>静态股票池限制：结果基于固定股票快照，未控制幸存者偏差，不具备时点股票池证据。</span>
          </div>

          <dl class="factor-metric-strip">
            <div>
              <dt>目标周期</dt>
              <dd>{{ item.objective_horizon === null ? '未生成' : `${item.objective_horizon} 日` }}</dd>
            </div>
            <div>
              <dt>Mean RankIC</dt>
              <dd>{{ metric(item.mean_rank_ic) }}</dd>
            </div>
            <div>
              <dt>RankIC IR</dt>
              <dd>{{ metric(item.rank_ic_ir) }}</dd>
            </div>
            <div>
              <dt>多空收益</dt>
              <dd>{{ metric(item.mean_long_short, true) }}</dd>
            </div>
            <div>
              <dt>覆盖率</dt>
              <dd>{{ metric(item.coverage, true) }}</dd>
            </div>
          </dl>

          <div v-if="resourceLoading" class="factor-state is-inline" aria-busy="true">正在加载明细...</div>
          <div v-else-if="resourceError" class="factor-inline-error" role="alert">{{ resourceError }}</div>

          <section v-if="activeTab === 'overview'" class="factor-detail-section">
            <h2>研究摘要</h2>
            <dl class="factor-definition-grid">
              <div>
                <dt>方向</dt>
                <dd>
                  {{
                    detail?.run_contract?.factor_direction === -1
                      ? '数值越低越优'
                      : detail?.run_contract?.factor_direction === 1
                        ? '数值越高越优'
                        : '未生成'
                  }}
                </dd>
              </div>
              <div>
                <dt>股票池范围</dt>
                <dd>{{ item.universe_scope || '静态股票快照' }}</dd>
              </div>
              <div>
                <dt>预处理</dt>
                <dd>{{ Object.keys(detail?.run_contract?.preprocessing || {}).length ? '已配置' : '未配置' }}</dd>
              </div>
              <div>
                <dt>中性化</dt>
                <dd>{{ neutralizationLabel(item.neutralization_state) }}</dd>
              </div>
              <div>
                <dt>有效日期</dt>
                <dd>{{ item.valid_dates }}</dd>
              </div>
              <div>
                <dt>研究窗口</dt>
                <dd>
                  {{ item.evaluation_window.start_date || '未生成' }} 至
                  {{ item.evaluation_window.end_date || '未生成' }}
                </dd>
              </div>
              <div>
                <dt>源码版本</dt>
                <dd>{{ item.source_version }}</dd>
              </div>
            </dl>
          </section>

          <section v-else-if="activeTab === 'ic'" class="factor-detail-section">
            <div class="factor-section-heading">
              <div>
                <h2>每日 IC / RankIC</h2>
                <p>{{ dailyRecords.length }} 个观测</p>
              </div>
              <label class="factor-horizon-select"
                >周期
                <select v-model="selectedHorizon" aria-label="IC 周期">
                  <option v-for="horizon in dailyHorizons" :key="horizon" :value="horizon">{{ horizon }} 日</option>
                </select></label
              >
            </div>
            <FactorSeriesChart
              :records="dailyRecords"
              :horizon="selectedHorizon"
              field="rank_ic"
              :label="`${selectedHorizon ?? '未生成'} 日每日 RankIC 序列`"
            />
            <div class="factor-table-wrap compact">
              <table class="factor-table">
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>周期</th>
                    <th>样本</th>
                    <th>IC</th>
                    <th>RankIC</th>
                    <th>缺失原因</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="record in dailyRecords" :key="`${record.trade_date}-${record.horizon}`">
                    <td>{{ record.trade_date }}</td>
                    <td>{{ record.horizon }}</td>
                    <td>{{ record.count ?? '未生成' }}</td>
                    <td>{{ metric(record.ic) }}</td>
                    <td>{{ metric(record.rank_ic) }}</td>
                    <td>{{ record.missing_reason || '无' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-else-if="activeTab === 'decay'" class="factor-detail-section">
            <h2>周期衰减</h2>
            <dl v-if="decaySummary" class="factor-definition-grid factor-analysis-summary">
              <div>
                <dt>参考周期</dt>
                <dd>{{ decaySummary.reference_horizon ?? '未生成' }} 日</dd>
              </div>
              <div>
                <dt>峰值周期</dt>
                <dd>{{ decaySummary.peak_mean_rank_ic_horizon ?? '未生成' }} 日</dd>
              </div>
              <div>
                <dt>趋势</dt>
                <dd>{{ decayTrendLabel(decaySummary.rank_ic_trend) }}</dd>
              </div>
              <div>
                <dt>半保留周期</dt>
                <dd>{{ decaySummary.estimated_half_retention_horizon?.toFixed(1) ?? '未生成' }} 日</dd>
              </div>
            </dl>
            <p v-if="decaySummary?.label" class="factor-analysis-note">
              相对保留率以最短评价周期为参考，仅用于标签诊断，不代表策略半衰期。
            </p>
            <details v-if="decaySummary?.label" class="factor-diagnostics">
              <summary>原始产物说明</summary>
              <p>{{ decaySummary.label }}</p>
            </details>
            <div class="factor-table-wrap compact">
              <table class="factor-table">
                <thead>
                  <tr>
                    <th>周期</th>
                    <th>Mean RankIC</th>
                    <th>相对保留</th>
                    <th>相对变化</th>
                    <th>多空</th>
                    <th>分层单调性</th>
                    <th>覆盖率</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in decayRows" :key="row.horizon">
                    <td>{{ row.horizon }} 日</td>
                    <td>{{ metric(row.mean_rank_ic) }}</td>
                    <td>{{ metric(row.rank_ic_retention, true) }}</td>
                    <td>{{ metric(row.rank_ic_delta_from_reference) }}</td>
                    <td>{{ metric(row.mean_long_short, true) }}</td>
                    <td>{{ metric(row.mean_high_to_low_spearman) }}</td>
                    <td>{{ metric(row.coverage, true) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-else-if="activeTab === 'layers'" class="factor-detail-section">
            <h2>分层收益</h2>
            <div v-if="layerAnalyses.length" class="factor-table-wrap compact">
              <table class="factor-table">
                <thead>
                  <tr>
                    <th>周期</th>
                    <th>完整分位日</th>
                    <th>Q1 平均标签收益</th>
                    <th>QN 平均标签收益</th>
                    <th>Q1-QN</th>
                    <th>单调性</th>
                    <th>Q1 成员更替</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="analysis in layerAnalyses" :key="analysis.horizon">
                    <td>{{ analysis.horizon }} 日</td>
                    <td>{{ analysis.complete_quantile_dates }}/{{ analysis.total_dates }}</td>
                    <td>{{ metric(layerEdge(analysis, 'high')?.mean_forward_return, true) }}</td>
                    <td>{{ metric(layerEdge(analysis, 'low')?.mean_forward_return, true) }}</td>
                    <td>{{ metric(analysis.long_short.mean_forward_return, true) }}</td>
                    <td>{{ metric(analysis.monotonicity.mean_high_to_low_spearman) }}</td>
                    <td>{{ metric(layerEdge(analysis, 'high')?.mean_membership_turnover, true) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-if="layerAnalyses.some((item) => item.overlapping_forward_labels)" class="factor-analysis-note">
              分层收益使用前瞻标签；大于 1 日的周期存在重叠，所有累计或分层结果仅用于因子诊断，不代表可交易净值。
            </p>
            <div
              v-for="analysis in layerAnalyses"
              :key="`summary-${analysis.horizon}`"
              class="factor-analysis-breakdown"
            >
              <h3>{{ analysis.horizon }} 日分位汇总</h3>
              <div class="factor-table-wrap compact">
                <table class="factor-table">
                  <thead>
                    <tr>
                      <th>分位</th>
                      <th>观测</th>
                      <th>平均标签收益</th>
                      <th>标签 IR</th>
                      <th>正收益率</th>
                      <th>累计标签收益</th>
                      <th>成员更替</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in analysis.layers" :key="row.layer">
                      <td>Q{{ row.layer }}</td>
                      <td>{{ row.observations }}</td>
                      <td>{{ metric(row.mean_forward_return, true) }}</td>
                      <td>{{ metric(row.return_ir) }}</td>
                      <td>{{ metric(row.positive_return_ratio, true) }}</td>
                      <td>{{ metric(row.compounded_forward_label_return, true) }}</td>
                      <td>{{ metric(row.mean_membership_turnover, true) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div class="factor-table-wrap compact">
              <table class="factor-table">
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>周期</th>
                    <th>层</th>
                    <th>样本</th>
                    <th>等权收益</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in layerRecords" :key="`${row.trade_date}-${row.horizon}-${row.layer}`">
                    <td>{{ row.trade_date }}</td>
                    <td>{{ row.horizon }}</td>
                    <td>{{ row.layer }}</td>
                    <td>{{ row.count ?? '未生成' }}</td>
                    <td>{{ metric(row.equal_weight_return, true) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-else-if="activeTab === 'exposures'" class="factor-detail-section">
            <h2>暴露与中性化</h2>
            <p class="factor-section-status">
              {{ neutralizationLabel(exposures?.status || item.neutralization_state) }}
            </p>
            <dl v-if="exposureSummary" class="factor-definition-grid factor-analysis-summary">
              <div>
                <dt>拟合日期</dt>
                <dd>{{ exposureSummary.fitted_dates }}/{{ exposureSummary.total_dates }}</dd>
              </div>
              <div>
                <dt>完整拟合</dt>
                <dd>{{ exposureSummary.fully_fitted_dates }}</dd>
              </div>
              <div>
                <dt>部分拟合</dt>
                <dd>{{ exposureSummary.partial_dates }}</dd>
              </div>
              <div>
                <dt>平均 R²</dt>
                <dd>{{ metric(exposureSummary.mean_r_squared) }}</dd>
              </div>
              <div>
                <dt>残差标准差</dt>
                <dd>{{ metric(exposureSummary.mean_residual_std) }}</dd>
              </div>
              <div>
                <dt>平均截距</dt>
                <dd>{{ metric(exposureSummary.mean_intercept) }}</dd>
              </div>
            </dl>
            <div v-if="exposureRows.length" class="factor-table-wrap compact">
              <table class="factor-table">
                <thead>
                  <tr>
                    <th>暴露</th>
                    <th>中性化前相关</th>
                    <th>中性化后相关</th>
                    <th>绝对相关下降</th>
                    <th>平均系数</th>
                    <th>样本日期</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in exposureRows" :key="row.name">
                    <td>{{ row.name }}</td>
                    <td>{{ metric(row.mean_pre_correlation) }}</td>
                    <td>{{ metric(row.mean_post_correlation) }}</td>
                    <td>{{ metric(row.mean_abs_correlation_reduction) }}</td>
                    <td>{{ metric(row.mean_coefficient) }}</td>
                    <td>{{ row.correlation_dates }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-if="exposures?.daily?.length" class="factor-table-wrap compact">
              <table class="factor-table">
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>状态</th>
                    <th>候选样本</th>
                    <th>拟合样本</th>
                    <th>R²</th>
                    <th>残差标准差</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in exposures.daily" :key="String(row.trade_date)">
                    <td>{{ row.trade_date || '未生成' }}</td>
                    <td>{{ typeof row.status === 'string' ? neutralizationLabel(row.status) : '未生成' }}</td>
                    <td>{{ row.candidate_samples ?? '未生成' }}</td>
                    <td>{{ row.fitted_samples ?? '未生成' }}</td>
                    <td>{{ metric(typeof row.r_squared === 'number' ? row.r_squared : null) }}</td>
                    <td>{{ metric(typeof row.residual_std === 'number' ? row.residual_std : null) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-else-if="activeTab === 'contract'" class="factor-detail-section">
            <h2>研究合同</h2>
            <pre>{{ JSON.stringify(detail?.run_contract || {}, null, 2) }}</pre>
          </section>

          <section v-else-if="activeTab === 'validity'" class="factor-detail-section">
            <h2>有效性检查</h2>
            <pre>{{ JSON.stringify(detail?.causality || {}, null, 2) }}</pre>
          </section>

          <section v-else class="factor-detail-section">
            <h2>结果版本</h2>
            <ul class="factor-generation-list">
              <li v-for="generation in detail?.generations || []" :key="generation">
                <code>{{ generation }}</code
                ><span :class="{ 'is-current': generation === item.generation }">{{
                  generation === item.generation ? '当前版本' : '已生成'
                }}</span>
              </li>
            </ul>
            <div v-if="detail?.latest_attempt" class="factor-attempt">
              <strong>最近评价尝试</strong>
              <pre>{{ JSON.stringify(detail.latest_attempt, null, 2) }}</pre>
            </div>
          </section>
        </div>
      </div>
    </template>
  </section>
</template>

<style src="./factor-workspace.css"></style>
