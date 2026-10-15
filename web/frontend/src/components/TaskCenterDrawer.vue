<script setup lang="ts">
import UserFacingMessage from './UserFacingMessage.vue'
import CacheExportTaskPanel from './CacheExportTaskPanel.vue'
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
  if (!timestamp) return ''
  const date = new Date(timestamp)
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}:${String(date.getSeconds()).padStart(2, '0')}`
}
</script>

<template>
  <div class="task-center-container">
    <button
      class="task-center-trigger"
      :class="{ 'is-running': isBacktestRunning }"
      type="button"
      :aria-expanded="isTaskDrawerOpen"
      aria-label="回测任务中心"
      title="回测任务中心"
      @click="toggleTaskDrawer"
    >
      <Loader2 v-if="isBacktestRunning" class="task-spinner" :size="15" aria-hidden="true" />
      <Clock v-else :size="15" aria-hidden="true" />
      <span class="task-trigger-text">
        <template v-if="isBacktestRunning">
          {{ currentBacktestTask?.cacheExport ? '导出中' : '回测中' }}
          <span v-if="currentBacktestTask?.percent != null">{{ currentBacktestTask.percent }}%</span>
        </template>
        <template v-else>任务</template>
      </span>
      <span v-if="isBacktestRunning" class="task-status-dot" aria-hidden="true"></span>
    </button>

    <!-- 任务抽屉浮层 -->
    <div v-if="isTaskDrawerOpen" class="task-drawer-backdrop" @click="setTaskDrawerOpen(false)"></div>
    <aside v-if="isTaskDrawerOpen" class="task-drawer-panel" aria-label="回测任务中心面板">
      <header class="task-drawer-header">
        <div class="task-drawer-title">
          <Clock :size="16" aria-hidden="true" />
          <strong>回测任务中心</strong>
        </div>
        <button class="task-close-btn" type="button" aria-label="关闭任务中心" @click="setTaskDrawerOpen(false)">
          <X :size="16" aria-hidden="true" />
        </button>
      </header>

      <div class="task-drawer-body">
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
                <CheckCircle2 v-else-if="currentBacktestTask.status === 'completed'" class="icon-success" :size="16" />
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

        <div v-else class="task-empty-current">
          <PlayCircle :size="24" aria-hidden="true" />
          <p>当前没有正在运行的回测任务</p>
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
                <CacheExportTaskPanel :task="task.cacheExport" compact @refresh="refreshCacheExportTaskById(task.id)" />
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
  background: rgba(0, 0, 0, 0.3);
  z-index: 1000;
}

.task-drawer-panel {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  width: 360px;
  max-width: 90vw;
  background: var(--ui-surface);
  border-left: 1px solid var(--ui-border);
  box-shadow: var(--ui-shadow-overlay);
  z-index: 1001;
  display: flex;
  flex-direction: column;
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
