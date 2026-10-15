<script setup lang="ts">
defineProps<{ error?: Error }>()

function reload() {
  window.location.reload()
}
</script>

<template>
  <section class="page-load-state" :role="error ? 'alert' : 'status'" aria-live="polite">
    <h1>{{ error ? '页面加载失败' : '正在加载页面…' }}</h1>
    <p>{{ error ? '连接可能暂时中断，请重新加载页面。已保存的研究记录仍会保留。' : '正在准备研究工作台，请稍候。' }}</p>
    <button v-if="error" type="button" @click="reload">重新加载页面</button>
  </section>
</template>

<style scoped>
.page-load-state {
  padding: 64px 24px;
  text-align: center;
  color: var(--ui-text);
}
h1 {
  font-size: 20px;
}
p {
  color: var(--ui-text-muted);
  line-height: 1.8;
}
button {
  padding: 10px 18px;
  border: 1px solid var(--ui-border);
  border-radius: 8px;
  background: var(--ui-surface);
  color: var(--ui-primary);
  font: inherit;
  cursor: pointer;
}
</style>
