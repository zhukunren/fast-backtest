<script setup lang="ts">
import type { Component } from 'vue'
defineProps<{
  title: string
  titleId: string
  icon: Component
  caption?: string
  description?: string
  descriptionId?: string
}>()
</script>
<template>
  <header class="workspace-dialog-heading">
    <div class="dialog-heading-content">
      <span class="dialog-heading-icon" aria-hidden="true"><component :is="icon" :size="20" /></span>
      <div class="dialog-heading-text">
        <p v-if="caption">{{ caption }}</p>
        <h2 :id="titleId">{{ title }}</h2>
        <span v-if="description" :id="descriptionId">{{ description }}</span>
      </div>
    </div>
    <slot />
  </header>
</template>
<style scoped>
.workspace-dialog-heading {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 20px;
  background: var(--ui-surface-subtle);
  border-bottom: 1px solid var(--ui-border);
  border-top: 3px solid var(--ui-accent);
}
.dialog-heading-content {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}
.dialog-heading-icon {
  display: grid;
  place-items: center;
  flex: none;
  width: 35px;
  height: 35px;
  border-radius: 9px;
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
  border: 1px solid var(--ui-primary-border);
}
.dialog-heading-text {
  min-width: 0;
}
.workspace-dialog-heading .dialog-heading-text h2 {
  margin: 0;
  color: var(--ui-text);
  font: 630 18px/1.35 var(--ui-font-sans);
  overflow-wrap: anywhere;
}
.dialog-heading-text p,
.dialog-heading-text span {
  margin: 0;
  color: var(--ui-text-muted);
  font: 12px/1.5 var(--ui-font-sans);
}
.dialog-heading-text p {
  margin-bottom: 2px;
}
.dialog-heading-text span {
  display: block;
  margin-top: 4px;
}
.workspace-dialog-heading :deep(> button) {
  display: grid;
  place-items: center;
  flex: none;
  width: 32px;
  min-height: 32px;
  padding: 0;
  background: var(--ui-surface);
  border: 1px solid var(--ui-border);
  color: var(--ui-text-muted);
  border-radius: 7px;
  cursor: pointer;
}
@media (max-width: 640px) {
  .workspace-dialog-heading {
    padding: 13px 14px;
  }
  .workspace-dialog-heading .dialog-heading-text h2 {
    font-size: 16px;
  }
}
</style>
