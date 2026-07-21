<script setup lang="ts">
import {
  CheckCircle2,
  Database,
  FileCode2,
  RefreshCw,
  RotateCw,
  Trash2,
  UploadCloud,
  XCircle,
} from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  deleteStrategy,
  fetchMarketUpdateStatus,
  startMarketUpdate,
  uploadStrategy,
  type AdminMarketUpdateProgress,
  type AdminMarketUpdateResult,
} from '../../api/admin'
import { fetchLibraryCatalog } from '../../api/library'
import type { LibraryCatalogResponse, StrategyLibraryItem } from '../../types/library'

const loadingCatalog = ref(true)
const catalogError = ref('')
const catalog = ref<LibraryCatalogResponse | null>(null)
const strategySearch = ref('')
const deletingName = ref('')
const deleteMessage = ref('')
const deleteError = ref('')

const fileInput = ref<HTMLInputElement | null>(null)
const uploadFile = ref<File | null>(null)
const uploadName = ref('')
const uploadTitle = ref('')
const uploadStartDate = ref('2024-01-01')
const uploadEndDate = ref('2026-12-31')
const uploadOverwrite = ref(false)
const uploading = ref(false)
const uploadMessage = ref('')
const uploadError = ref('')

const updateStartDate = ref(dateInputFromOffset(-7))
const updateEndDate = ref(dateInputFromOffset(0))
const updateStock = ref(true)
const updateIndex = ref(true)
const updateEtf = ref(false)
const updateRebuildPanel = ref(true)
const updateDryRun = ref(false)
const updateMaxWorkers = ref(2)
const updateCodes = ref('')
const updateSymbolType = ref<'stock' | 'index' | 'etf'>('stock')
const updateSubmitting = ref(false)
const updateError = ref('')
const marketProgress = ref<AdminMarketUpdateProgress>({ running: false, total: 0, completed: 0, results: [] })

let marketPollTimer: number | null = null

const items = computed<StrategyLibraryItem[]>(() => catalog.value?.items ?? [])
const filteredItems = computed(() => {
  const query = strategySearch.value.trim().toLowerCase()
  if (!query) return items.value
  return items.value.filter((item) => [
    item.name,
    item.title,
    item.summary,
    item.status_label,
  ].join(' ').toLowerCase().includes(query))
})
const updateRunning = computed(() => marketProgress.value.running || updateSubmitting.value)
const marketResults = computed(() => marketProgress.value.results ?? [])
const marketPercent = computed(() => {
  const total = Number(marketProgress.value.total || 0)
  const completed = Number(marketProgress.value.completed || 0)
  return total ? Math.min(100, Math.max(0, (completed / total) * 100)) : 0
})
const marketStatusText = computed(() => {
  if (marketProgress.value.running) {
    const current = String(marketProgress.value.current || '').trim()
    const completed = Number(marketProgress.value.completed || 0)
    const total = Number(marketProgress.value.total || 0)
    return current ? `${completed}/${total} · ${current}` : `${completed}/${total}`
  }
  const failed = marketResults.value.filter(item => item.status === 'failed').length
  if (failed) return `完成，${failed} 项失败`
  if (marketResults.value.length) return '完成'
  return '空闲'
})
const canStartMarketUpdate = computed(() => {
  const hasCodes = Boolean(updateCodes.value.trim())
  const hasType = updateStock.value || updateIndex.value || updateEtf.value || hasCodes
  return !updateRunning.value && hasType && Boolean(updateStartDate.value && updateEndDate.value)
})

function dateInputFromOffset(offsetDays: number): string {
  const date = new Date()
  date.setDate(date.getDate() + offsetDays)
  const shifted = new Date(date.getTime() - date.getTimezoneOffset() * 60000)
  return shifted.toISOString().slice(0, 10)
}

function normalizeDate(value: string): string {
  return String(value || '').trim().replaceAll('-', '')
}

function responseError(data: { error?: string } | null | undefined, fallback: string): string {
  return String(data?.error || fallback)
}

function titleFor(item: StrategyLibraryItem): string {
  return item.title || item.name
}

