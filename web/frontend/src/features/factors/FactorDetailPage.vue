<script setup lang="ts">
import { ArrowLeft, CheckCircle2, RefreshCw } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import {
  fetchFactorDailyIc,
  fetchFactorDetail,
  fetchFactorExposures,
  fetchFactorLayers,
} from '../../api/factors'
import type {
  FactorDailyIcPayload,
  FactorDetailResponse,
  FactorExposurePayload,
  FactorLayersPayload,
} from '../../types/factors'
import { safeWorkspaceReturnTarget } from '../../app/researchRoutes'
import FactorSeriesChart from './components/FactorSeriesChart.vue'
import FactorStatusBadge from './components/FactorStatusBadge.vue'

const props = defineProps<{ name: string }>()
type DetailTab = 'overview' | 'ic' | 'decay' | 'layers' | 'exposures' | 'contract' | 'validity' | 'generations'

const detail = ref<FactorDetailResponse | null>(null)
const dailyIc = ref<FactorDailyIcPayload | null>(null)
const layers = ref<FactorLayersPayload | null>(null)
const exposures = ref<FactorExposurePayload | null>(null)
const loading = ref(true)
const resourceLoading = ref(false)
const error = ref('')
const resourceError = ref('')
const activeTab = ref<DetailTab>('overview')

const tabs: Array<{ id: DetailTab; label: string }> = [
  { id: 'overview', label: '概览' },
  { id: 'ic', label: 'IC' },
  { id: 'decay', label: '衰减' },
  { id: 'layers', label: '分层' },
  { id: 'exposures', label: '暴露' },
  { id: 'contract', label: '合同' },
  { id: 'validity', label: '有效性' },
  { id: 'generations', label: 'Generations' },
]

const item = computed(() => detail.value?.item ?? null)
const returnHref = computed(() => safeWorkspaceReturnTarget(
  new URLSearchParams(window.location.search).get('returnTo'),
  'factors',
) || '/factors')

function metric(value: number | null | undefined, percent = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '--'
  return percent ? `${(value * 100).toFixed(2)}%` : value.toFixed(3)
}

async function loadDetail() {
  loading.value = true
  error.value = ''
  try {
    detail.value = await fetchFactorDetail(props.name)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '因子详情加载失败'
  } finally {
    loading.value = false
  }
}

async function selectTab(tab: DetailTab) {
  activeTab.value = tab
  resourceError.value = ''
  resourceLoading.value = true
  try {
    if (tab === 'ic' && !dailyIc.value) dailyIc.value = await fetchFactorDailyIc(props.name)
    if (tab === 'layers' && !layers.value) layers.value = await fetchFactorLayers(props.name)
    if (tab === 'exposures' && !exposures.value) exposures.value = await fetchFactorExposures(props.name)
  } catch (cause) {
    resourceError.value = cause instanceof Error ? cause.message : '因子明细加载失败'
  } finally {
    resourceLoading.value = false
  }
}

onMounted(() => void loadDetail())
</script>

