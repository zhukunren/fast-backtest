<script setup lang="ts">
import { Star } from '@lucide/vue'
import { useResearchPreferences } from '../stores/researchPreferences'
defineProps<{ name: string; title: string }>()
const { favorites, toggleFavorite } = useResearchPreferences()
</script>
<template>
  <button
    type="button"
    class="favorite-strategy"
    :aria-pressed="favorites.includes(name)"
    :aria-label="`${favorites.includes(name) ? '取消关注' : '关注'} ${title}`"
    @click="toggleFavorite(name)"
  >
    <Star :size="14" :fill="favorites.includes(name) ? 'currentColor' : 'none'" aria-hidden="true" />
    <span>{{ favorites.includes(name) ? '已关注' : '关注' }}</span>
  </button>
</template>
<style scoped>
.favorite-strategy {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 36px;
  background: var(--ui-surface);
  color: var(--ui-text-muted);
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-xs);
  padding: 0 11px;
  font-size: var(--ui-font-size-meta);
  font-weight: 550;
  cursor: pointer;
  white-space: nowrap;
  transition:
    color var(--ui-transition),
    border-color var(--ui-transition),
    background-color var(--ui-transition);
}
.favorite-strategy:hover {
  color: var(--ui-text);
  border-color: var(--ui-border-strong);
  background: var(--ui-surface-hover);
}
.favorite-strategy[aria-pressed='true'] {
  color: var(--ui-warning);
  border-color: var(--ui-warning-border);
  background: var(--ui-warning-soft);
}
@media (pointer: coarse) {
  .favorite-strategy {
    min-height: 44px;
  }
}
</style>
