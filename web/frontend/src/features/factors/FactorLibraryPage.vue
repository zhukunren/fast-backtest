<script setup lang="ts">
import WorkspaceHeading from '../../components/WorkspaceHeading.vue'
import {
  CircleAlert,
  CircleCheck,
  ChevronDown,
  FlaskConical,
  GitCompareArrows,
  Play,
  RefreshCw,
  Search,
  SlidersHorizontal,
  X,
} from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { fetchFactorCatalog, fetchResearchTask, submitFactorRun } from '../../api/factors'
import type { FactorCatalogItem, ResearchTask } from '../../types/factors'
import FactorStatusBadge from './components/FactorStatusBadge.vue'
import { useFactorQueryState } from './useFactorQueryState'
import { useFactorSelection } from './useFactorSelection'
import {
  factorDiagnosticSummary,
  factorMetric as metric,
  factorStatusLabel,
  neutralizationLabel,
} from './factorPresentation'

const items = ref<FactorCatalogItem[]>([])
const loading = ref(true)
const error = ref('')
const task = ref<ResearchTask | null>(null)
const taskError = ref('')
const evaluationEnabled = ref(false)
const query = useFactorQueryState()
const selection = useFactorSelection(items)
const advancedFilters = ref(false)
const expandedMetrics = ref(new Set<string>())
const metricId = (name: string, key: string) => `factor-${encodeURIComponent(name)}-${key}`
const secondaryMetricIds = (name: string) =>
  ['horizon', 'long-short', 'coverage', 'window'].map((key) => metricId(name, key)).join(' ')
function toggleMetrics(name: string) {
  if (expandedMetrics.value.has(name)) expandedMetrics.value.delete(name)
  else expandedMetrics.value.add(name)
}
const advancedFilterCount = computed(
  () =>
    [query.family.value, query.horizon.value, query.evidence.value, query.neutralization.value].filter(
      (value) => value !== 'all',
    ).length,
)
const neutralizationStates = computed(() => [...new Set(items.value.map((item) => item.neutralization_state))].sort())
let requestController: AbortController | null = null
let pollTimer: number | null = null

const families = computed(() => [...new Set(items.value.map((item) => item.family))].sort())
const statuses = computed(() => [...new Set(items.value.map((item) => item.classification))].sort())
const horizons = computed<number[]>(() =>
  [
    ...new Set(
      items.value
        .map((item) => item.objective_horizon)
        .filter((value): value is number => typeof value === 'number' && Number.isInteger(value)),
    ),
  ].sort((a, b) => a - b),
)

const filteredItems = computed(() => {
  const search = query.searchQuery.value.trim().toLocaleLowerCase()
  const filtered = items.value.filter((item) => {
    if (search && !`${item.name} ${item.title} ${item.hypothesis}`.toLocaleLowerCase().includes(search)) return false
    if (query.family.value !== 'all' && item.family !== query.family.value) return false
    if (query.status.value !== 'all' && item.classification !== query.status.value) return false
    if (query.evidence.value !== 'all' && item.evidence_tier !== query.evidence.value) return false
    if (query.horizon.value !== 'all' && String(item.objective_horizon ?? '') !== query.horizon.value) return false
    if (query.neutralization.value !== 'all' && item.neutralization_state !== query.neutralization.value) return false
    return true
  })
  const sorters = {
    rank_ic: (item: FactorCatalogItem) => item.mean_rank_ic,
    rank_ic_ir: (item: FactorCatalogItem) => item.rank_ic_ir,
    long_short: (item: FactorCatalogItem) => item.mean_long_short,
    coverage: (item: FactorCatalogItem) => item.coverage,
    updated: (_item: FactorCatalogItem) => null,
  }
  return [...filtered].sort((left, right) => {
    if (query.sort.value === 'updated') return right.last_run_time.localeCompare(left.last_run_time)
    const getter = sorters[query.sort.value]
    return (getter(right) ?? Number.NEGATIVE_INFINITY) - (getter(left) ?? Number.NEGATIVE_INFINITY)
  })
})
const factorOverview = computed(() => ({
  total: items.value.length,
  ready: items.value.filter((item) => item.status === 'ready' && item.classification !== 'Invalid').length,
  stale: items.value.filter((item) => item.status !== 'ready' || item.classification === 'Invalid').length,
}))

