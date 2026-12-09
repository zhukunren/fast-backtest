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

const props = withDefaults(
  defineProps<{
    item: StrategyLibraryItem
    displayRank: number
    expanded: boolean
    inlinePreview?: boolean
    running: boolean
    runDisabled: boolean
    showCompare?: boolean
    selectedForCompare: boolean
    compareDisabled: boolean
    detailHref: string
  }>(),
  {
    inlinePreview: false,
    showCompare: true,
  },
)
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
    class="repository-index-entry"
    :class="{ 'is-expanded': expanded, 'is-selected': selectedForCompare, 'is-preview-active': expanded }"
    :data-strategy="item.name"
    :data-mobile-metrics-open="mobileMetricsOpen"
  >
    <div class="index-entry-order">
      <span :aria-label="`当前排序第 ${displayRank} 项`">{{ String(displayRank).padStart(2, '0') }}</span>
      <label v-if="showCompare" class="index-compare-option"
        ><input
          type="checkbox"
          :checked="selectedForCompare"
          :disabled="compareDisabled && !selectedForCompare"
          :aria-label="`${selectedForCompare ? '取消对比' : '加入对比'} ${title}`"
          @change="emit('toggleCompare', item.name)"
      /></label>
    </div>
    <div class="index-entry-copy">
      <div class="index-entry-kind">
        <span>{{ item.style_label || '未分类' }}</span
        ><i>/</i><span>{{ item.portfolio_label || '持仓方式未标记' }}</span>
      </div>
      <h2>
        <button
          class="index-entry-toggle"
          :aria-expanded="expanded"
          :aria-controls="panelId"
          :title="expanded ? '收起策略预览' : '展开摘要并预览策略'"
          @click="emit('togglePreview', item.name)"
        >
          {{ title }}<ChevronDown :size="16" aria-hidden="true" />
        </button>
      </h2>
      <p class="index-entry-description" :title="item.summary || undefined">
        {{ item.summary || '暂无策略摘要，可进入完整档案查看规则。' }}
      </p>
      <div class="index-entry-meta">
        <span class="repository-status" :class="running ? 'running' : state"><i></i>{{ statusLabel }}</span>
        <span>最近回测 {{ updated }}</span>
        <span v-if="item.latest_attempt_error" class="index-attempt-error" :title="item.latest_attempt_error"
          >最近运行失败</span
        >
      </div>
      <p v-if="state === 'failed' && item.error" class="index-entry-error" role="status">
        <UserFacingMessage :message="item.error" fallback="这次回测未生成可用结果，请重新回测。" />
      </p>
    </div>
    <div class="index-entry-trend">
      <template v-if="state === 'ready'"
        ><span>净值走势</span><StrategySparkline :values="item.sparkline" :label="`${title}净值走势`"
      /></template>
      <span v-else class="index-entry-trend-empty">等待回测结果</span>
    </div>
    <div class="index-entry-metrics">
      <template v-if="state === 'ready'">
        <div>
          <span>累计收益</span
          ><strong :class="(item.cum_return || 0) >= 0 ? 'metric-positive' : 'metric-negative'">{{
            pct(item.cum_return, true)
          }}</strong>
        </div>
        <div :id="`${panelId}-annual`" class="index-secondary-metric">
          <span>年化收益</span
          ><strong :class="(item.ann_return || 0) >= 0 ? 'metric-positive' : 'metric-negative'">{{
            pct(item.ann_return, true)
          }}</strong>
        </div>
        <div>
          <span>最大回撤</span
          ><strong class="metric-negative">{{
            pct(item.max_drawdown == null ? null : -Math.abs(item.max_drawdown))
          }}</strong>
        </div>
      </template>
      <span v-else class="index-entry-waiting">先读规则<br />等待可用回测结果</span>
      <button
        v-if="state === 'ready'"
        type="button"
        class="index-more-metrics"
        :aria-expanded="mobileMetricsOpen"
        :aria-controls="`${panelId}-annual`"
        @click="mobileMetricsOpen = !mobileMetricsOpen"
      >
        {{ mobileMetricsOpen ? '收起指标' : '更多指标' }}
      </button>
      <div class="index-entry-actions">
        <FavoriteStrategyButton :name="item.name" :title="item.title || item.name" />
        <button
          class="index-preview-button"
          :aria-label="`${expanded ? '收起预览' : '预览'} ${title}`"
          :aria-expanded="expanded"
          :aria-controls="panelId"
          @click="emit('togglePreview', item.name)"
        >
          <Eye :size="13" aria-hidden="true" />
          <span>预览</span>
        </button>
        <button
          class="library-run-button"
          :disabled="runDisabled"
          :aria-label="`回测 ${title}`"
          :title="`回测 ${title}`"
          @click="emit('run', item.name)"
        >
          <Play :size="13" aria-hidden="true" />
          <span class="mobile-command-label">回测</span>
        </button>
        <a
          class="library-result-link"
          :href="detailHref"
          :aria-label="`查看 ${title} 详情`"
          title="完整研究档案"
          @click="emit('openDetail', item.name)"
          ><span>查看档案</span><ArrowUpRight :size="14" aria-hidden="true"
        /></a>
      </div>
    </div>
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

<style scoped>
.index-entry-actions {
  flex-wrap: wrap;
}
</style>
