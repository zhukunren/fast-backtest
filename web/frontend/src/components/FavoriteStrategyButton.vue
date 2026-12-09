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
    :title="favorites.includes(name) ? '取消关注' : '关注策略'"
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
  gap: 4px;
  background: transparent;
  color: var(--ui-text-muted);
  border: 1px solid var(--ui-border);
  border-radius: 5px;
  padding: 5px 7px;
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}
.favorite-strategy[aria-pressed='true'] {
  color: var(--ui-primary);
}
@media (pointer: coarse) {
  .favorite-strategy {
    min-height: 44px;
  }
}
</style>
