<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'

const props = withDefaults(defineProps<{ message: string; fallback?: string }>(), {
  fallback: '数据暂时不可用，请重试；若仍失败，请联系维护人员。',
})
const expanded = ref(false)
const detailId = `message-details-${useId()}`
const technical = computed(() =>
  /artifact[_ -]?generations?|manifest|sha[-_ ]?256|\bschema\b|v\d+-schema-v\d+|\blease\b|traceback|\b(?:owner|task|generation)[_ -]id\b|[a-f\d]{64}|[a-z]:[\\/]/i.test(
    props.message,
  ),
)
const summary = computed(() => {
  if (!technical.value) return props.message
  if (/lease/i.test(props.message)) return '回测任务已中断，请重新发起回测；若反复出现，请联系维护人员。'
  return props.fallback
})
watch(
  () => props.message,
  () => {
    expanded.value = false
  },
)
</script>

<template>
  <span class="user-facing-message">
    <span>{{ summary }}</span>
    <template v-if="technical">
      <button type="button" :aria-expanded="expanded" :aria-controls="detailId" @click="expanded = !expanded">
        {{ expanded ? '收起技术详情' : '技术详情（排查用）' }}
      </button>
      <span v-if="expanded" :id="detailId" class="message-technical-detail">{{ message }}</span>
    </template>
  </span>
</template>

<style scoped>
.user-facing-message {
  min-width: 0;
  overflow-wrap: anywhere;
}
.user-facing-message > button {
  margin-left: 10px;
  border: 0;
  background: transparent;
  color: var(--ui-text-muted);
  font: inherit;
  font-size: 11px;
  text-decoration: underline;
  cursor: pointer;
}
.message-technical-detail {
  display: block;
  max-height: 180px;
  overflow: auto;
  margin-top: 8px;
  padding: 10px;
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
  font: 11px/1.7 var(--ui-font-mono);
  white-space: pre-wrap;
}
</style>