function formatDate(value?: string | null): string {
  const text = String(value || '').trim()
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return text ? text.replace('T', ' ').slice(0, 10) : '-'
}

function formatPercent(value?: number | null, showSign = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  const sign = showSign && value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}%`
}

function formatBytes(value?: number | null): string {
  const size = Number(value || 0)
  if (!Number.isFinite(size) || size <= 0) return '-'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(2)} MB`
}

function statusClass(value?: string): string {
  const status = String(value || '').toLowerCase()
  if (status === 'completed' || status === 'cached') return 'is-ready'
  if (status === 'failed' || status === 'config_failed' || status === 'error') return 'is-failed'
  if (status === 'no_signal') return 'is-warning'
  return 'is-idle'
}

function resultStatusClass(result: AdminMarketUpdateResult): string {
  const status = String(result.status || '').toLowerCase()
  if (status === 'completed') return 'is-ready'
  if (status === 'failed') return 'is-failed'
  if (status === 'skipped') return 'is-warning'
  return 'is-idle'
}

function resultStatusLabel(result: AdminMarketUpdateResult): string {
  const status = String(result.status || '').toLowerCase()
  if (status === 'completed') return '完成'
  if (status === 'failed') return '失败'
  if (status === 'skipped') return '跳过'
  return status || '待处理'
}

function resultOutput(result: AdminMarketUpdateResult): string {
  return String(result.stderr_tail || result.stdout_tail || '').trim()
}

function inferUploadName(file: File): string {
  return file.name.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 80)
}

function onUploadFileChange(event: Event) {
  const input = event.target instanceof HTMLInputElement ? event.target : null
  const file = input?.files?.[0] ?? null
  uploadFile.value = file
  uploadError.value = ''
  uploadMessage.value = ''
  if (file && !uploadName.value.trim()) uploadName.value = inferUploadName(file)
}

async function loadCatalog() {
  loadingCatalog.value = true
  catalogError.value = ''
  try {
    catalog.value = await fetchLibraryCatalog()
  } catch (reason) {
    catalogError.value = reason instanceof Error ? reason.message : String(reason)
  } finally {
    loadingCatalog.value = false
  }
}

async function submitUpload() {
  if (uploading.value) return
  uploadError.value = ''
  uploadMessage.value = ''
  if (!uploadFile.value) {
    uploadError.value = '请选择 .py 或 .zip 文件。'
    return
  }
  if (normalizeDate(uploadStartDate.value) > normalizeDate(uploadEndDate.value)) {
    uploadError.value = '回测起始日期不能晚于截止日期。'
    return
  }

  const form = new FormData()
  form.append('file', uploadFile.value)
  form.append('strategy_name', uploadName.value.trim())
  form.append('title', uploadTitle.value.trim())
  form.append('start_time', normalizeDate(uploadStartDate.value))
  form.append('end_time', normalizeDate(uploadEndDate.value))
  form.append('overwrite', uploadOverwrite.value ? '1' : '0')

  uploading.value = true
  try {
    const response = await uploadStrategy(form)
    if (!response.ok || !response.data?.strategy) {
      uploadError.value = responseError(response.data, '策略上传失败。')
      return
    }
    const strategy = response.data.strategy
    uploadMessage.value = `${strategy.name} 已上传，${strategy.file_count} 个文件，${formatBytes(strategy.size_bytes)}。`
    uploadFile.value = null
    if (fileInput.value) fileInput.value.value = ''
    await loadCatalog()
  } catch (reason) {
    uploadError.value = reason instanceof Error ? reason.message : '策略上传失败。'
  } finally {
    uploading.value = false
  }
}

async function confirmDelete(item: StrategyLibraryItem) {
  if (deletingName.value) return
  const label = titleFor(item)
  if (!window.confirm(`删除策略 ${label}（${item.name}）？`)) return
  deleteMessage.value = ''
  deleteError.value = ''
  deletingName.value = item.name
  try {
    const response = await deleteStrategy(item.name)
    if (!response.ok || !response.data?.deleted) {
      deleteError.value = responseError(response.data, '策略删除失败。')
      return
    }
    deleteMessage.value = `${item.name} 已删除。`
    await loadCatalog()
  } catch (reason) {
    deleteError.value = reason instanceof Error ? reason.message : '策略删除失败。'
  } finally {
    deletingName.value = ''
  }
}

