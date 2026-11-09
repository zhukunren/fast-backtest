<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown, Clock3, RefreshCw } from '@lucide/vue'
import UserFacingMessage from './UserFacingMessage.vue'
import {
  cacheExportTaskMessage,
  cacheExportTaskPercent,
  cacheExportTaskStatus,
  type CacheExportTask,
  type CacheExportTaskStatus,
} from '../utils/cacheExportTask'

const props = withDefaults(defineProps<{ task: CacheExportTask; compact?: boolean }>(), { compact: false })
const emit = defineEmits<{ refresh: [] }>()
const status = computed(() => cacheExportTaskStatus(props.task))
const percent = computed(() => cacheExportTaskPercent(props.task))
const message = computed(() => cacheExportTaskMessage(props.task))
const active = computed(() => ['pending', 'queued', 'running', 'cancelling'].includes(status.value))
const labels: Record<CacheExportTaskStatus, string> = {
  pending: '获取进度中',
  queued: '排队中',
  running: '回测并导出中',
  cancelling: '取消中',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消',
  unavailable: '记录不可用',
}
const count = computed(() => {
  const { completed, total } = props.task.progress || {}
  return Number.isInteger(total) && Number(total) > 0
    ? `已完成 ${Number.isInteger(completed) && Number(completed) >= 0 ? completed : 0} / ${total} 个策略`
    : ''
})
const elapsed = computed(() => {
  const progress = props.task.progress
  return duration(progress?.elapsed_sec ?? progress?.task_age_sec)
})
const results = computed(() => {
  const items = props.task.progress?.results
  return Array.isArray(items) ? items.filter((result) => result && typeof result === 'object') : []
})

function duration(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? `${value.toFixed(1)} 秒` : ''
}
function timestamp(value: number | string | undefined): string {
  const seconds = Number(value)
  if (!Number.isFinite(seconds) || seconds <= 0) return '—'
  const date = new Date(seconds * 1000)
  return Number.isFinite(date.getTime())
    ? date.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
    : '—'
}
function resultLabel(value: string | undefined): string {
  const key = String(value || '')
    .trim()
    .toLowerCase()
  const resultLabels: Record<string, string> = {
    completed: '缓存已导出',
    cached: '缓存可用',
    no_signal: '已完成，无交易信号',
    failed: '失败',
    config_failed: '配置验证失败',
    error: '执行错误',
    cancelled: '已取消',
  }
  return resultLabels[key] || '结果未确认'
}
</script>

<template>
  <section
    class="cache-export-task-panel"
    :class="[`cache-task-${status}`, { 'is-compact': compact }]"
    aria-label="缓存导出任务"
    :aria-busy="active"
  >
    <header class="cache-task-heading">
      <h4>{{ status === 'unavailable' ? '任务记录不可用' : '缓存导出任务' }}</h4>
      <span class="cache-task-status"><i :class="{ 'is-active': active }"></i>{{ labels[status] }}</span>
    </header>
    <p class="cache-task-message" aria-live="polite">{{ message }}</p>
    <div v-if="count || elapsed" class="cache-task-meta">
      <span v-if="count">{{ count }}</span>
      <span v-if="elapsed"><Clock3 :size="12" />耗时 {{ elapsed }}</span>
      <strong v-if="percent != null">{{ Math.round(percent) }}%</strong>
    </div>
    <div
      v-if="status !== 'unavailable'"
      class="cache-task-progress"
      :class="{ 'is-indeterminate': active && percent == null }"
      role="progressbar"
      aria-label="缓存导出任务进度"
      :aria-valuenow="percent ?? undefined"
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-valuetext="percent == null ? labels[status] : `${Math.round(percent)}%`"
    >
      <span :style="percent == null ? undefined : { width: `${percent}%` }"></span>
    </div>
    <div v-if="task.syncError" class="cache-task-sync-error" role="status">
      <strong>状态同步失败</strong>
      <UserFacingMessage :message="task.syncError" fallback="暂时无法获取最新进度，请重试。" />
    </div>
    <details class="cache-task-details">
      <summary><span>任务详情</span><ChevronDown :size="14" /></summary>
      <dl class="cache-task-fields">
        <div>
          <dt>任务 ID</dt>
          <dd class="cache-task-id">{{ task.taskId }}</dd>
        </div>
        <div>
          <dt>策略</dt>
          <dd>{{ task.strategyName }}</dd>
        </div>
        <div>
          <dt>提交时间</dt>
          <dd>{{ timestamp(task.progress?.queued_at || task.progress?.start_time) }}</dd>
        </div>
        <div>
          <dt>最近更新</dt>
          <dd>{{ timestamp(task.progress?.updated_at) }}</dd>
        </div>
        <div v-if="task.progress?.finished_at">
          <dt>结束时间</dt>
          <dd>{{ timestamp(task.progress.finished_at) }}</dd>
        </div>
      </dl>
      <div v-if="task.progress?.error" class="cache-task-error" role="status">
        <strong>任务说明</strong>
        <UserFacingMessage :message="task.progress.error" fallback="任务执行失败，请查看技术详情或重新发起任务。" />
      </div>
      <ol v-if="results.length" class="cache-task-results" aria-label="策略执行结果">
        <li v-for="(result, index) in results" :key="`${result.name || result.module || index}-${index}`">
          <div class="cache-result-heading">
            <strong>{{ result.name || task.strategyName }}</strong>
            <span>{{ result.error ? '失败' : resultLabel(result.status) }}</span>
          </div>
          <p v-if="duration(result.duration_sec)" class="cache-result-duration">
            耗时 {{ duration(result.duration_sec) }}
          </p>
          <p v-if="result.module" class="cache-result-module">模块 {{ result.module }}</p>
          <UserFacingMessage v-if="result.error" :message="result.error" fallback="策略执行失败，请查看技术详情。" />
        </li>
      </ol>
      <p v-else class="cache-task-empty">{{ active ? '执行结果将在任务结束后显示。' : '暂无策略执行结果。' }}</p>
    </details>
    <button type="button" class="cache-task-refresh" @click="emit('refresh')">
      <RefreshCw :size="13" />刷新任务状态
    </button>
  </section>
