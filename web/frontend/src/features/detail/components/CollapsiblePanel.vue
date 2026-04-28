<script setup lang="ts">
type CollapsibleVariant = 'panel' | 'subsection'

const props = withDefaults(defineProps<{
  title: string
  summary?: string
  modelValue: boolean
  variant?: CollapsibleVariant
}>(), {
  summary: '',
  variant: 'panel',
})

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

function togglePanel() {
  emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <section
    class="collapsible-panel"
    :class="[
      props.variant === 'panel' ? 'panel collapsible-card' : 'detail-subsection collapsible-subsection',
      { 'is-open': props.modelValue },
    ]"
  >
    <button
      class="collapsible-panel-trigger"
      type="button"
      :aria-expanded="props.modelValue"
      @click="togglePanel"
    >
      <span class="collapsible-panel-title-wrap">
        <span class="collapsible-panel-title">{{ title }}</span>
        <span v-if="summary" class="collapsible-panel-summary">{{ summary }}</span>
      </span>
      <span class="collapsible-panel-state">{{ props.modelValue ? '收起' : '展开' }}</span>
    </button>
    <div v-if="props.modelValue" class="collapsible-panel-body">
      <slot />
    </div>
  </section>
</template>