async function syncMarketStatus() {
  try {
    const progress = await fetchMarketUpdateStatus()
    const wasRunning = marketProgress.value.running
    marketProgress.value = progress
    if (progress.running) {
      ensureMarketPolling()
    } else if (wasRunning) {
      stopMarketPolling()
    }
  } catch (reason) {
    updateError.value = reason instanceof Error ? reason.message : '行情状态同步失败。'
  }
}

function ensureMarketPolling() {
  if (marketPollTimer != null) return
  marketPollTimer = window.setInterval(() => {
    void syncMarketStatus()
  }, 2000)
}

function stopMarketPolling() {
  if (marketPollTimer == null) return
  window.clearInterval(marketPollTimer)
  marketPollTimer = null
}

async function submitMarketUpdate() {
  if (!canStartMarketUpdate.value) return
  updateError.value = ''
  if (normalizeDate(updateStartDate.value) > normalizeDate(updateEndDate.value)) {
    updateError.value = '行情更新起始日期不能晚于截止日期。'
    return
  }
  updateSubmitting.value = true
  try {
    const response = await startMarketUpdate({
      start_date: normalizeDate(updateStartDate.value),
      end_date: normalizeDate(updateEndDate.value),
      update_stock: updateStock.value,
      update_index: updateIndex.value,
      update_etf: updateEtf.value,
      rebuild_panel: updateRebuildPanel.value,
      dry_run: updateDryRun.value,
      max_workers: updateMaxWorkers.value,
      symbol_type: updateSymbolType.value,
      codes: updateCodes.value.trim(),
    })
    if (!response.ok || !response.data?.progress) {
      updateError.value = responseError(response.data, '行情更新启动失败。')
      return
    }
    marketProgress.value = response.data.progress
    ensureMarketPolling()
  } catch (reason) {
    updateError.value = reason instanceof Error ? reason.message : '行情更新启动失败。'
  } finally {
    updateSubmitting.value = false
  }
}

onMounted(async () => {
  await Promise.all([loadCatalog(), syncMarketStatus()])
})

onBeforeUnmount(() => {
  stopMarketPolling()
})
</script>

