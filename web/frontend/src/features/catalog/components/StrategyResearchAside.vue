<script setup lang="ts">
import { ArrowUpRight } from '@lucide/vue'
import { computed } from 'vue'
import type { FilterOption, StrategyLibraryItem } from '../../../types/library'
import { formatEvaluationWindow } from '../catalogModel'
import StrategySparkline from './StrategySparkline.vue'

const props = defineProps<{ item: StrategyLibraryItem | null; detailHref?: string; portfolios: FilterOption[]; portfolioFilter: string; loading: boolean }>()
defineEmits<{ portfolio: [value: string]; openDetail: [] }>()
const totalReturn = computed(() => typeof props.item?.cum_return === 'number' && Number.isFinite(props.item.cum_return) ? `${props.item.cum_return > 0 ? '+' : ''}${(props.item.cum_return * 100).toFixed(2)}%` : '—')
</script>

<template>
  <aside class="repository-research-aside" aria-label="研究信息边栏">
    <div class="repository-margin-title">研究侧记 / IN FOCUS</div>
    <section class="repository-featured-result">
      <span class="repository-eyebrow">当前可用结果</span>
      <template v-if="item">
        <h3>{{ item.title || item.name }}</h3>
        <p>{{ formatEvaluationWindow(item) || '评估区间未提供' }}</p>
        <StrategySparkline :values="item.sparkline" :label="`${item.title || item.name}净值走势`" />
        <div class="repository-featured-return"><strong :class="(item.cum_return || 0) >= 0 ? 'metric-positive' : 'metric-negative'">{{ totalReturn }}</strong><span>累计收益</span></div>
        <a :href="detailHref" class="repository-featured-open" @click="$emit('openDetail')">阅读策略档案<ArrowUpRight :size="14" aria-hidden="true" /></a>
      </template>
      <p v-else class="repository-aside-empty">{{ loading ? '正在载入研究目录…' : '尚无可用结果，可先阅读目录中的策略规则。' }}</p>
    </section>
    <section class="repository-taxonomy">
      <h3>按持仓方式阅读</h3>
      <button v-for="option in portfolios.filter(option => option.value !== 'all')" :key="option.value" :class="{ active: portfolioFilter === option.value }" :aria-pressed="portfolioFilter === option.value" @click="$emit('portfolio', portfolioFilter === option.value ? 'all' : option.value)"><span>{{ option.label }}</span><b>{{ option.count ?? '—' }}</b></button>
    </section>
    <p class="repository-editor-note">每一份策略都保留研究逻辑、持仓与交易证据。未生成结果的策略，可先阅读规则。</p>
  </aside>
</template>
