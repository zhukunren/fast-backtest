<script setup lang="ts">
import { ArrowUpRight, BookOpen, ChevronLeft, ChevronRight, Compass } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import type { FilterOption, StrategyLibraryItem } from '../../../types/library'
import { formatEvaluationWindow } from '../catalogModel'
import StrategyFocusChart from './StrategyFocusChart.vue'

const props = defineProps<{
  strategies: { item: StrategyLibraryItem; detailHref: string }[]
  styles: FilterOption[]
  styleFilter: string
  loading: boolean
}>()
const emit = defineEmits<{
  style: [value: string]
  openDetail: []
}>()
const activeName = ref('')
const activeIndex = computed(() =>
  Math.max(
    0,
    props.strategies.findIndex((entry) => entry.item.name === activeName.value),
  ),
)
const current = computed(() => props.strategies[activeIndex.value])
const item = computed(() => current.value?.item)
const totalReturn = computed(() =>
  typeof item.value?.cum_return === 'number' && Number.isFinite(item.value.cum_return)
    ? `${item.value.cum_return > 0 ? '+' : ''}${(item.value.cum_return * 100).toFixed(2)}%`
    : '—',
)
watch(
  () => props.strategies.map((entry) => entry.item.name),
  (names) => {
    if (!names.includes(activeName.value)) activeName.value = names[0] || ''
  },
  { immediate: true },
)

function moveStrategy(step: number) {
  if (props.loading || props.strategies.length < 2) return
  const index = (activeIndex.value + step + props.strategies.length) % props.strategies.length
  activeName.value = props.strategies[index]!.item.name
}
</script>

<template>
  <aside class="repository-research-aside" aria-label="研究信息边栏">
    <div class="repository-margin-title">
      <Compass :size="15" aria-hidden="true" /><span>研究聚焦</span><small>IN FOCUS</small>
    </div>
    <section
      class="repository-featured-result"
      aria-label="研究聚焦策略"
      tabindex="0"
      aria-keyshortcuts="ArrowLeft ArrowRight"
      @keydown.left.prevent="moveStrategy(-1)"
      @keydown.right.prevent="moveStrategy(1)"
    >
      <span class="repository-eyebrow">当前可用结果 · 风险调整排序</span>
      <template v-if="item">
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
        <StrategyFocusChart :item="item" />
        <div class="repository-featured-return">
          <span>累计收益</span
          ><strong :class="(item.cum_return || 0) >= 0 ? 'metric-positive' : 'metric-negative'">{{
            totalReturn
          }}</strong>
        </div>
        <a :href="current?.detailHref" class="repository-featured-open" @click="$emit('openDetail')"
          >阅读策略档案<ArrowUpRight :size="14" aria-hidden="true"
        /></a>
      </template>
      <p v-else class="repository-aside-empty">
        {{ loading ? '正在载入研究目录…' : '尚无可用结果，可先阅读目录中的策略规则。' }}
      </p>
    </section>
    <section class="repository-taxonomy">
      <h3>按策略风格阅读</h3>
      <button
        v-for="option in styles.filter((option) => option.value !== 'all')"
        :key="option.value"
        :class="{ active: styleFilter === option.value }"
        :aria-pressed="styleFilter === option.value"
        @click="emit('style', styleFilter === option.value ? 'all' : option.value)"
      >
        <span>{{ option.label }}</span
        ><b>{{ option.count ?? '—' }}</b>
      </button>
    </section>
    <div class="repository-editor-note">
      <BookOpen :size="17" aria-hidden="true" />
      <p><strong>让研究可追溯</strong>每一份策略都保留研究逻辑、持仓与交易证据。未生成结果的策略，可先阅读规则。</p>
    </div>
  </aside>
</template>