<template>
  <section class="admin-page">
    <header class="admin-header">
      <div>
        <p class="admin-kicker">管理 / 策略库</p>
        <h1>管理后台</h1>
        <p class="admin-meta">{{ items.length }} 个策略 · 行情任务 {{ marketStatusText }}</p>
      </div>
      <div class="admin-header-actions">
        <button class="admin-secondary" type="button" :disabled="loadingCatalog" @click="loadCatalog">
          <RefreshCw :size="15" aria-hidden="true" />
          刷新
        </button>
        <a class="admin-secondary" href="/">返回策略库</a>
      </div>
    </header>

    <section class="admin-summary" aria-label="管理概览">
      <div>
        <span>策略总数</span>
        <strong>{{ catalog?.overview.total ?? '-' }}</strong>
      </div>
      <div>
        <span>已有结果</span>
        <strong>{{ catalog?.overview.cached ?? '-' }}</strong>
      </div>
      <div>
        <span>最近回测</span>
        <strong>{{ formatDate(catalog?.overview.latest_timestamp) }}</strong>
      </div>
      <div>
        <span>行情任务</span>
        <strong>{{ marketStatusText }}</strong>
      </div>
    </section>

    <div class="admin-workspace">
      <section class="admin-panel">
        <header class="admin-panel-head">
          <div class="admin-panel-title">
            <FileCode2 :size="18" aria-hidden="true" />
            <h2>上传策略</h2>
          </div>
        </header>

        <form class="admin-form" @submit.prevent="submitUpload">
          <label class="admin-field">
            <span>策略文件</span>
            <input ref="fileInput" type="file" accept=".py,.zip" :disabled="uploading" @change="onUploadFileChange" />
          </label>

          <div class="admin-field-grid">
            <label class="admin-field">
              <span>策略名称</span>
              <input v-model="uploadName" type="text" maxlength="80" :disabled="uploading" placeholder="strategy_name" />
            </label>
            <label class="admin-field">
              <span>显示标题</span>
              <input v-model="uploadTitle" type="text" :disabled="uploading" placeholder="策略标题" />
            </label>
            <label class="admin-field">
              <span>回测起始</span>
              <input v-model="uploadStartDate" type="date" :disabled="uploading" />
            </label>
            <label class="admin-field">
              <span>回测截止</span>
              <input v-model="uploadEndDate" type="date" :disabled="uploading" />
            </label>
          </div>

          <label class="admin-check">
            <input v-model="uploadOverwrite" type="checkbox" :disabled="uploading" />
            <span>覆盖同名策略</span>
          </label>

          <div class="admin-action-row">
            <button class="admin-primary" type="submit" :disabled="uploading">
              <UploadCloud :size="15" aria-hidden="true" />
              {{ uploading ? '上传中...' : '上传' }}
            </button>
          </div>
          <p v-if="uploadMessage" class="admin-feedback is-success">{{ uploadMessage }}</p>
          <p v-if="uploadError" class="admin-feedback is-danger" role="alert">{{ uploadError }}</p>
        </form>
      </section>

      <section class="admin-panel">
        <header class="admin-panel-head">
          <div class="admin-panel-title">
            <Database :size="18" aria-hidden="true" />
            <h2>更新行情</h2>
          </div>
          <button class="admin-icon-button" type="button" title="同步状态" aria-label="同步行情任务状态" @click="syncMarketStatus">
            <RotateCw :size="15" aria-hidden="true" />
          </button>
        </header>

        <form class="admin-form" @submit.prevent="submitMarketUpdate">
          <div class="admin-field-grid">
            <label class="admin-field">
              <span>起始日期</span>
              <input v-model="updateStartDate" type="date" :disabled="updateRunning" />
            </label>
            <label class="admin-field">
              <span>截止日期</span>
              <input v-model="updateEndDate" type="date" :disabled="updateRunning" />
            </label>
            <label class="admin-field">
              <span>并发数</span>
              <input v-model.number="updateMaxWorkers" type="number" min="1" max="32" :disabled="updateRunning" />
            </label>
            <label class="admin-field">
              <span>指定类型</span>
              <select v-model="updateSymbolType" :disabled="updateRunning">
                <option value="stock">股票</option>
                <option value="index">指数</option>
                <option value="etf">ETF</option>
              </select>
            </label>
          </div>

          <div class="admin-check-grid" aria-label="行情类型">
            <label class="admin-check">
              <input v-model="updateStock" type="checkbox" :disabled="updateRunning || Boolean(updateCodes.trim())" />
              <span>股票</span>
            </label>
            <label class="admin-check">
              <input v-model="updateIndex" type="checkbox" :disabled="updateRunning || Boolean(updateCodes.trim())" />
              <span>指数</span>
            </label>
            <label class="admin-check">
              <input v-model="updateEtf" type="checkbox" :disabled="updateRunning || Boolean(updateCodes.trim())" />
              <span>ETF</span>
            </label>
            <label class="admin-check">
              <input v-model="updateRebuildPanel" type="checkbox" :disabled="updateRunning || updateDryRun" />
              <span>重建缓存</span>
            </label>
            <label class="admin-check">
              <input v-model="updateDryRun" type="checkbox" :disabled="updateRunning" />
              <span>试运行</span>
            </label>
          </div>

          <label class="admin-field">
            <span>指定代码</span>
            <textarea v-model="updateCodes" rows="2" :disabled="updateRunning" placeholder="000001.SZ, 399006.SZ"></textarea>
          </label>

          <div class="admin-action-row">
            <button class="admin-primary" type="submit" :disabled="!canStartMarketUpdate">
              <RotateCw :size="15" aria-hidden="true" />
              {{ updateRunning ? '运行中...' : '更新' }}
            </button>
            <span class="admin-inline-status">{{ marketStatusText }}</span>
          </div>

          <div v-if="marketProgress.running" class="admin-progress" role="progressbar" aria-label="行情更新进度" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="Math.round(marketPercent)">
            <span :style="{ width: `${marketPercent}%` }"></span>
          </div>
          <p v-if="updateError" class="admin-feedback is-danger" role="alert">{{ updateError }}</p>
        </form>
      </section>
    </div>

    <section v-if="marketResults.length" class="admin-panel admin-result-panel">
      <header class="admin-panel-head">
        <div class="admin-panel-title">
          <CheckCircle2 :size="18" aria-hidden="true" />
          <h2>行情任务记录</h2>
        </div>
      </header>
      <div class="admin-result-list">
        <article v-for="result in marketResults" :key="`${result.task}-${result.label}`" class="admin-result-row">
          <div>
            <strong>{{ result.label || result.task }}</strong>
            <span>{{ typeof result.duration_sec === 'number' ? `${result.duration_sec.toFixed(1)} 秒` : '-' }}</span>
          </div>
          <span class="admin-pill" :class="resultStatusClass(result)">{{ resultStatusLabel(result) }}</span>
          <pre v-if="resultOutput(result)">{{ resultOutput(result) }}</pre>
        </article>
      </div>
    </section>

    <section class="admin-panel">
      <header class="admin-panel-head admin-table-head">
        <div class="admin-panel-title">
          <Trash2 :size="18" aria-hidden="true" />
          <h2>策略管理</h2>
        </div>
        <label class="admin-table-search">
          <span>搜索</span>
          <input v-model="strategySearch" type="search" placeholder="名称或状态" />
        </label>
      </header>

      <p v-if="deleteMessage" class="admin-feedback is-success">{{ deleteMessage }}</p>
      <p v-if="deleteError" class="admin-feedback is-danger" role="alert">{{ deleteError }}</p>
      <div v-if="loadingCatalog" class="admin-empty">正在加载策略目录</div>
      <div v-else-if="catalogError" class="admin-empty is-danger">
        <XCircle :size="18" aria-hidden="true" />
        {{ catalogError }}
      </div>
      <div v-else-if="!filteredItems.length" class="admin-empty">没有匹配的策略</div>
      <div v-else class="admin-table-wrap">
        <table class="admin-table">
          <thead>
            <tr>
              <th>策略</th>
              <th>状态</th>
              <th>累计收益</th>
              <th>最近回测</th>
              <th>缓存</th>
              <th class="admin-action-cell">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in filteredItems" :key="item.name">
              <td>
                <strong>{{ titleFor(item) }}</strong>
                <code>{{ item.name }}</code>
              </td>
              <td><span class="admin-pill" :class="statusClass(item.status)">{{ item.status_label || item.status || '-' }}</span></td>
              <td :class="(item.cum_return ?? 0) >= 0 ? 'is-return-up' : 'is-return-down'">{{ formatPercent(item.cum_return, true) }}</td>
              <td>{{ formatDate(item.timestamp) }}</td>
              <td>{{ item.cache_status || '-' }}</td>
              <td class="admin-action-cell">
                <button class="admin-danger" type="button" :disabled="Boolean(deletingName)" @click="confirmDelete(item)">
                  <Trash2 :size="14" aria-hidden="true" />
                  {{ deletingName === item.name ? '删除中...' : '删除' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<style scoped>
.admin-page {
  display: grid;
  gap: 18px;
  color: var(--ui-text);
}

.admin-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--ui-border);
}

