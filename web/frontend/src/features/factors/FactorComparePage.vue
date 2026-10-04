<script setup lang="ts">
import { ArrowLeft, AlertTriangle } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchFactorCompare } from '../../api/factors'
import type { FactorCompareResponse, FactorDecayMetric } from '../../types/factors'
import { safeWorkspaceReturnTarget } from '../../app/researchRoutes'
import FactorSeriesChart from './components/FactorSeriesChart.vue'
import FactorStatusBadge from './components/FactorStatusBadge.vue'

const props = defineProps<{ names: string[]; returnTo?: string | null }>()
const payload = ref<FactorCompareResponse | null>(null)
const loading = ref(true)
const error = ref('')
let requestVersion = 0
const validNames = computed(() => [...new Set(props.names.map((name) => name.trim()).filter(Boolean))].slice(0, 4))
const returnHref = computed(() => safeWorkspaceReturnTarget(props.returnTo || null, 'factors') || '/factors')
const detailReturnTo = computed(() => encodeURIComponent(`${window.location.pathname}${window.location.search}`))
const compareHorizons = computed(() => {
  const horizons =
    payload.value?.items
      .map((item) => item.objective_horizon)
      .filter((value): value is number => typeof value === 'number') || []
  return [...new Set(horizons)].sort((left, right) => left - right).join(' / ') || '--'
})
function decayRows(name: string): FactorDecayMetric[] {
  const decay = payload.value?.horizon_decay[name]
  const rows: FactorDecayMetric[] = decay?.horizons?.length ? decay.horizons : decay?.metrics || []
  return [...rows].sort((left, right) => left.horizon - right.horizon)
}

function metric(value: number | null, percent = false): string {
  if (value === null || !Number.isFinite(value)) return '--'
  return percent ? `${(value * 100).toFixed(2)}%` : value.toFixed(3)
}

async function load() {
  const request = ++requestVersion
  loading.value = true
  error.value = ''
  payload.value = null
  if (validNames.value.length < 2) {
    error.value = '因子对比需要选择 2 至 4 个因子'
    loading.value = false
    return
  }
  try {
    const response = await fetchFactorCompare(validNames.value)
    if (request === requestVersion) payload.value = response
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
onBeforeUnmount(() => {
  ++requestVersion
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
          <p class="factor-page-summary">{{ validNames.join(' · ') }}</p>
        </div>
      </div>
    </header>
    <section v-if="payload" class="factor-compare-context" aria-label="因子对比上下文">
      <div>
        <span>已选因子</span><strong>{{ payload.items.length }} 个</strong>
      </div>
      <div>
        <span>合同状态</span
        ><strong :class="payload.comparable ? 'is-positive' : 'is-warning'">{{
          payload.comparable ? '可比' : '不可比'
        }}</strong>
      </div>
      <div>
        <span>研究周期</span><strong>{{ compareHorizons }} 日</strong>
      </div>
      <a class="factor-text-link" :href="returnHref"><ArrowLeft :size="14" />返回因子库调整选择</a>
    </section>
    <div v-if="loading" class="factor-state" aria-busy="true">正在校验因子合同...</div>
    <div v-else-if="error" class="factor-state is-error" role="alert">
      <strong>无法对比</strong><span>{{ error }}</span>
    </div>
    <template v-else-if="payload">
      <div v-if="!payload.comparable" class="factor-comparability-alert" role="alert">
        <AlertTriangle :size="18" aria-hidden="true" />
        <div>
          <strong>研究合同不可比</strong>
          <p>{{ payload.diagnostics.flatMap((item) => item.fields || []).join('、') }}</p>
        </div>
      </div>
      <div class="factor-table-wrap">
        <table class="factor-table factor-compare-table">
          <thead>
            <tr>
              <th>因子</th>
              <th>状态</th>
              <th>周期</th>
              <th>RankIC</th>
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
              <td><FactorStatusBadge :classification="item.classification" :status="item.status" /></td>
              <td>{{ item.objective_horizon }}</td>
              <td>{{ metric(item.mean_rank_ic) }}</td>
              <td>{{ metric(item.rank_ic_ir) }}</td>
              <td>{{ metric(item.mean_long_short, true) }}</td>
              <td>{{ metric(item.coverage, true) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <template v-if="payload.comparable">
        <section class="factor-detail-section">
          <h2>Horizon 衰减</h2>
          <div class="factor-compare-decay">
            <article v-for="item in payload.items" :key="item.name">
              <h3>{{ item.title }}</h3>
              <dl>
                <div v-for="row in decayRows(item.name)" :key="row.horizon">
                  <dt>{{ row.horizon }} 日</dt>
                  <dd>
                    {{ metric(row.mean_rank_ic)
                    }}<small v-if="row.rank_ic_retention !== undefined"
                      >保留 {{ metric(row.rank_ic_retention, true) }}</small
                    >
                  </dd>
                </div>
              </dl>
            </article>
          </div>
        </section>
        <section class="factor-detail-section">
          <h2>每日 RankIC</h2>
          <div class="factor-chart-grid">
            <article v-for="item in payload.items" :key="item.name">
              <h3>{{ item.title }} · {{ item.objective_horizon ?? '--' }} 日</h3>
              <FactorSeriesChart
                :records="payload.daily_ic?.[item.name]?.records || []"
                :horizon="item.objective_horizon"
                :label="`${item.title} ${item.objective_horizon ?? '--'} 日每日 RankIC`"
              />
            </article>
          </div>
        </section>
      </template>
    </template>
  </section>
</template>

<style src="./factor-workspace.css"></style>
