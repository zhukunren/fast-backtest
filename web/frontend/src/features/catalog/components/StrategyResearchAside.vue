<script setup lang="ts">
import { ChartBar, ChevronDown, ChevronLeft, ChevronRight, Compass, Eye, PanelRightClose, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import type { FilterOption, StrategyLibraryItem } from '../../../types/library'
import { catalogItemState, formatEvaluationWindow } from '../catalogModel'
import StrategyFocusChart from './StrategyFocusChart.vue'

const props = defineProps<{
  strategies: { item: StrategyLibraryItem; detailHref: string }[]
  activeName: string
  filterSummary: string[]
  styles: FilterOption[]
  styleFilter: string
  loading: boolean
}>()
const emit = defineEmits<{
  style: [value: string]
  select: [name: string]
  clear: []
  collapse: []
}>()
const activeIndex = computed(() => props.strategies.findIndex((entry) => entry.item.name === props.activeName))
const item = computed(() => props.strategies[activeIndex.value]?.item)
const state = computed(() => (item.value ? catalogItemState(item.value) : 'idle'))
const showAllStyles = ref(false)
const rankedStyles = computed(() =>
  props.styles
    .filter((option) => option.value !== 'all')
    .sort((left, right) => (right.count ?? 0) - (left.count ?? 0) || left.label.localeCompare(right.label, 'zh-CN')),
)
const visibleStyles = computed(() =>
  showAllStyles.value
    ? rankedStyles.value
    : rankedStyles.value.filter((option, index) => index < 4 || option.value === props.styleFilter),
)
const largestCount = computed(() => rankedStyles.value[0]?.count || 1)
const totalReturn = computed(() =>
  state.value === 'ready' && typeof item.value?.cum_return === 'number' && Number.isFinite(item.value.cum_return)
    ? `${item.value.cum_return > 0 ? '+' : ''}${(item.value.cum_return * 100).toFixed(2)}%`
    : '—',
)
const maxDrawdown = computed(() =>
  state.value === 'ready' && typeof item.value?.max_drawdown === 'number' && Number.isFinite(item.value.max_drawdown)
    ? `${(-Math.abs(item.value.max_drawdown) * 100).toFixed(2)}%`
    : '—',
)
function moveStrategy(step: number) {
  if (props.loading || props.strategies.length < 2) return
  const index = (activeIndex.value + step + props.strategies.length) % props.strategies.length
  emit('select', props.strategies[index]!.item.name)
}
</script>

<template>
  <aside class="repository-research-aside" :class="{ 'has-focus': item }" aria-label="选中策略预览">
    <div class="repository-margin-title">
      <Compass :size="16" aria-hidden="true" /><span>研究聚焦</span>
      <button
        type="button"
        class="preview-collapse-button"
        aria-label="收起预览侧栏"
        title="收起侧栏，保留当前选择"
        @click="emit('collapse')"
      >
        <PanelRightClose :size="15" />
      </button>
    </div>
    <section
      class="repository-featured-result"
      aria-label="研究聚焦策略"
      tabindex="0"
      aria-keyshortcuts="ArrowLeft ArrowRight"
      @keydown.left.prevent="moveStrategy(-1)"
      @keydown.right.prevent="moveStrategy(1)"
    >
      <template v-if="item">
        <div class="repository-focus-heading">
          <span class="repository-eyebrow">当前策略</span>
          <button type="button" aria-label="关闭策略预览" title="关闭预览" @click="emit('clear')">
            <X :size="14" aria-hidden="true" />
          </button>
        </div>
        <div class="featured-carousel-title" aria-live="polite" aria-atomic="true">
          <h3>{{ item.title || item.name }}</h3>
          <p>{{ formatEvaluationWindow(item) || '评估区间未提供' }}</p>
        </div>
        <div class="featured-carousel">
          <button
            type="button"
            class="featured-carousel-arrow"
            aria-label="研究聚焦：上一个策略"
            title="上一个策略"
            :disabled="loading || strategies.length < 2"
            @click="moveStrategy(-1)"
          >
            <ChevronLeft :size="16" aria-hidden="true" />
          </button>
          <div class="featured-carousel-position" aria-label="当前策略位置">
            {{ String(activeIndex + 1).padStart(2, '0')
            }}<span>/ {{ String(strategies.length).padStart(2, '0') }}</span>
          </div>
          <button
            type="button"
            class="featured-carousel-arrow"
            aria-label="研究聚焦：下一个策略"
            title="下一个策略"
            :disabled="loading || strategies.length < 2"
            @click="moveStrategy(1)"
          >
            <ChevronRight :size="16" aria-hidden="true" />
          </button>
        </div>
        <template v-if="state === 'ready'">
          <StrategyFocusChart :item="item" />
          <dl class="repository-preview-metrics">
            <div class="repository-featured-return">
              <dt>累计收益</dt>
              <dd :class="(item.cum_return || 0) >= 0 ? 'metric-positive' : 'metric-negative'">{{ totalReturn }}</dd>
            </div>
            <div>
              <dt>最大回撤</dt>
              <dd>{{ maxDrawdown }}</dd>
            </div>
          </dl>
        </template>
        <p v-else class="repository-aside-empty">
          {{
            state === 'failed'
              ? '最近回测失败，暂不可预览净值。'
              : state === 'stale'
                ? '结果已过期，重新回测后可预览净值。'
                : '尚无可用结果，可先展开摘要或阅读策略档案。'
          }}
        </p>
        <p class="repository-focus-help">J / K 切换 · 空格加入对比 · Enter 打开档案</p>
      </template>
      <div v-else class="repository-filter-summary">
        <span class="repository-eyebrow">当前筛选</span>
        <h3>{{ loading ? '正在载入目录…' : `${strategies.length} 个策略符合条件` }}</h3>
        <ul v-if="filterSummary.length" aria-label="研究聚焦筛选摘要">
          <li v-for="filter in filterSummary" :key="filter">{{ filter }}</li>
        </ul>
        <p v-else>全部策略 · 未设置筛选条件</p>
        <button
          v-if="strategies.length"
          class="repository-focus-start"
          type="button"
          :disabled="loading"
          @click="emit('select', strategies[0]!.item.name)"
        >
          <Eye :size="14" aria-hidden="true" />预览第一条
        </button>
        <p v-if="!loading && !strategies.length">调整筛选条件或关键词后再试。</p>
      </div>
    </section>
    <section v-if="rankedStyles.length" class="repository-taxonomy">
      <h3>
        <ChartBar :size="16" aria-hidden="true" />策略风格<span>{{ rankedStyles.length }} 类</span>
      </h3>
      <button
        v-for="option in visibleStyles"
        :key="option.value"
        :class="{ active: styleFilter === option.value }"
        :aria-pressed="styleFilter === option.value"
        @click="emit('style', styleFilter === option.value ? 'all' : option.value)"
      >
        <span>{{ option.label }}</span
        ><b>{{ option.count ?? '—' }}</b>
        <i v-if="option.count != null" class="style-bar" aria-hidden="true"
          ><i :style="{ width: (option.count / largestCount) * 100 + '%' }"></i
        ></i>
      </button>
      <button
        v-if="rankedStyles.length > 4"
        type="button"
        class="all-styles"
        :aria-expanded="showAllStyles"
        @click="showAllStyles = !showAllStyles"
      >
        {{ showAllStyles ? '收起风格' : '查看全部风格' }}<ChevronDown :size="13" aria-hidden="true" />
      </button>
    </section>
  </aside>
</template>
