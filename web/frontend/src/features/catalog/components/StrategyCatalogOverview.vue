<script setup lang="ts">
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
  <section class="catalog-overview-summary" aria-label="策略目录概况" :aria-busy="loading">
    <span v-if="loading">正在同步策略目录…</span>
    <span v-else-if="unavailable">目录暂不可用，请重试加载。</span>
    <template v-else>
      <span
        >共 <strong>{{ total }}</strong> 个策略</span
      >
      <span
        ><strong>{{ valid }}</strong> 个有回测结果</span
      >
      <span v-if="idle">{{ idle }} 个待回测</span>
      <span v-if="attention" class="needs-attention">{{ attention }} 个结果需关注</span>
      <span class="catalog-last-update">最近回测：{{ latestUpdate }}</span>
    </template>
  </section>
</template>

<style scoped>
.catalog-overview-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 22px;
  margin: 0 0 20px;
  padding: 12px 0;
  border-block: 1px solid var(--ui-border-subtle);
  color: var(--ui-text-muted);
  font-size: 12px;
  line-height: 1.7;
}
strong {
  color: var(--ui-text);
  font-weight: 600;
}
.needs-attention {
  color: var(--ui-warning);
}
.catalog-last-update {
  margin-left: auto;
  color: var(--ui-text-faint);
}
@media (max-width: 600px) {
  .catalog-last-update {
    flex-basis: 100%;
    margin-left: 0;
  }
}
</style>