const running = computed(() => task.value?.status === 'pending' || task.value?.status === 'running')
const returnTo = computed(() => encodeURIComponent(`${window.location.pathname}${window.location.search}`))
const compareHref = computed(
  () =>
    `/factors/compare?names=${encodeURIComponent(selection.selectedNames.value.join(','))}&returnTo=${returnTo.value}`,
)

async function loadCatalog() {
  requestController?.abort()
  requestController = new AbortController()
  loading.value = true
  error.value = ''
  try {
    const payload = await fetchFactorCatalog(requestController.signal)
    items.value = payload.items
    evaluationEnabled.value = payload.capabilities?.evaluation === true
  } catch (cause) {
    if ((cause as Error).name !== 'AbortError')
      error.value = cause instanceof Error ? cause.message : '因子目录加载失败'
  } finally {
    loading.value = false
  }
}

function schedulePoll() {
  if (pollTimer !== null) window.clearTimeout(pollTimer)
  pollTimer = window.setTimeout(() => void pollTask(), 1500)
}

async function pollTask() {
  if (!task.value) return
  try {
    task.value = await fetchResearchTask(task.value.task_id)
    if (task.value.status === 'pending' || task.value.status === 'running') schedulePoll()
    else await loadCatalog()
  } catch (cause) {
    taskError.value = cause instanceof Error ? cause.message : '任务状态加载失败'
  }
}

async function evaluate(names: string[]) {
  if (!names.length || running.value) return
  taskError.value = ''
  const result = await submitFactorRun(names)
  if (!result.ok || !result.data) {
    taskError.value = (result.data as { error?: string } | null)?.error || '因子评价提交失败'
    return
  }
  task.value = result.data
  schedulePoll()
}

onMounted(() => void loadCatalog())
onBeforeUnmount(() => {
  requestController?.abort()
  if (pollTimer !== null) window.clearTimeout(pollTimer)
})
</script>

