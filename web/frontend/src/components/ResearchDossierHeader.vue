<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{
  kind: string
  title: string
  titleId: string
  icon: Component
  facts: { label: string; value: string }[]
}>()
</script>

<template>
  <header class="dossier-header" :aria-labelledby="titleId">
    <div class="dossier-cover">
      <div class="dossier-identity">
        <p class="dossier-kind"><component :is="icon" :size="16" aria-hidden="true" />{{ kind }}</p>
        <h1 :id="titleId">{{ title }}</h1>
        <div v-if="$slots.meta" class="dossier-meta"><slot name="meta" /></div>
      </div>
      <dl v-if="facts.length" class="dossier-facts" :aria-label="kind + '信息'">
        <div v-for="fact in facts" :key="fact.label">
          <dt>{{ fact.label }}</dt>
          <dd>{{ fact.value }}</dd>
        </div>
      </dl>
    </div>
    <div class="dossier-command-bar">
      <div class="dossier-back"><slot name="back" /></div>
      <div class="dossier-commands"><slot name="actions" /></div>
    </div>
  </header>
</template>

<style scoped>
.dossier-header {
  min-width: 0;
  margin: 0 0 16px;
}
.dossier-cover {
  display: grid;
  grid-template-columns: minmax(0, 1.7fr) minmax(245px, 0.7fr);
  min-height: 122px;
  overflow: hidden;
  border: 1px solid var(--ui-border);
  border-top: 3px solid var(--ui-logo-navy);
  border-radius: 12px 12px 0 0;
  color: var(--ui-text);
  background: var(--ui-surface);
}
.dossier-cover:not(:has(.dossier-facts)) {
  grid-template-columns: minmax(0, 1fr);
}
.dossier-identity {
  min-width: 0;
  align-self: center;
  padding: 18px clamp(16px, 2vw, 30px);
}
.dossier-header .dossier-kind {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 7px;
  color: var(--ui-text-muted);
  font-size: 12px;
  font-weight: 550;
}
.dossier-kind svg {
  color: var(--ui-accent);
}
.dossier-header .dossier-cover h1 {
  color: var(--ui-text);
  font: 650 clamp(24px, 2.3vw, 36px)/1.28 var(--ui-font-sans);
  letter-spacing: -0.025em;
  margin: 0;
  overflow-wrap: anywhere;
}
.dossier-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  margin-top: 9px;
  color: var(--ui-text-muted);
  font-size: 12px;
}
.dossier-meta :deep(.dossier-tag) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  line-height: 1.5;
}
.dossier-meta :deep(.dossier-tag + .dossier-tag) {
  border-left: 1px solid var(--ui-border);
  padding-left: 12px;
}
.dossier-meta :deep(.dossier-status) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 4px;
  padding: 2px 7px;
  font-size: 11px;
  font-weight: 550;
}
.dossier-facts {
  display: grid;
  grid-template-columns: auto auto;
  align-items: start;
  flex: 0 1 auto;
  gap: 8px 22px;
  align-content: center;
  margin: 0;
  padding: 14px clamp(16px, 2vw, 30px);
  background: linear-gradient(105deg, var(--ui-feature-surface), var(--ui-feature-highlight));
}
.dossier-facts > div {
  min-width: 0;
}
.dossier-facts > div:first-child {
  grid-column: 1/-1;
}
.dossier-facts dt {
  color: var(--ui-feature-muted);
  font-size: 11px;
}
.dossier-facts dd {
  margin: 1px 0 0;
  color: var(--ui-feature-text);
  font: 500 14px/1.4 var(--ui-font-number);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.dossier-command-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  background: var(--ui-surface);
  padding: 8px clamp(12px, 1.5vw, 21px);
  border: 1px solid var(--ui-border);
  border-top: 0;
  border-radius: 0 0 14px 14px;
}
.dossier-commands {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}
.dossier-back :deep(a) {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  margin: 0;
  padding: 4px 0;
  color: var(--ui-text-muted);
  font-size: 12px;
  text-decoration: none;
}
.dossier-back :deep(a:hover) {
  color: var(--ui-primary);
}
@media (max-width: 700px) {
  .dossier-cover {
    grid-template-columns: minmax(0, 1fr);
    min-height: 0;
  }
  .dossier-identity {
    padding: 13px 15px;
  }
  .dossier-facts {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 14px;
    padding: 8px 15px;
    border: 0;
  }
  .dossier-facts > div {
    display: flex;
    align-items: baseline;
    gap: 5px;
  }
  .dossier-facts dd {
    font-size: 12px;
  }
  .dossier-commands {
    gap: 5px;
  }
}
</style>
