<script setup lang="ts">
withDefaults(defineProps<{
  title: string
  description?: string
  context?: string
}>(), {
  description: '',
  context: '',
})
</script>

<template>
  <header class="detail-section-head">
    <div class="detail-section-heading">
      <span class="detail-section-icon" aria-hidden="true">
        <slot name="icon" />
      </span>
      <div class="detail-section-copy">
        <h2>{{ title }}</h2>
        <p v-if="description" class="panel-note">{{ description }}</p>
      </div>
    </div>
    <div v-if="$slots.actions || context" class="detail-section-actions">
      <slot name="actions" />
      <span v-if="context" class="section-context-chip">{{ context }}</span>
    </div>
  </header>
</template>