.admin-kicker {
  margin: 0 0 6px;
  color: var(--ui-primary);
  font-size: 11px;
  font-weight: 750;
}

.admin-header h1 {
  margin: 0;
  font-size: 31px;
  font-weight: 740;
  line-height: 1.18;
  letter-spacing: 0;
}

.admin-meta {
  margin: 6px 0 0;
  color: var(--ui-text-muted);
  font-size: 13px;
}

.admin-header-actions,
.admin-action-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

.admin-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-top: 1px solid var(--ui-border);
  border-bottom: 1px solid var(--ui-border);
  background: rgba(255, 255, 255, 0.54);
}

.admin-summary > div {
  min-width: 0;
  padding: 14px 18px;
}

.admin-summary > div + div {
  border-left: 1px solid var(--ui-border);
}

.admin-summary span,
.admin-field > span,
.admin-table-search > span {
  color: var(--ui-text-muted);
  font-size: 11px;
  font-weight: 700;
}

.admin-summary strong {
  display: block;
  min-width: 0;
  margin-top: 6px;
  overflow: hidden;
  color: var(--ui-text);
  font-size: 19px;
  font-weight: 730;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.admin-workspace {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.admin-panel {
  min-width: 0;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-md);
  background: var(--ui-surface);
  box-shadow: var(--ui-shadow-panel);
}

.admin-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--ui-border-subtle);
}

