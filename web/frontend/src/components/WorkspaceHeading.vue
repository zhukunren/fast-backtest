<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{ title: string; titleId?: string; icon: Component }>()
</script>

<template>
  <header class="workspace-heading">
    <div class="workspace-heading-identity">
      <span class="workspace-heading-icon" aria-hidden="true"
        ><component :is="icon" :size="23" :stroke-width="1.65"
      /></span>
      <div class="workspace-heading-copy">
        <h1 :id="titleId">{{ title }}</h1>
        <div v-if="$slots.meta" class="workspace-heading-meta"><slot name="meta" /></div>
      </div>
    </div>
    <div v-if="$slots.default" class="workspace-heading-actions"><slot /></div>
  </header>
</template>

<style scoped>
.workspace-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px 22px;
  min-width: 0;
  margin: 0 0 20px;
}
.workspace-heading-identity {
  display: flex;
  flex: 1 1 240px;
  align-items: center;
  gap: 13px;
  min-width: 0;
}
.workspace-heading-icon {
  flex: none;
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border: 1px solid var(--ui-primary-border);
  border-radius: 12px;
  background: var(--ui-primary-soft);
  color: var(--ui-accent);
}
.workspace-heading-copy {
  min-width: 0;
}
.workspace-heading .workspace-heading-copy h1 {
  margin: 0;
  font: 650 clamp(26px, 2.1vw, 34px)/1.22 var(--ui-font-sans);
  color: var(--ui-text);
  letter-spacing: -0.035em;
  overflow-wrap: anywhere;
}
.workspace-heading-meta {
  margin: 5px 0 0;
  color: var(--ui-text-muted);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.workspace-heading-meta :deep(p) {
  margin: 0;
}
.workspace-heading-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  max-width: 100%;
  gap: 8px;
}
@media (max-width: 640px) {
  .workspace-heading {
    margin-bottom: 15px;
    gap: 10px;
  }
  .workspace-heading-identity {
    flex: 1 1 auto;
    gap: 9px;
  }
  .workspace-heading-icon {
    width: 34px;
    height: 36px;
    border-radius: 9px;
  }
  .workspace-heading-icon svg {
    width: 18px;
  }
  .workspace-heading .workspace-heading-copy h1 {
    font-size: 25px;
  }
  .workspace-heading-actions {
    justify-content: flex-start;
  }
}
</style>