<template>
  <section class="factor-page factor-catalog-page" aria-labelledby="factor-catalog-title">
    <WorkspaceHeading class="factor-page-header" title="因子库" title-id="factor-catalog-title" :icon="FlaskConical"
      ><template #meta>浏览静态股票池的因子定义与研究证据</template>
      <div class="factor-command-row">
        <button
          type="button"
          class="factor-icon-button"
          title="刷新因子库"
          aria-label="刷新因子库"
          @click="loadCatalog"
        >
          <RefreshCw :size="17" />
        </button>
        <button
          v-if="evaluationEnabled"
          type="button"
          class="factor-command"
          :disabled="running || !items.length"
          @click="evaluate(items.map((item) => item.name))"
        >
          <Play :size="16" fill="currentColor" />
          <span>{{ running ? '评价运行中' : '评价全部' }}</span>
        </button>
      </div>
    </WorkspaceHeading>

    <div v-if="task" class="factor-task-strip" :class="`is-${task.status}`" aria-live="polite">
      <span>{{ task.stage || task.status }}</span>
      <strong>{{ Math.round(task.progress * 100) }}%</strong>
      <span>{{ task.target_names.join('、') }}</span>
    </div>
    <div v-if="taskError" class="factor-inline-error" role="alert">{{ taskError }}</div>

    <section class="factor-overview-strip factor-catalog-overview" aria-label="因子目录概览">
      <div>
        <span><FlaskConical :size="16" aria-hidden="true" />目录因子</span
        ><strong>{{ loading || error ? '—' : factorOverview.total }}</strong
        ><small>静态研究定义</small>
      </div>
      <div>
        <span><CircleCheck :size="16" aria-hidden="true" />可用结果</span
        ><strong class="is-positive">{{ loading || error ? '—' : factorOverview.ready }}</strong
        ><small>可继续阅读证据</small>
      </div>
      <div>
        <span><CircleAlert :size="16" aria-hidden="true" />需要关注</span
        ><strong :class="factorOverview.stale ? 'is-warning' : 'is-positive'">{{
          loading || error ? '—' : factorOverview.stale
        }}</strong
        ><small>状态变化或结果过期</small>
      </div>
    </section>

    <section class="factor-directory-panel" aria-labelledby="factor-directory-heading">
      <header class="workspace-panel-heading">
        <div>
          <h2 id="factor-directory-heading">因子目录</h2>
          <span v-if="!loading && !error">{{ filteredItems.length }} / {{ items.length }} 个</span>
        </div>
        <a class="factor-text-link" :href="compareHref"><GitCompareArrows :size="15" aria-hidden="true" />因子对比</a>
      </header>
      <section class="factor-filter-band" aria-label="因子筛选">
        <label class="factor-search">
          <Search :size="16" aria-hidden="true" />
          <input
            v-model="query.searchQuery.value"
            type="search"
            placeholder="搜索名称、标题或假设"
            aria-label="搜索因子"
          />
        </label>
        <select v-model="query.status.value" aria-label="评价状态">
          <option value="all">全部状态</option>
          <option v-for="status in statuses" :key="status" :value="status">{{ factorStatusLabel(status) }}</option>
        </select>
        <select v-model="query.sort.value" aria-label="排序方式">
          <option value="rank_ic">RankIC</option>
          <option value="rank_ic_ir">RankIC IR</option>
          <option value="long_short">多空收益</option>
          <option value="coverage">覆盖率</option>
          <option value="updated">更新时间</option>
        </select>
        <button
          type="button"
          class="factor-text-button"
          :aria-expanded="advancedFilters"
          aria-controls="factor-advanced-filters"
          @click="advancedFilters = !advancedFilters"
        >
          <SlidersHorizontal :size="15" />高级筛选<span v-if="advancedFilterCount">{{ advancedFilterCount }}</span
          ><ChevronDown :size="14" />
        </button>
        <button type="button" class="factor-text-button" @click="query.reset"><X :size="15" />清除</button>
        <div v-show="advancedFilters" id="factor-advanced-filters" class="factor-advanced-filters">
          <select v-model="query.family.value" aria-label="因子家族">
            <option value="all">全部家族</option>
            <option v-for="family in families" :key="family" :value="family">{{ family }}</option>
          </select>
          <select v-model="query.horizon.value" aria-label="目标周期">
            <option value="all">全部周期</option>
            <option v-for="horizon in horizons" :key="horizon" :value="String(horizon)">{{ horizon }} 日</option>
          </select>
          <select v-model="query.evidence.value" aria-label="证据范围">
            <option value="all">全部证据范围</option>
            <option value="static_universe">静态股票池</option>
          </select>
          <select v-model="query.neutralization.value" aria-label="中性化状态">
            <option value="all">全部中性化状态</option>
            <option v-for="state in neutralizationStates" :key="state" :value="state">
              {{ neutralizationLabel(state) }}
            </option>
          </select>
        </div>
      </section>

      <div v-if="loading" class="factor-state" aria-busy="true">正在加载因子目录...</div>
      <div v-else-if="error" class="factor-state is-error" role="alert">
        <strong>因子目录不可用</strong><span>{{ error }}</span>
      </div>
      <div v-else-if="!filteredItems.length" class="factor-state">没有符合当前筛选条件的因子</div>
      <div v-else class="factor-table-wrap">
        <table class="factor-table">
          <thead>
            <tr>
              <th class="factor-select-cell"><span class="sr-only">选择</span></th>
              <th>因子</th>
              <th>状态</th>
              <th>周期</th>
              <th>RankIC</th>
              <th>RankIC IR</th>
              <th>多空</th>
              <th>覆盖率</th>
              <th>窗口</th>
              <th v-if="evaluationEnabled">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in filteredItems"
              :key="item.name"
              :class="{ 'is-stale': item.status === 'stale' }"
              :data-mobile-metrics-open="expandedMetrics.has(item.name)"
            >
              <td class="factor-select-cell">
                <label class="factor-compare-option"
                  ><input
                    type="checkbox"
                    :checked="selection.selectedNames.value.includes(item.name)"
                    :disabled="
                      !selection.selectedNames.value.includes(item.name) && selection.selectedNames.value.length >= 4
                    "
                    :aria-label="`选择 ${item.title}`"
                    @change="selection.toggle(item.name)"
                /></label>
              </td>
              <td class="factor-name-cell">
                <a :href="`/factors/${encodeURIComponent(item.name)}?returnTo=${returnTo}`">{{ item.title }}</a>
                <span>{{ item.family }} · {{ item.name }}</span>
              </td>
              <td class="factor-status-cell">
                <FactorStatusBadge :classification="item.classification" :status="item.status" />
                <small v-if="item.status !== 'ready' || item.classification === 'Invalid'">{{
                  factorDiagnosticSummary(item.diagnostics) ||
                  (item.status === 'unpublished' ? '请先完成评价' : '请检查后重新评价')
                }}</small>
                <details v-if="item.diagnostics.length" class="factor-diagnostics">
                  <summary>原因详情</summary>
                  <ul>
                    <li v-for="reason in item.diagnostics" :key="reason">{{ reason }}</li>
                  </ul>
                </details>
              </td>
              <td :id="metricId(item.name, 'horizon')" class="factor-secondary-cell" data-label="周期">
                {{ item.objective_horizon ?? '未生成' }}
              </td>
              <td class="factor-number factor-core-metric" data-label="RankIC">{{ metric(item.mean_rank_ic) }}</td>
              <td class="factor-number factor-core-metric" data-label="RankIC IR">{{ metric(item.rank_ic_ir) }}</td>
              <td :id="metricId(item.name, 'long-short')" class="factor-number factor-secondary-cell" data-label="多空">
                {{ metric(item.mean_long_short, true) }}
              </td>
              <td :id="metricId(item.name, 'coverage')" class="factor-number factor-secondary-cell" data-label="覆盖率">
                {{ metric(item.coverage, true) }}
              </td>
              <td
                :id="metricId(item.name, 'window')"
                class="factor-secondary-cell factor-window-cell"
                data-label="窗口"
              >
                {{ item.evaluation_window.start_date || '未生成' }}<span class="factor-window-separator"> — </span
                ><br />{{ item.evaluation_window.end_date || '未生成' }}
              </td>
              <td class="factor-mobile-toggle-cell">
                <button
                  type="button"
                  class="factor-text-button"
                  :aria-label="`${item.title}${expandedMetrics.has(item.name) ? '收起指标' : '更多指标'}`"
                  :aria-expanded="expandedMetrics.has(item.name)"
                  :aria-controls="secondaryMetricIds(item.name)"
                  @click="toggleMetrics(item.name)"
                >
                  {{ expandedMetrics.has(item.name) ? '收起指标' : '更多指标' }}
                </button>
              </td>
              <td v-if="evaluationEnabled" class="factor-row-actions">
                <button type="button" class="factor-row-command" :disabled="running" @click="evaluate([item.name])">
                  <Play :size="14" />评价
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <div v-if="selection.selectedNames.value.length" class="factor-selection-bar">
      <span>已选 {{ selection.selectedNames.value.length }} / 4</span>
      <button type="button" class="factor-text-button" @click="selection.clear">清空</button>
      <button
        v-if="evaluationEnabled"
        type="button"
        class="factor-command"
        :disabled="selection.selectedNames.value.length < 2"
        @click="evaluate(selection.selectedNames.value)"
      >
        <Play :size="15" />评价选中
      </button>
      <a
        class="factor-command"
        :class="{ 'is-disabled': selection.selectedNames.value.length < 2 }"
        :href="compareHref"
      >
        <GitCompareArrows :size="16" />对比
      </a>
    </div>
  </section>
</template>

<style src="./factor-workspace.css"></style>