.admin-panel-title {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}

.admin-panel-title h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 730;
  letter-spacing: 0;
}

.admin-form {
  display: grid;
  gap: 14px;
  padding: 16px;
}

.admin-field-grid,
.admin-check-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.admin-check-grid {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}

.admin-field {
  display: grid;
  min-width: 0;
  gap: 6px;
}

.admin-field input,
.admin-field select,
.admin-field textarea,
.admin-table-search input {
  width: 100%;
  min-width: 0;
  border: 1px solid var(--ui-border-strong);
  border-radius: var(--ui-radius-sm);
  background: var(--ui-surface);
  color: var(--ui-text);
  font: inherit;
  font-size: 13px;
  letter-spacing: 0;
}

.admin-field input,
.admin-field select,
.admin-table-search input {
  height: var(--ui-control-lg);
  padding: 0 11px;
}

.admin-field textarea {
  resize: vertical;
  padding: 9px 11px;
}

.admin-field input:focus,
.admin-field select:focus,
.admin-field textarea:focus,
.admin-table-search input:focus {
  border-color: var(--ui-primary);
  outline: 0;
  box-shadow: var(--ui-focus-shadow);
}

.admin-check {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  color: var(--ui-text);
  font-size: 13px;
  font-weight: 680;
}

.admin-check input {
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
}

.admin-primary,
.admin-secondary,
.admin-danger,
.admin-icon-button {
  display: inline-flex;
  min-height: var(--ui-control-md);
  align-items: center;
  justify-content: center;
  gap: 7px;
  border-radius: var(--ui-radius-sm);
  padding: 7px 12px;
  font: inherit;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0;
  cursor: pointer;
  transition: background-color var(--ui-transition), border-color var(--ui-transition), color var(--ui-transition);
}

.admin-primary {
  border: 1px solid var(--ui-primary);
  background: var(--ui-primary);
  color: #ffffff;
}

.admin-primary:hover:not(:disabled) {
  border-color: var(--ui-primary-hover);
  background: var(--ui-primary-hover);
}

.admin-secondary,
.admin-icon-button {
  border: 1px solid var(--ui-border-strong);
  background: var(--ui-surface);
  color: var(--ui-text);
}

.admin-secondary:hover:not(:disabled),
.admin-icon-button:hover:not(:disabled) {
  border-color: var(--ui-primary-border);
  color: var(--ui-primary);
}

.admin-danger {
  border: 1px solid var(--ui-danger-border);
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}

.admin-danger:hover:not(:disabled) {
  border-color: var(--ui-danger);
}

.admin-primary:disabled,
.admin-secondary:disabled,
.admin-danger:disabled,
.admin-icon-button:disabled {
  cursor: not-allowed;
  opacity: 0.52;
}

.admin-feedback {
  margin: 0;
  overflow-wrap: anywhere;
  border-radius: var(--ui-radius-sm);
  padding: 10px 12px;
  font-size: 13px;
  font-weight: 650;
}

.admin-feedback.is-success {
  border: 1px solid var(--ui-success-border);
  background: var(--ui-success-soft);
  color: var(--ui-success);
}

.admin-feedback.is-danger,
.admin-empty.is-danger {
  border-color: var(--ui-danger-border);
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}