</template>

<style scoped>
.cache-export-task-panel {
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-sm);
  background: var(--ui-surface-subtle);
  color: var(--ui-text);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.cache-task-heading,
.cache-task-meta,
.cache-result-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.cache-task-heading {
  justify-content: space-between;
}
.cache-task-heading h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 650;
}
.cache-task-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ui-text-muted);
  font-size: 11px;
}
.cache-task-status i {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  border-radius: 50%;
  background: currentColor;
}
.cache-task-status i.is-active {
  box-shadow: 0 0 0 3px var(--ui-primary-soft);
}
.cache-task-running .cache-task-status,
.cache-task-queued .cache-task-status {
  color: var(--ui-accent);
}
.cache-task-completed .cache-task-status {
  color: var(--ui-success);
}
.cache-task-failed .cache-task-status,
.cache-task-unavailable .cache-task-status {
  color: var(--ui-danger);
}
.cache-task-message {
  margin: 10px 0 8px;
  color: var(--ui-text-muted);
}
.cache-task-meta {
  color: var(--ui-text-muted);
  font-size: 11px;
}
.cache-task-meta > span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.cache-task-meta > strong {
  margin-left: auto;
  color: var(--ui-text);
  font-weight: 600;
}
.cache-task-progress {
  height: 5px;
  margin-top: 10px;
  overflow: hidden;
  border-radius: var(--ui-radius-pill);
  background: var(--ui-border);
}
.cache-task-progress > span {
  display: block;
  height: 100%;
  width: 0;
  border-radius: inherit;
  background: var(--ui-accent);
  transition: width 0.2s ease;
}
.cache-task-completed .cache-task-progress > span {
  background: var(--ui-success);
}
.cache-task-failed .cache-task-progress > span {
  background: var(--ui-danger);
}
.cache-task-progress.is-indeterminate > span {
  width: 35%;
  animation: cache-task-progress 1.5s ease-in-out infinite;
}
.cache-task-sync-error,
.cache-task-error {
  display: grid;
  gap: 4px;
  margin-top: 12px;
  padding: 10px;
  border-radius: var(--ui-radius-xs);
  background: var(--ui-warning-soft);
  color: var(--ui-warning);
}
.cache-task-error {
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}
.cache-task-details {
  margin-top: 12px;
  border-top: 1px solid var(--ui-border);
}
.cache-task-details > summary {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 0;
  color: var(--ui-text-muted);
  cursor: pointer;
  list-style: none;
}
.cache-task-details > summary::-webkit-details-marker {
  display: none;
}
.cache-task-details[open] > summary svg {
  transform: rotate(180deg);
}
.cache-task-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
  margin: 2px 0 12px;
}
.cache-task-fields > div {
  min-width: 0;
}
.cache-task-fields dt {
  color: var(--ui-text-faint);
  font-size: 11px;
}
.cache-task-fields dd {
  margin: 2px 0 0;
}
.cache-task-fields > div:first-child {
  grid-column: 1 / -1;
}
.cache-task-id,
.cache-result-module {
  font-family: var(--ui-font-mono);
  font-size: 11px;
}
.cache-task-results {
  list-style: none;
  display: grid;
  gap: 8px;
  padding: 0;
  margin: 12px 0;
}
.cache-task-results > li {
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-xs);
  background: var(--ui-surface);
}
.cache-result-heading {
  justify-content: space-between;
  align-items: flex-start;
  gap: 4px 10px;
}
.cache-result-heading > strong {
  min-width: 0;
  font-size: 12px;
  font-weight: 600;
}
.cache-result-heading > span,
.cache-result-duration,
.cache-result-module,
.cache-task-empty {
  color: var(--ui-text-muted);
  font-size: 11px;
}
.cache-result-duration,
.cache-result-module {
  margin: 4px 0;
}
.cache-task-refresh {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 30px;
  padding: 4px 8px;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-xs);
  background: var(--ui-surface);
  color: var(--ui-text-muted);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
}
.cache-task-refresh:hover {
  background: var(--ui-surface-hover);
  border-color: var(--ui-border-strong);
  color: var(--ui-text);
}
.cache-task-refresh:focus-visible,
.cache-task-details > summary:focus-visible {
  outline: 2px solid var(--ui-accent);
  outline-offset: 3px;
}
.is-compact {
  padding: 12px;
}
.is-compact .cache-task-fields {
  grid-template-columns: minmax(0, 1fr);
}
@keyframes cache-task-progress {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(390%);
  }
}
@media (prefers-reduced-motion: reduce) {
  .cache-task-progress > span {
    transition: none;
  }
  .cache-task-progress.is-indeterminate > span {
    animation: none;
    width: 100%;
    opacity: 0.5;
  }
}
@media (max-width: 540px) {
  .cache-export-task-panel {
    padding: 12px;
  }
  .cache-task-fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
