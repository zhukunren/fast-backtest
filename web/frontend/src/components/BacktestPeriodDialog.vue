<script setup lang="ts">
import WorkspaceDialogHeading from './WorkspaceDialogHeading.vue'
import UserFacingMessage from './UserFacingMessage.vue'
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Play, X } from '@lucide/vue'

const props = defineProps<{
  open: boolean
  title: string
  start?: string
  end?: string
  pending: boolean
  error?: string
  requireDates?: boolean
}>()
const emit = defineEmits<{ close: []; submit: [dates: { start_time?: string; end_time?: string }] }>()
const panel = ref<HTMLElement | null>(null),
  first = ref<HTMLInputElement | null>(null)
const startDate = ref(''),
  endDate = ref(''),
  validation = ref('')
let returnFocus: HTMLElement | null = null
let previousOverflow = ''
function calendar(value = '') {
  return /^\d{8}$/.test(value)
    ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6)}`
    : /^\d{4}-\d{2}-\d{2}$/.test(value)
      ? value
      : ''
}
watch(
  () => props.open,
  async (open) => {
    if (open) {
      startDate.value = calendar(props.start)
      endDate.value = calendar(props.end)
      validation.value = ''
      returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      await nextTick()
      first.value?.focus()
    } else {
      document.body.style.overflow = previousOverflow
      if (returnFocus?.isConnected) returnFocus.focus()
    }
  },
)
onBeforeUnmount(() => {
  if (props.open) document.body.style.overflow = previousOverflow
})
function submit() {
  if (props.pending) return
  const start = startDate.value || calendar(props.start),
    end = endDate.value || calendar(props.end)
  if (props.requireDates && (!start || !end)) {
    validation.value = '请填写所有策略共同使用的起止日期。'
    return
  }
  if (start && end && start > end) {
    validation.value = '起始日期不能晚于截止日期。'
    return
  }
  validation.value = ''
  emit('submit', {
    ...(startDate.value ? { start_time: startDate.value.replaceAll('-', '') } : {}),
    ...(endDate.value ? { end_time: endDate.value.replaceAll('-', '') } : {}),
  })
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && !props.pending) {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab') return
  const nodes = Array.from(
    panel.value?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)') || [],
  )
  if (event.shiftKey && document.activeElement === nodes[0]) {
    event.preventDefault()
    nodes.at(-1)?.focus()
  } else if (!event.shiftKey && document.activeElement === nodes.at(-1)) {
    event.preventDefault()
    nodes[0]?.focus()
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="backtest-dialog-backdrop" @mousedown.self="!pending && emit('close')">
      <form
        ref="panel"
        class="backtest-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="detail-run-title"
        @submit.prevent="submit"
        @keydown="keydown"
      >
        <WorkspaceDialogHeading
          caption="回测区间"
          :title="'回测 ' + title"
          title-id="detail-run-title"
          :icon="Play"
          :description="requireDates ? '所有所选策略将使用相同日期重新回测。' : '日期留空时使用策略配置区间。'"
        >
          <button type="button" aria-label="关闭回测窗口" :disabled="pending" @click="emit('close')">
            <X :size="18" />
          </button>
        </WorkspaceDialogHeading>
        <div class="backtest-dialog-fields">
          <label
            ><span>起始日期</span
            ><input ref="first" v-model="startDate" type="date" :required="requireDates" :disabled="pending" /></label
          ><label
            ><span>截止日期</span><input v-model="endDate" type="date" :required="requireDates" :disabled="pending"
          /></label>
        </div>
        <p v-if="validation || error" class="backtest-dialog-error" role="alert">
          <UserFacingMessage
            :message="validation || error || ''"
            fallback="回测提交失败，请重试；若仍失败，请联系维护人员。"
          />
        </p>
        <footer class="backtest-dialog-actions">
          <button class="dialog-secondary" type="button" :disabled="pending" @click="emit('close')">取消</button
          ><button class="dialog-primary" type="submit" :disabled="pending">
            <Play :size="14" />{{ pending ? '提交中…' : '开始回测' }}
          </button>
        </footer>
      </form>
    </div>
  </Teleport>
</template>
