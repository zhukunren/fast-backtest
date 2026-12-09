<script setup lang="ts">
import FavoriteStrategyButton from '../../../components/FavoriteStrategyButton.vue'
import UserFacingMessage from '../../../components/UserFacingMessage.vue'
import { ArrowUpRight, ChevronDown, Eye, Play } from '@lucide/vue'
import { computed, ref } from 'vue'
import type { StrategyLibraryItem } from '../../../types/library'
import { catalogItemState, formatEvaluationWindow } from '../catalogModel'
import StrategySparkline from './StrategySparkline.vue'
import StrategyFocusChart from './StrategyFocusChart.vue'
import StrategyPreviewDetails from './StrategyPreviewDetails.vue'

const props = defineProps<{
  item: StrategyLibraryItem
  displayRank: number
  expanded: boolean
  inlinePreview?: boolean
  running: boolean
  runDisabled: boolean
  selectedForCompare: boolean
  compareDisabled: boolean
  detailHref: string
}>()
const emit = defineEmits<{
  togglePreview: [name: string]
  run: [name: string]
  toggleCompare: [name: string]
  openDetail: [name: string]
}>()
const title = computed(() => props.item.title || props.item.name)
const state = computed(() => catalogItemState(props.item))
const statusLabel = computed(() =>
  props.running
    ? '回测中'
    : { ready: '可用结果', failed: '回测失败', stale: '结果不可用', idle: '待回测' }[state.value],
)
const panelId = computed(() => `index-preview-${encodeURIComponent(props.item.name)}`)
const mobileMetricsOpen = ref(false)
function pct(value: number | null | undefined, signed = false) {
  if (state.value !== 'ready' || typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return `${signed && value > 0 ? '+' : ''}${(value * 100).toFixed(2)}%`
}
const updated = computed(() => {
  const value = props.item.timestamp || ''
  return /^\d{8}$/.test(value)
    ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6)}`
    : value.slice(0, 10) || '—'
})
</script>

<template>
  <article
    class="strategy-tile repository-index-entry"
    :class="{ 'is-expanded': expanded, 'is-selected': selectedForCompare, 'is-preview-active': expanded }"
    :data-strategy="item.name"
    :data-mobile-metrics-open="mobileMetricsOpen"
    :aria-label="'第 ' + displayRank + ' 项，' + title"
  >
    <header class="tile-meta">
      <span class="tile-style">{{ item.style_label || '未分类' }}</span
      ><span v-if="item.portfolio_label" class="tile-engine">{{ item.portfolio_label }}</span>
      <label class="tile-compare"
        ><input
          type="checkbox"
          :checked="selectedForCompare"
          :disabled="compareDisabled && !selectedForCompare"
          :aria-label="`${selectedForCompare ? '取消对比' : '加入对比'} ${title}`"
          @change="emit('toggleCompare', item.name)"
        />对比</label
      >
    </header>
    <h2 class="tile-title">
      <button
        type="button"
        class="index-entry-toggle"
        :aria-controls="panelId"
        :aria-expanded="expanded"
        @click="emit('togglePreview', item.name)"
      >
        {{ title }}<ChevronDown :size="14" aria-hidden="true" />
      </button>
    </h2>
    <p v-if="!expanded" class="tile-summary" :title="item.summary || undefined">{{ item.summary || '暂无策略摘要' }}</p>
    <p v-if="state === 'failed' && item.error" class="index-entry-error" role="status">
      <UserFacingMessage :message="item.error" fallback="这次回测未生成可用结果，请重新回测。" />
    </p>
    <div v-if="state === 'ready'" class="tile-performance">
      <div class="tile-main-value">
        <span>累计收益</span
        ><strong :class="item.cum_return == null ? '' : item.cum_return >= 0 ? 'metric-positive' : 'metric-negative'">{{
          pct(item.cum_return, true)
        }}</strong>
      </div>
      <figure class="tile-trace"><StrategySparkline :values="item.sparkline" :label="title + '净值走势'" /></figure>
      <div class="tile-small-values">
        <div :id="panelId + '-annual'" class="index-secondary-metric">
          <span>年化收益</span><strong>{{ pct(item.ann_return, true) }}</strong>
        </div>
        <div>
          <span>最大回撤</span
          ><strong>{{ pct(item.max_drawdown == null ? null : -Math.abs(item.max_drawdown)) }}</strong>
        </div>
        <button
          class="index-more-metrics"
          :aria-expanded="mobileMetricsOpen"
          :aria-controls="panelId + '-annual'"
          @click="mobileMetricsOpen = !mobileMetricsOpen"
        >
          {{ mobileMetricsOpen ? '收起指标' : '更多指标' }}
        </button>
      </div>
    </div>
    <p v-else class="tile-no-result">暂无可用回测指标</p>
    <div class="tile-state">
      <span class="repository-status" :class="running ? 'running' : state"><i></i>{{ statusLabel }}</span>
      <span v-if="item.latest_attempt_error" class="index-attempt-error" :title="item.latest_attempt_error"
        >最近运行失败</span
      >
      <span v-if="updated !== '—'">{{ updated }}</span>
    </div>
    <footer class="tile-actions">
      <FavoriteStrategyButton :name="item.name" :title="title" />
      <button
        class="index-preview-button"
        :title="expanded ? '收起预览' : '预览策略'"
        :aria-label="`${expanded ? '收起预览' : '预览'} ${title}`"
        :aria-expanded="expanded"
        :aria-controls="panelId"
        @click="emit('togglePreview', item.name)"
      >
        <Eye :size="15" />
      </button>
      <button
        class="library-run-button"
        :disabled="runDisabled"
        :aria-label="'回测 ' + title"
        :title="'回测 ' + title"
        @click="emit('run', item.name)"
      >
        <Play :size="14" />
      </button>
      <a
        class="library-result-link"
        :href="detailHref"
        :aria-label="'查看 ' + title + ' 详情'"
        @click="emit('openDetail', item.name)"
        >查看档案<ArrowUpRight :size="14"
      /></a>
    </footer>
    <div v-if="expanded" :id="panelId" class="index-entry-expanded" role="region" :aria-label="`${title}研究摘要`">
      <p class="index-expanded-summary">{{ item.summary || '暂无策略摘要，可进入完整档案查看规则。' }}</p>
      <StrategyPreviewDetails :item="item" :detail-href="detailHref" />
      <dl v-if="item.buy_logic || item.sell_logic" class="index-expanded-rules">
        <div v-if="item.buy_logic">
          <dt>买入规则</dt>
          <dd>{{ item.buy_logic }}</dd>
        </div>
        <div v-if="item.sell_logic">
          <dt>卖出规则</dt>
          <dd>{{ item.sell_logic }}</dd>
        </div>
      </dl>
      <section
        v-if="inlinePreview && state === 'ready'"
        class="index-entry-mobile-chart"
        :aria-label="`${title}净值预览`"
      >
        <h3>净值预览</h3>
        <StrategyFocusChart :item="item" />
      </section>
      <div class="index-expanded-identity">
        <code>{{ item.name }}</code
        ><span v-if="formatEvaluationWindow(item)">结果区间 {{ formatEvaluationWindow(item) }}</span
        ><span v-if="item.strategy_version">{{ item.strategy_version }}</span>
      </div>
    </div>
  </article>
</template>