<template>
  <section class="factor-page factor-detail-page" aria-labelledby="factor-detail-title">
    <div v-if="loading" class="factor-state" aria-busy="true">正在加载因子详情...</div>
    <div v-else-if="error || !item" class="factor-state is-error" role="alert">
      <strong>因子详情不可用</strong><span>{{ error || detail?.error }}</span>
      <a class="factor-text-link" :href="returnHref"><ArrowLeft :size="15" />返回因子库</a>
    </div>
    <template v-else>
      <header class="factor-detail-header">
        <a class="factor-icon-button" :href="returnHref" title="返回因子库" aria-label="返回因子库"><ArrowLeft :size="18" /></a>
        <div class="factor-detail-identity">
          <p class="factor-kicker">{{ item.family }} · {{ item.name }}</p>
          <div class="factor-title-row">
            <h1 id="factor-detail-title">{{ item.title }}</h1>
            <FactorStatusBadge :classification="item.classification" :status="item.status" />
          </div>
          <p>{{ item.hypothesis }}</p>
        </div>
        <button type="button" class="factor-icon-button" title="刷新详情" aria-label="刷新详情" @click="loadDetail"><RefreshCw :size="17" /></button>
      </header>

      <div class="factor-evidence-banner">
        <CheckCircle2 :size="17" aria-hidden="true" />
        <span>{{ item.static_universe_limitation }}</span>
      </div>

      <dl class="factor-metric-strip">
        <div><dt>目标周期</dt><dd>{{ item.objective_horizon ?? '--' }} 日</dd></div>
        <div><dt>Mean RankIC</dt><dd>{{ metric(item.mean_rank_ic) }}</dd></div>
        <div><dt>RankIC IR</dt><dd>{{ metric(item.rank_ic_ir) }}</dd></div>
        <div><dt>多空收益</dt><dd>{{ metric(item.mean_long_short, true) }}</dd></div>
        <div><dt>覆盖率</dt><dd>{{ metric(item.coverage, true) }}</dd></div>
      </dl>

      <nav class="factor-tabs" aria-label="因子详情视图">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          :class="{ 'is-active': activeTab === tab.id }"
          :aria-current="activeTab === tab.id ? 'page' : undefined"
          @click="selectTab(tab.id)"
        >{{ tab.label }}</button>
      </nav>

      <div v-if="resourceLoading" class="factor-state is-inline" aria-busy="true">正在加载明细...</div>
      <div v-else-if="resourceError" class="factor-inline-error" role="alert">{{ resourceError }}</div>

      <section v-if="activeTab === 'overview'" class="factor-detail-section">
        <h2>研究摘要</h2>
        <dl class="factor-definition-grid">
          <div><dt>方向</dt><dd>{{ detail?.run_contract?.factor_direction === -1 ? '数值越低越优' : '数值越高越优' }}</dd></div>
          <div><dt>股票池范围</dt><dd>{{ item.universe_scope || '静态股票快照' }}</dd></div>
          <div><dt>预处理</dt><dd>{{ Object.keys(detail?.run_contract?.preprocessing || {}).length ? '已配置' : '未配置' }}</dd></div>
          <div><dt>中性化</dt><dd>{{ item.neutralization_state }}</dd></div>
          <div><dt>有效日期</dt><dd>{{ item.valid_dates }}</dd></div>
          <div><dt>研究窗口</dt><dd>{{ item.evaluation_window.start_date || '--' }} 至 {{ item.evaluation_window.end_date || '--' }}</dd></div>
          <div><dt>源码版本</dt><dd>{{ item.source_version }}</dd></div>
        </dl>
      </section>

      <section v-else-if="activeTab === 'ic'" class="factor-detail-section">
        <div class="factor-section-heading"><div><h2>每日 IC / RankIC</h2><p>{{ dailyIc?.records.length || 0 }} 个观测</p></div></div>
        <FactorSeriesChart :records="dailyIc?.records || []" field="rank_ic" label="每日 RankIC 序列" />
        <div class="factor-table-wrap compact">
          <table class="factor-table"><thead><tr><th>日期</th><th>周期</th><th>样本</th><th>IC</th><th>RankIC</th><th>缺失原因</th></tr></thead>
            <tbody><tr v-for="record in dailyIc?.records || []" :key="`${record.trade_date}-${record.horizon}`"><td>{{ record.trade_date }}</td><td>{{ record.horizon }}</td><td>{{ record.count ?? '--' }}</td><td>{{ metric(record.ic) }}</td><td>{{ metric(record.rank_ic) }}</td><td>{{ record.missing_reason || '--' }}</td></tr></tbody>
          </table>
        </div>
      </section>

      <section v-else-if="activeTab === 'decay'" class="factor-detail-section">
        <h2>Horizon 衰减</h2>
        <div class="factor-table-wrap compact"><table class="factor-table"><thead><tr><th>周期</th><th>Mean IC</th><th>Mean RankIC</th><th>IC IR</th><th>RankIC IR</th><th>多空</th></tr></thead>
          <tbody><tr v-for="row in detail?.horizon_decay?.metrics || []" :key="row.horizon"><td>{{ row.horizon }} 日</td><td>{{ metric(row.mean_ic) }}</td><td>{{ metric(row.mean_rank_ic) }}</td><td>{{ metric(row.ic_ir) }}</td><td>{{ metric(row.rank_ic_ir) }}</td><td>{{ metric(row.mean_long_short, true) }}</td></tr></tbody>
        </table></div>
      </section>

      <section v-else-if="activeTab === 'layers'" class="factor-detail-section">
        <h2>分层收益</h2>
        <div class="factor-table-wrap compact"><table class="factor-table"><thead><tr><th>日期</th><th>周期</th><th>层</th><th>样本</th><th>等权收益</th></tr></thead>
          <tbody><tr v-for="row in layers?.records || []" :key="`${row.trade_date}-${row.horizon}-${row.layer}`"><td>{{ row.trade_date }}</td><td>{{ row.horizon }}</td><td>{{ row.layer }}</td><td>{{ row.count ?? '--' }}</td><td>{{ metric(row.equal_weight_return, true) }}</td></tr></tbody>
        </table></div>
      </section>

      <section v-else-if="activeTab === 'exposures'" class="factor-detail-section">
        <h2>暴露与中性化</h2>
        <p class="factor-section-status">{{ exposures?.status || item.neutralization_state }}</p>
        <pre>{{ JSON.stringify(exposures?.daily || [], null, 2) }}</pre>
      </section>

      <section v-else-if="activeTab === 'contract'" class="factor-detail-section">
        <h2>RunContract</h2><pre>{{ JSON.stringify(detail?.run_contract || {}, null, 2) }}</pre>
      </section>

      <section v-else-if="activeTab === 'validity'" class="factor-detail-section">
        <h2>有效性检查</h2><pre>{{ JSON.stringify(detail?.causality || {}, null, 2) }}</pre>
      </section>

      <section v-else class="factor-detail-section">
        <h2>Generations</h2>
        <ul class="factor-generation-list"><li v-for="generation in detail?.generations || []" :key="generation"><code>{{ generation }}</code><span :class="{ 'is-current': generation === item.generation }">{{ generation === item.generation ? '当前' : 'Ready' }}</span></li></ul>
        <div v-if="detail?.latest_attempt" class="factor-attempt"><strong>Latest attempt</strong><pre>{{ JSON.stringify(detail.latest_attempt, null, 2) }}</pre></div>
      </section>
    </template>
  </section>
</template>

<style src="./factor-workspace.css"></style>