.admin-inline-status {
  color: var(--ui-text-muted);
  font-size: 13px;
  font-weight: 700;
}

.admin-progress {
  height: 8px;
  overflow: hidden;
  border-radius: var(--ui-radius-sm);
  background: var(--ui-border-subtle);
}

.admin-progress span {
  display: block;
  height: 100%;
  background: var(--ui-primary);
  transition: width var(--ui-transition);
}

.admin-result-panel {
  overflow: hidden;
}

.admin-result-list {
  display: grid;
  gap: 0;
}

.admin-result-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 86px;
  gap: 12px;
  align-items: start;
  padding: 12px 16px;
}

.admin-result-row + .admin-result-row {
  border-top: 1px solid var(--ui-border-subtle);
}

.admin-result-row strong,
.admin-result-row span {
  display: block;
}

.admin-result-row span {
  color: var(--ui-text-muted);
  font-size: 12px;
}

.admin-result-row pre {
  grid-column: 1 / -1;
  max-height: 180px;
  margin: 0;
  overflow: auto;
  border-radius: var(--ui-radius-sm);
  background: #111827;
  color: #e5edf7;
  padding: 10px 12px;
  font: 12px/1.55 var(--ui-font-mono);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.admin-table-head {
  align-items: flex-end;
}

.admin-table-search {
  display: grid;
  width: min(300px, 100%);
  gap: 6px;
}

.admin-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 120px;
  margin: 16px;
  border: 1px dashed var(--ui-border-strong);
  border-radius: var(--ui-radius-md);
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
  font-size: 13px;
  font-weight: 700;
}

.admin-table-wrap {
  overflow: auto;
}

.admin-table {
  width: 100%;
  min-width: 860px;
  border-collapse: collapse;
}

.admin-table th,
.admin-table td {
  padding: 12px 16px;
  border-bottom: 1px solid var(--ui-border-subtle);
  text-align: left;
  vertical-align: middle;
  white-space: nowrap;
}

.admin-table th {
  color: var(--ui-text-muted);
  font-size: 12px;
  font-weight: 730;
}

.admin-table td {
  color: var(--ui-text);
  font-size: 13px;
}

.admin-table td strong,
.admin-table td code {
  display: block;
}

.admin-table td strong {
  max-width: 360px;
  overflow: hidden;
  font-weight: 720;
  text-overflow: ellipsis;
}

.admin-table td code {
  margin-top: 3px;
  color: var(--ui-text-muted);
  font: 12px/1.35 var(--ui-font-mono);
}

.admin-action-cell {
  text-align: right !important;
}

.admin-pill {
  display: inline-flex;
  min-height: 24px;
  align-items: center;
  justify-content: center;
  border-radius: var(--ui-radius-sm);
  padding: 3px 8px;
  font-size: 12px;
  font-weight: 730;
}

.admin-pill.is-ready {
  background: var(--ui-success-soft);
  color: var(--ui-success);
}

.admin-pill.is-failed {
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}

.admin-pill.is-warning {
  background: var(--ui-warning-soft);
  color: var(--ui-warning);
}

.admin-pill.is-idle {
  background: var(--ui-surface-subtle);
  color: var(--ui-text-muted);
}

.is-return-up {
  color: var(--ui-market-up) !important;
  font-weight: 720;
}

.is-return-down {
  color: var(--ui-market-down) !important;
  font-weight: 720;
}

@media (max-width: 960px) {
  .admin-workspace,
  .admin-summary {
    grid-template-columns: 1fr 1fr;
  }

  .admin-check-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .admin-header,
  .admin-table-head {
    align-items: flex-start;
    flex-direction: column;
  }

  .admin-header-actions,
  .admin-action-row {
    justify-content: flex-start;
  }

  .admin-summary,
  .admin-workspace,
  .admin-field-grid,
  .admin-check-grid,
  .admin-result-row {
    grid-template-columns: 1fr;
  }

  .admin-summary > div + div {
    border-top: 1px solid var(--ui-border);
    border-left: 0;
  }

  .admin-table-search {
    width: 100%;
  }
}
</style>
