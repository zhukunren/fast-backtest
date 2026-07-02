<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{
  message: string
  type?: 'success' | 'error' | 'warning' | 'info'
  duration?: number
  show: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

const visible = ref(false)

watch(() => props.show, (newVal) => {
  if (newVal) {
    visible.value = true
    if (props.duration !== 0) {
      setTimeout(() => {
        handleClose()
      }, props.duration || 3000)
    }
  }
})

function handleClose() {
  visible.value = false
  setTimeout(() => {
    emit('close')
  }, 300)
}

const iconMap = {
  success: '✓',
  error: '✕',
  warning: '⚠',
  info: 'ℹ'
}
</script>

<template>
  <Transition name="toast">
    <div v-if="visible" class="toast" :class="`toast-${type || 'info'}`" @click="handleClose">
      <span class="toast-icon">{{ iconMap[type || 'info'] }}</span>
      <span class="toast-message">{{ message }}</span>
      <button class="toast-close" type="button" @click.stop="handleClose">✕</button>
    </div>
  </Transition>
</template>

<style scoped>
.toast {
  position: fixed;
  top: 24px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 9999;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
  border-radius: 12px;
  background: #FFFFFF;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.12);
  border: 1px solid #E2E8F0;
  min-width: 320px;
  max-width: 500px;
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.toast:hover {
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.15);
}

.toast-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  font-size: 14px;
  font-weight: 700;
  flex-shrink: 0;
}

.toast-message {
  flex: 1;
  font-size: 15px;
  color: #0F172A;
  line-height: 1.5;
}

.toast-close {
  width: 20px;
  height: 20px;
  border: none;
  background: transparent;
  color: #94A3B8;
  font-size: 16px;
  cursor: pointer;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.2s;
  flex-shrink: 0;
}

.toast-close:hover {
  background: rgba(0, 0, 0, 0.05);
  color: #475569;
}

/* 成功 */
.toast-success {
  border-color: #10B981;
}

.toast-success .toast-icon {
  background: rgba(16, 185, 129, 0.1);
  color: #10B981;
}

/* 错误 */
.toast-error {
  border-color: #EF4444;
}

.toast-error .toast-icon {
  background: rgba(239, 68, 68, 0.1);
  color: #EF4444;
}

/* 警告 */
.toast-warning {
  border-color: #F59E0B;
}

.toast-warning .toast-icon {
  background: rgba(245, 158, 11, 0.1);
  color: #F59E0B;
}

/* 信息 */
.toast-info {
  border-color: #2563EB;
}

.toast-info .toast-icon {
  background: rgba(37, 99, 235, 0.1);
  color: #2563EB;
}

/* 过渡动画 */
.toast-enter-active,
.toast-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.toast-enter-from {
  opacity: 0;
  transform: translateX(-50%) translateY(-20px);
}

.toast-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(-20px);
}
</style>
