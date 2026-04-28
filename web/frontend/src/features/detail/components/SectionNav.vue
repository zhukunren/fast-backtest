<script setup lang="ts">
interface SectionNavItem {
  id: string
  label: string
  note?: string
}

defineProps<{
  items: ReadonlyArray<SectionNavItem>
  active: string
}>()

const emit = defineEmits<{
  navigate: [id: string]
}>()
</script>

<template>
  <nav class="section-nav" aria-label="策略详情区域导航">
    <span class="section-nav-title">页面导航</span>
    <button
      v-for="item in items"
      :key="item.id"
      class="section-nav-link"
      type="button"
      :class="{ active: active === item.id }"
      @click="emit('navigate', item.id)"
    >
      <span class="section-nav-label">{{ item.label }}</span>
      <span v-if="item.note" class="section-nav-note">{{ item.note }}</span>
    </button>
  </nav>
</template>
