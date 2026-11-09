<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { useResearchPreferences, type SavedResearchView } from '../stores/researchPreferences'
const props = defineProps<{
  kind: SavedResearchView['kind']
  values: Record<string, string>
  disabled?: boolean
  compact?: boolean
}>()
const emit = defineEmits<{ select: [values: Record<string, string>] }>()
const { views, feedback, saveView, removeView } = useResearchPreferences()
const title = ref(''),
  expanded = ref(false),
  message = ref('')
const label = computed(() => (props.kind === 'filters' ? '筛选' : '对比组合'))
const records = computed(() => views.value.filter((item) => item.kind === props.kind))
const root = ref<HTMLElement | null>(null)
const toggle = ref<HTMLButtonElement | null>(null)
const contentId = useId()
function close() {
  expanded.value = false
  toggle.value?.focus()
}
function select(values: Record<string, string>) {
  emit('select', values)
  if (props.compact) close()
}
function outside(event: PointerEvent) {
  if (props.compact && event.target instanceof Node && !root.value?.contains(event.target)) expanded.value = false
}
onMounted(() => document.addEventListener('pointerdown', outside))
onBeforeUnmount(() => document.removeEventListener('pointerdown', outside))
function save() {
  if (!title.value.trim() || props.disabled) return
  saveView(props.kind, title.value, props.values)
  message.value = feedback.value || `已保存“${title.value.trim()}”`
  title.value = ''
}
</script>
<template>
  <section
    ref="root"
    class="saved-research"
    :class="{ 'is-compact': compact }"
    :aria-label="`保存的${label}`"
    @keydown.esc.stop.prevent="close"
  >
    <button
      ref="toggle"
      class="saved-research-toggle"
      type="button"
      :aria-expanded="expanded"
      :aria-controls="contentId"
      @click="expanded = !expanded"
    >
      {{ compact ? `保存${label}` : `保存与恢复${label}` }}<span v-if="records.length"> · {{ records.length }}</span>
    </button>
    <div v-if="expanded" :id="contentId" class="saved-research-content">
      <form @submit.prevent="save">
        <label
          >{{ label }}名称<input
            v-model="title"
            maxlength="60"
            :placeholder="kind === 'filters' ? '例如：趋势策略观察' : '例如：动量与低波动'" /></label
        ><button type="submit" :disabled="disabled || !title.trim()">保存当前{{ label }}</button>
      </form>
      <p class="saved-research-hint">保存在本浏览器；相同名称会更新原记录。</p>
      <ul v-if="records.length">
        <li v-for="record in records" :key="record.id">
          <button type="button" @click="select(record.values)">{{ record.title }}</button
          ><button type="button" :aria-label="`删除保存的${label}：${record.title}`" @click="removeView(record.id)">
            删除
          </button>
        </li>
      </ul>
      <p v-else>尚未保存{{ label }}</p>
      <p v-if="message || feedback" role="status">{{ feedback || message }}</p>
    </div>
  </section>
</template>
<style scoped>
.saved-research {
  margin: 10px 0;
  font-size: 13px;
}
.saved-research button {
  cursor: pointer;
  background: var(--ui-surface);
  border: 1px solid var(--ui-border);
  border-radius: 5px;
  padding: 7px 10px;
  color: var(--ui-text);
}
.saved-research button:disabled {
  cursor: default;
  opacity: 0.5;
}
.saved-research-toggle {
  color: var(--ui-primary) !important;
}
.saved-research-content {
  padding: 12px;
  margin-top: 8px;
  border: 1px solid var(--ui-border);
  border-radius: 6px;
}
.saved-research form,
.saved-research label {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.saved-research input {
  padding: 7px 10px;
  border: 1px solid var(--ui-border);
  border-radius: 5px;
  background: var(--ui-surface);
  color: var(--ui-text);
  max-width: 100%;
  min-width: 0;
}
.saved-research ul {
  list-style: none;
  padding: 0;
  margin: 10px 0 0;
  display: grid;
  gap: 8px;
}
.saved-research li {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.saved-research li button:first-child {
  text-align: left;
  overflow-wrap: anywhere;
}
.saved-research-hint {
  color: var(--ui-text-muted);
  font-size: 12px;
}
.saved-research.is-compact {
  position: relative;
  margin: 0;
}
.is-compact .saved-research-toggle {
  min-height: 36px;
  white-space: nowrap;
}
.is-compact .saved-research-content {
  position: absolute;
  right: 0;
  top: 100%;
  z-index: 30;
  width: min(380px, calc(100vw - 48px));
  max-height: min(480px, 65vh);
  overflow-y: auto;
  background: var(--ui-surface);
  box-shadow: var(--ui-shadow-raised);
}
@media (max-width: 760px) {
  .saved-research.is-compact {
    position: static;
  }
  .is-compact .saved-research-content {
    width: 100%;
    max-width: 100%;
  }
  .saved-research button,
  .saved-research input {
    min-height: 44px;
  }
  .saved-research label {
    width: 100%;
  }
  .saved-research input {
    flex: 1;
  }
}
</style>
