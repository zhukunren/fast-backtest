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
    <span v-if="loading" class="overview-status-copy">正在同步策略目录…</span>
    <span v-else-if="unavailable" class="overview-status-copy is-warning">目录暂不可用，请重试加载。</span>
    <template v-else>
      <div class="overview-pills">
        <span class="overview-pill">
          <i class="overview-dot is-brand" aria-hidden="true"></i>
          共 <strong>{{ total }}</strong> 个策略
        </span>
        <span class="overview-pill is-ready">
          <i class="overview-dot is-ready" aria-hidden="true"></i>
          <strong>{{ valid }}</strong> 个有回测结果
        </span>
        <span v-if="idle" class="overview-pill">
          <i class="overview-dot is-idle" aria-hidden="true"></i>
          {{ idle }} 个待回测
        </span>
        <span v-if="attention" class="overview-pill needs-attention">
          <i class="overview-dot is-warning" aria-hidden="true"></i>
          {{ attention }} 个结果需关注
        </span>
      </div>
      <span class="catalog-last-update"
        >最近回测：<strong>{{ latestUpdate }}</strong></span
      >
    </template>
  </section>
</template>

<style scoped>
.catalog-overview-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 14px;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  box-shadow: none;
  color: var(--ui-text-muted);
  font-size: 12.5px;
  line-height: 1.5;
}
.overview-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
}
.overview-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-pill);
  background: var(--ui-surface);
  font-variant-numeric: tabular-nums;
}
.overview-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: none;
}
.overview-dot.is-brand {
  background: var(--ui-primary);
}
.overview-dot.is-ready {
  background: var(--ui-success);
}
.overview-dot.is-idle {
  background: var(--ui-border-strong);
}
.overview-dot.is-warning {
  background: var(--ui-warning);
}
strong {
  color: var(--ui-text);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.needs-attention {
  border-radius: var(--ui-radius-pill);
  background: var(--ui-warning-soft);
  border-color: var(--ui-warning-border);
  color: var(--ui-warning);
  font-weight: 500;
}
.catalog-last-update {
  margin-left: 0;
  color: var(--ui-text-faint);
  font-size: 12px;
}
.catalog-last-update strong {
  color: var(--ui-text-muted);
  font-weight: 550;
}
.overview-status-copy.is-warning {
  color: var(--ui-warning);
}
@media (max-width: 640px) {
  .catalog-overview-summary {
    gap: 6px 10px;
  }
  .catalog-last-update {
    flex-basis: 100%;
  }
}
</style>
