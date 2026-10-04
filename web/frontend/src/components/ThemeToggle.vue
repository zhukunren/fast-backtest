<script setup lang="ts">
import { Moon, Sun, SunMoon } from '@lucide/vue'
import { computed } from 'vue'
import { isDarkMode, themeMode, toggleTheme } from '../stores/themeStore'

const currentIcon = computed(() => {
  if (themeMode.value === 'auto') return SunMoon
  return isDarkMode.value ? Moon : Sun
})

const labelText = computed(() => {
  if (themeMode.value === 'auto') {
    return isDarkMode.value ? '跟随系统 (暗)' : '跟随系统 (亮)'
  }
  return isDarkMode.value ? '深色模式' : '浅色模式'
})
</script>

<template>
  <button
    class="theme-toggle-btn"
    type="button"
    :title="`切换主题: 当前为${labelText}`"
    :aria-label="`切换主题: 当前为${labelText}`"
    @click="toggleTheme"
  >
    <component :is="currentIcon" :size="16" aria-hidden="true" />
    <span class="theme-label sr-only">{{ labelText }}</span>
  </button>
</template>

<style scoped>
.theme-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  justify-content: center;
  width: 34px;
  height: 34px;
  padding: 0;
  background: var(--ui-surface);
  color: var(--ui-text);
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-sm);
  font-size: 12px;
  cursor: pointer;
  transition:
    background var(--ui-transition),
    border-color var(--ui-transition),
    color var(--ui-transition);
}

.theme-toggle-btn:hover {
  background: var(--ui-surface-hover);
  border-color: var(--ui-border-strong);
}

.theme-toggle-btn:focus-visible {
  outline: none;
  box-shadow: var(--ui-focus-shadow);
}

.theme-label {
  display: inline;
}

@media (max-width: 640px) {
  .theme-label {
    display: none;
  }
}
</style>
