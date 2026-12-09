<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import {
  workspaceTasks,
  workspaceRunningCount,
  taskNotices,
  dismissTaskNotice,
  forgetWorkspaceTask,
} from '../stores/workspaceTasks'
import UserFacingMessage from './UserFacingMessage.vue'
import CacheExportTaskPanel from './CacheExportTaskPanel.vue'
import { workspaceTaskState } from '../utils/workspaceTaskPresentation'
import { refreshCacheExportTaskById } from '../stores/cacheExportStore'
import { CheckCircle2, Clock, Loader2, PlayCircle, X, XCircle } from '@lucide/vue'
import {
  clearFinishedTask,
  currentBacktestTask,
  isBacktestRunning,
  isTaskDrawerOpen,
  setTaskDrawerOpen,
  taskHistoryList,
  toggleTaskDrawer,
} from '../stores/taskStore'

function formatTime(timestamp?: number): string {
  if (typeof timestamp !== 'number' || !Number.isFinite(timestamp) || timestamp <= 0) return ''
  const date = new Date(timestamp)
  if (!Number.isFinite(date.getTime())) return ''
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}:${String(date.getSeconds()).padStart(2, '0')}`
}
function formatSyncTime(timestamp?: number): string {
  const time = formatTime(timestamp)
  if (!time) return ''
  const date = new Date(timestamp!)
  return `${date.toLocaleDateString('zh-CN')} ${time}`
}
const taskRows = computed(() => workspaceTasks.value.map((task) => ({ task, state: workspaceTaskState(task) })))
const panel = ref<HTMLElement | null>(null)
const closeButton = ref<HTMLButtonElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
let previousFocus: HTMLElement | null = null
let previousOverflow: string | null = null
let background: { element: HTMLElement; inert: boolean }[] = []

function restoreBackground() {
  for (const { element, inert } of background) element.inert = inert
  background = []
  if (previousOverflow !== null) document.body.style.overflow = previousOverflow
  previousOverflow = null
}
function focusableElements() {
  return Array.from(
    panel.value?.querySelectorAll<HTMLElement>(
      'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]',
    ) || [],
  ).filter(
    (element) =>
      !element.closest('[hidden], [inert]') &&
      Array.from(panel.value?.querySelectorAll('details:not([open])') || []).every(
        (details) => !details.contains(element) || details.querySelector('summary') === element,
      ),
  )
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    setTaskDrawerOpen(false)
  } else if (event.key === 'Tab') {
    const elements = focusableElements()
    const first = elements[0],
      last = elements.at(-1)
    if (!first) {
      event.preventDefault()
      panel.value?.focus()
      return
    }
    if (event.shiftKey && (document.activeElement === first || document.activeElement === panel.value)) {
      event.preventDefault()
      last?.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }
}
function keepFocus(event: FocusEvent) {
  if (isTaskDrawerOpen.value && panel.value && !panel.value.contains(event.target as Node)) closeButton.value?.focus()
}
watch(
  isTaskDrawerOpen,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : trigger.value
      if (previousOverflow === null) previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      await nextTick()
      if (!isTaskDrawerOpen.value || !panel.value) return
      background = Array.from(document.body.children)
        .filter((element): element is HTMLElement => element instanceof HTMLElement && !element.contains(panel.value))
        .map((element) => ({ element, inert: Boolean(element.inert) }))
      for (const { element } of background) element.inert = true
      closeButton.value?.focus()
      document.addEventListener('focusin', keepFocus)
    } else {
      document.removeEventListener('focusin', keepFocus)
      restoreBackground()
      const returnTarget = previousFocus
      previousFocus = null
      await nextTick()
      if (!isTaskDrawerOpen.value && returnTarget?.isConnected) returnTarget.focus()
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  document.removeEventListener('focusin', keepFocus)
  restoreBackground()
  setTaskDrawerOpen(false)
})
</script>

<template>
  <div class="task-center-container">
    <button
      ref="trigger"
      class="task-center-trigger"
      :class="{ 'is-running': isBacktestRunning || workspaceRunningCount }"
      type="button"
      :aria-expanded="isTaskDrawerOpen"
      aria-label="研究任务中心"
      title="研究任务中心"
      @click="toggleTaskDrawer"
    >
      <Loader2 v-if="isBacktestRunning || workspaceRunningCount" class="task-spinner" :size="15" aria-hidden="true" />
      <Clock v-else :size="15" aria-hidden="true" />
      <span class="task-trigger-text">
        <template v-if="isBacktestRunning">
          {{ currentBacktestTask?.cacheExport ? '导出中' : '回测中' }}
          <span v-if="currentBacktestTask?.percent != null">{{ currentBacktestTask.percent }}%</span>
        </template>
        <template v-else-if="workspaceRunningCount">{{ workspaceRunningCount }} 项进行中</template>
        <template v-else>任务</template>
      </span>
      <span v-if="isBacktestRunning || workspaceRunningCount" class="task-status-dot" aria-hidden="true"></span>
    </button>

    <Teleport to="body">
      <div v-if="taskNotices.length && !isTaskDrawerOpen" class="workspace-task-notices" aria-live="polite">
        <article v-for="notice in taskNotices" :key="notice.key">
          <strong>{{ notice.title }}</strong>
          <p>{{ notice.message }}</p>
          <a :href="notice.href" target="_self" @click="dismissTaskNotice(notice.key)">查看结果</a>
          <button type="button" aria-label="关闭任务通知" @click="dismissTaskNotice(notice.key)">
            <X :size="15" />
          </button>
        </article>
      </div>
    </Teleport>
    <Teleport to="body">
      <div v-if="isTaskDrawerOpen" class="task-drawer-layer">
        <!-- 任务抽屉浮层 -->
        <div class="task-drawer-backdrop" @click="setTaskDrawerOpen(false)"></div>
        <aside
          ref="panel"
          class="task-drawer-panel"
          role="dialog"
          aria-modal="true"
          aria-labelledby="task-drawer-title"
          aria-label="研究任务中心面板"
          tabindex="-1"
          @keydown.stop="keydown"
        >
          <header class="task-drawer-header">
            <div class="task-drawer-title">
              <Clock :size="16" aria-hidden="true" />
              <strong id="task-drawer-title">研究任务中心</strong>
            </div>
            <button
              ref="closeButton"
              class="task-close-btn"
              type="button"
              aria-label="关闭任务中心"
              @click="setTaskDrawerOpen(false)"
            >
              <X :size="16" aria-hidden="true" />
            </button>
          </header>

          <div class="task-drawer-body">
            <section v-if="workspaceTasks.length" class="workspace-task-list" aria-label="全部研究任务">
              <article v-for="{ task, state } in taskRows" :key="task.key" class="workspace-task-card">
                <div class="workspace-task-heading">
                  <strong>{{
                    { production: '策略生产', backtest: '策略回测', assistant: 'AI 分析' }[task.kind]
                  }}</strong
                  ><span class="workspace-task-badge" :class="`is-${state.tone}`">{{ state.label }}</span>
                </div>
                <a :href="task.href" target="_self" @click="setTaskDrawerOpen(false)">{{ task.title }}</a>
                <p>{{ task.message }}</p>
                <div class="workspace-task-timing">
                  <small
                    >{{ task.kind === 'assistant' ? '已跟踪 ' : '耗时 '
                    }}{{
                      task.elapsed >= 60
                        ? `${Math.floor(task.elapsed / 60)} 分 ${Math.floor(task.elapsed % 60)} 秒`
                        : `${Math.floor(task.elapsed)} 秒`
                    }}</small
                  ><small
                    >最后同步：{{ formatSyncTime(task.lastSynced) || (task.running ? '待同步' : '未记录') }}</small
                  >
                </div>
                <p v-if="task.syncError" class="workspace-task-sync-error" role="status">{{ task.syncError }}</p>
                <div class="workspace-task-actions">
                  <a :href="task.href" target="_self" @click="setTaskDrawerOpen(false)">查看任务</a
                  ><button v-if="!task.running" type="button" @click="forgetWorkspaceTask(task.key)">移除记录</button>
                </div>
              </article>
            </section>
            <!-- 当前运行任务 -->
            <div v-if="currentBacktestTask" class="task-current-card" :class="`status-${currentBacktestTask.status}`">
              <CacheExportTaskPanel
                v-if="currentBacktestTask.cacheExport"
                :task="currentBacktestTask.cacheExport"
                compact
                @refresh="refreshCacheExportTaskById(currentBacktestTask.id)"
              />
              <template v-else>
                <div class="task-card-head">
                  <div class="task-card-title">
                    <Loader2 v-if="currentBacktestTask.status === 'running'" class="task-spinner" :size="16" />
                    <CheckCircle2
                      v-else-if="currentBacktestTask.status === 'completed'"
                      class="icon-success"
                      :size="16"
                    />
                    <XCircle v-else class="icon-danger" :size="16" />
                    <strong>{{ currentBacktestTask.title }}</strong>
                  </div>
                  <span class="task-time">{{ formatTime(currentBacktestTask.startedAt) }}</span>
                </div>

                <div v-if="currentBacktestTask.percent != null" class="task-progress-track">
                  <div class="task-progress-fill" :style="{ width: `${currentBacktestTask.percent}%` }"></div>
                </div>

                <p class="task-card-msg">
                  <UserFacingMessage
                    :message="currentBacktestTask.message || '运行中...'"
                    :fallback="
                      currentBacktestTask.status === 'running'
                        ? '回测正在运行，可稍后查看结果。'
                        : currentBacktestTask.status === 'completed'
                          ? '任务已完成。'
                          : '任务未能完成，请重试；若仍失败，请联系维护人员。'
                    "
                  />
                </p>
              </template>

              <div v-if="currentBacktestTask.status !== 'running'" class="task-card-actions">
                <button class="task-clear-btn" type="button" @click="clearFinishedTask">清除已完成</button>
              </div>
            </div>

            <div v-else-if="!workspaceTasks.length" class="task-empty-current">
              <PlayCircle :size="24" aria-hidden="true" />
              <p>暂无研究任务</p>
              <small>提交回测、策略生产或 AI 分析后，可在这里跟踪进度。</small>
            </div>

            <!-- 历史任务记录 -->
            <div v-if="taskHistoryList.length" class="task-history-section">
              <h4 class="task-history-title">最近任务记录</h4>
              <ul class="task-history-list">
                <li
                  v-for="task in taskHistoryList"
                  :key="task.id"
                  class="task-history-item"
                  :class="`status-${task.status}`"
                >
                  <div class="history-item-top">
                    <span class="history-title">{{ task.title }}</span>
                    <span class="history-badge" :class="task.status">
                      {{
                        task.status === 'running'
                          ? '运行中'
                          : task.status === 'completed'
                            ? '成功'
                            : task.status === 'cancelled'
                              ? '已取消'
                              : '失败'
                      }}
                    </span>
                  </div>
                  <details v-if="task.cacheExport && task.id !== currentBacktestTask?.id" class="history-task-details">
                    <summary>查看导出详情</summary>
                    <CacheExportTaskPanel
                      :task="task.cacheExport"
                      compact
                      @refresh="refreshCacheExportTaskById(task.id)"
                    />
                  </details>
                  <div class="history-item-bottom">
                    <span class="history-msg"
                      ><UserFacingMessage
                        :message="task.message || ''"
                        :fallback="
                          task.status === 'running'
                            ? '回测正在运行，可稍后查看结果。'
                            : task.status === 'completed'
                              ? '任务已完成。'
                              : '任务未能完成，请重试；若仍失败，请联系维护人员。'
                        "
                    /></span>
                    <span class="history-time">{{ formatTime(task.startedAt) }}</span>
                  </div>
                </li>
              </ul>
            </div>
          </div>
        </aside>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.task-center-container {
  position: relative;
  display: inline-block;
}

.task-center-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  background: var(--ui-surface-subtle);
  color: var(--ui-text);
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-sm);
  font-size: 12px;
  cursor: pointer;
  position: relative;
  transition: all var(--ui-transition);
}

.task-center-trigger:hover {
  background: var(--ui-surface-hover);
  border-color: var(--ui-border-strong);
}

.task-center-trigger.is-running {
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
  border-color: var(--ui-primary-border);
}

.task-spinner {
  animation: task-spin 1s linear infinite;
}

@keyframes task-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.task-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ui-primary);
  animation: task-pulse 1.5s ease-in-out infinite;
}

@keyframes task-pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.4;
    transform: scale(1.3);
  }
}

.task-drawer-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(11, 22, 38, 0.38);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  z-index: 1000;
  animation: task-backdrop-in 180ms ease;
}

@keyframes task-backdrop-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

.task-drawer-panel {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  width: 390px;
  max-width: 92vw;
  background: var(--ui-surface);
  border-left: 1px solid var(--ui-border);
  box-shadow: var(--ui-shadow-overlay);
  z-index: 1001;
  display: flex;
  flex-direction: column;
  animation: task-drawer-in 210ms cubic-bezier(0.22, 1, 0.36, 1);
}

@keyframes task-drawer-in {
  from {
    transform: translateX(24px);
    opacity: 0.7;
  }
  to {
    transform: translateX(0);
    opacity: 1;
  }
}

.task-drawer-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
  border-bottom: 1px solid var(--ui-border);
}

.task-drawer-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: var(--ui-text);
}

.task-close-btn {
  min-width: 36px;
  min-height: 36px;
  border: none;
  background: transparent;
  color: var(--ui-text-muted);
  cursor: pointer;
  padding: 4px;
  border-radius: var(--ui-radius-xs);
}

.task-close-btn:hover {
  background: var(--ui-surface-hover);
  color: var(--ui-text);
}

.task-drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.task-current-card {
  padding: 14px;
  border-radius: var(--ui-radius-md);
  border: 1px solid var(--ui-border);
  background: var(--ui-surface-subtle);
}

.task-current-card.status-running {
  border-color: var(--ui-primary-border);
  background: var(--ui-primary-soft);
}

.task-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.task-card-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--ui-text);
}

.task-time {
  font-size: 11px;
  color: var(--ui-text-muted);
}

.task-progress-track {
  height: 6px;
  background: var(--ui-border);
  border-radius: 999px;
  overflow: hidden;
  margin: 8px 0;
}

.task-progress-fill {
  height: 100%;
  background: var(--ui-primary);
  transition: width 300ms ease;
}

.task-card-msg {
  font-size: 12px;
  color: var(--ui-text-muted);
  margin: 4px 0 0;
}

.task-card-actions {
  margin-top: 10px;
  display: flex;
  justify-content: flex-end;
}

.task-clear-btn {
  font-size: 11px;
  padding: 3px 8px;
  background: var(--ui-surface);
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-xs);
  color: var(--ui-text-muted);
  cursor: pointer;
}

.task-empty-current {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px 12px;
  color: var(--ui-text-muted);
  font-size: 12px;
  text-align: center;
  gap: 8px;
  border: 1px dashed var(--ui-border);
  border-radius: var(--ui-radius-md);
}

.task-history-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.task-history-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--ui-text-muted);
  margin: 0;
}

.task-history-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.task-history-item {
  padding: 10px;
  border-radius: var(--ui-radius-sm);
  background: var(--ui-surface-subtle);
  border: 1px solid var(--ui-border-subtle);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.history-item-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.history-title {
  font-size: 12px;
  font-weight: 500;
  color: var(--ui-text);
}

.history-badge {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 999px;
}

.history-badge.completed {
  background: var(--ui-success-soft);
  color: var(--ui-success);
}

.history-badge.failed {
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}

.history-badge.running {
  background: var(--ui-primary-soft);
  color: var(--ui-primary);
}
.history-badge.cancelled {
  background: var(--ui-warning-soft);
  color: var(--ui-warning);
}
.history-task-details summary {
  cursor: pointer;
  color: var(--ui-primary);
  font-size: 11px;
}
.history-task-details > section {
  margin-top: 10px;
}

.history-item-bottom {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--ui-text-faint);
}

.icon-success {
  color: var(--ui-success);
}

.icon-danger {
  color: var(--ui-danger);
}
</style>

<style scoped>
.workspace-task-list {
  display: grid;
  gap: 12px;
  margin-bottom: 16px;
}
.workspace-task-card {
  padding: 14px 16px;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-md);
  background: var(--ui-surface-subtle);
  overflow-wrap: anywhere;
  transition:
    border-color var(--ui-transition),
    background-color var(--ui-transition);
}
.workspace-task-card:hover {
  border-color: var(--ui-border-strong);
}
.workspace-task-heading,
.workspace-task-actions {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}
.workspace-task-heading span,
.workspace-task-card small {
  color: var(--ui-text-muted);
  font-size: 12px;
}
.workspace-task-heading {
  align-items: center;
}
.workspace-task-heading .workspace-task-badge {
  flex-shrink: 0;
  border-radius: var(--ui-radius-pill);
  padding: 2px 9px;
  font-size: 11.5px;
  font-weight: 550;
  background: var(--ui-surface);
  color: var(--ui-text-muted);
}
.workspace-task-heading .is-running {
  color: var(--ui-primary);
  background: var(--ui-primary-soft);
}
.workspace-task-heading :is(.is-waiting, .is-warning) {
  color: var(--ui-warning);
  background: var(--ui-warning-soft);
}
.workspace-task-heading .is-success {
  color: var(--ui-success);
  background: var(--ui-success-soft);
}
.workspace-task-heading .is-danger {
  color: var(--ui-danger);
  background: var(--ui-danger-soft);
}
.workspace-task-timing {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
}
.workspace-task-sync-error {
  color: var(--ui-warning);
}
.task-drawer-panel :is(button, a, summary):focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 3px;
}
@media (pointer: coarse) {
  .task-drawer-panel :is(button, .workspace-task-actions a) {
    min-height: 44px;
  }
  .workspace-task-actions a {
    display: inline-flex;
    align-items: center;
  }
}
@media (max-width: 480px) {
  .task-drawer-panel {
    width: 100%;
    max-width: 100%;
  }
  .task-drawer-body {
    padding-bottom: max(16px, env(safe-area-inset-bottom));
  }
}
.workspace-task-card p {
  margin: 8px 0;
  font-size: 13px;
}
.workspace-task-card a {
  color: var(--ui-primary);
}
.workspace-task-actions {
  margin: 10px 0 0;
  font-size: 13px;
}
.workspace-task-actions button {
  background: none;
  border: 0;
  color: var(--ui-text-muted);
  cursor: pointer;
}
.workspace-task-notices {
  position: fixed;
  bottom: 20px;
  left: 20px;
  z-index: 130;
  display: grid;
  gap: 10px;
  width: min(360px, calc(100vw - 40px));
}
.workspace-task-notices article {
  position: relative;
  padding: 16px 40px 16px 18px;
  background: var(--ui-surface);
  color: var(--ui-text);
  border: 1px solid var(--ui-border);
  border-left: 3px solid var(--ui-primary);
  border-radius: var(--ui-radius-md);
  box-shadow: var(--ui-shadow-raised);
  overflow-wrap: anywhere;
}
.workspace-task-notices p {
  margin: 8px 0;
  font-size: 13px;
}
.workspace-task-notices a {
  color: var(--ui-primary);
}
.workspace-task-notices button {
  position: absolute;
  top: 10px;
  right: 8px;
  background: none;
  border: none;
  color: inherit;
  cursor: pointer;
  min-width: 32px;
  min-height: 32px;
}
</style>
