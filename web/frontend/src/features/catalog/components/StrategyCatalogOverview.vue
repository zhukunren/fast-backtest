<script setup lang="ts">
import { CircleCheck, Clock3, Layers3, ScanLine } from '@lucide/vue'

defineProps<{
  total: number
  valid: number
  idle: number
  attention: number
  latestUpdate: string
  loading: boolean
  unavailable: boolean
}>()
</script>

<template>
  <section class="catalog-overview" aria-label="策略目录概况" :aria-busy="loading">
    <div class="catalog-overview-item">
      <span class="catalog-overview-icon"><Layers3 :size="18" aria-hidden="true" /></span>
      <div><span class="catalog-overview-label">全部策略</span><strong>{{ loading || unavailable ? '—' : total }}<small v-if="!loading && !unavailable">份</small></strong><p>持续积累的研究档案</p></div>
    </div>
    <div class="catalog-overview-item is-ready">
      <span class="catalog-overview-icon"><CircleCheck :size="18" aria-hidden="true" /></span>
      <div><span class="catalog-overview-label">可用回测结果</span><strong>{{ loading || unavailable ? '—' : valid }}<small v-if="!loading && !unavailable">份</small></strong><p>查看表现与交易证据</p></div>
    </div>
    <div class="catalog-overview-item" :class="{ 'needs-attention': !unavailable && attention > 0 }">
      <span class="catalog-overview-icon"><ScanLine :size="18" aria-hidden="true" /></span>
      <div><span class="catalog-overview-label">待回测策略</span><strong>{{ loading || unavailable ? '—' : idle }}<small v-if="!loading && !unavailable">份</small></strong><p>{{ loading ? '正在同步目录…' : unavailable ? '目录暂不可用' : attention ? `另有 ${attention} 份结果需关注` : '从策略规则开始探索' }}</p></div>
    </div>
    <div class="catalog-overview-item is-update">
      <span class="catalog-overview-icon"><Clock3 :size="18" aria-hidden="true" /></span>
      <div><span class="catalog-overview-label">最近回测</span><strong>{{ loading || unavailable ? '—' : latestUpdate }}</strong><p>目录中最近的结果记录</p></div>
    </div>
  </section>
</template>
