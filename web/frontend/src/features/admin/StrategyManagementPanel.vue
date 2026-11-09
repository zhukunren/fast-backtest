<script setup lang="ts">
import { ChevronDown, FileCode2, FileUp, Pencil, RefreshCw, Search, Trash2, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { deleteStrategy, renameStrategy, uploadStrategy } from '../../api/admin'
import { fetchLibraryCatalog } from '../../api/strategies'
import type { StrategyLibraryItem } from '../../types/library'

const props = defineProps<{
  token: string
  busy: boolean
}>()

const emit = defineEmits<{
  feedback: [message: string]
  error: [message: string]
}>()

const loading = ref(true)
const catalogError = ref('')
const uploadOpen = ref(false)
const uploading = ref(false)
const renamingName = ref('')
const deletingName = ref('')
const items = ref<StrategyLibraryItem[]>([])
const searchQuery = ref('')
const selectedFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const strategyName = ref('')
const overwrite = ref(false)
const renameTarget = ref<StrategyLibraryItem | null>(null)
const renameName = ref('')
const renameTitle = ref('')
const deleteTarget = ref<StrategyLibraryItem | null>(null)
const panelElement = ref<HTMLElement | null>(null)
const dialogElement = ref<HTMLElement | null>(null)
const dialogError = ref('')
let dialogTrigger: HTMLElement | null = null

watch(
  () => Boolean(renameTarget.value || deleteTarget.value),
  async (open) => {
    if (open) {
      dialogTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
      await nextTick()
      dialogElement.value?.querySelector<HTMLElement>('input, [data-dialog-cancel]')?.focus()
    } else {
      await nextTick()
      if (dialogTrigger?.isConnected) dialogTrigger.focus()
      else panelElement.value?.focus()
      dialogTrigger = null
    }
  },
)

const filteredItems = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  if (!query) return items.value
  return items.value.filter((item) =>
    [item.name, item.title, item.status_label, item.family_label]
      .map((value) => String(value || '').toLowerCase())
      .join(' ')
      .includes(query),
  )
})
const operationBusy = computed(
  () => props.busy || uploading.value || Boolean(renamingName.value) || Boolean(deletingName.value),
)
const canUpload = computed(() => Boolean(selectedFile.value && strategyName.value.trim() && !operationBusy.value))
const canRename = computed(() => {
  const target = renameTarget.value
  const name = renameName.value.trim()
  const titleText = renameTitle.value.trim()
  if (!target || operationBusy.value || !/^[A-Za-z0-9_-]{1,80}$/.test(name)) return false
  if (!titleText || titleText.length > 160) return false
  return name !== target.name || titleText !== (target.title || target.name)
})

function normalizeStrategyName(value: string): string {
  return value
    .replace(/\.[^.]+$/, '')
    .replace(/[^A-Za-z0-9_-]+/g, '_')
    .replace(/^[_-]+|[_-]+$/g, '')
    .slice(0, 80)
}

function formatPercent(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-'
  return `${value >= 0 ? '+' : ''}${(value * 100).toFixed(2)}%`
}

function formatDate(value?: string | null): string {
  const text = String(value || '').trim()
  if (/^\d{8}$/.test(text)) return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
  return text ? text.replace('T', ' ').slice(0, 10) : '-'
}

function statusClass(status?: string): string {
  if (status === 'completed') return 'is-completed'
  if (status === 'failed' || status === 'error') return 'is-failed'
  if (status === 'running') return 'is-running'
  return 'is-waiting'
}

function returnClass(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return ''
  return value >= 0 ? 'is-positive' : 'is-negative'
}

function errorMessage(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason || '请求失败')
}

async function loadCatalog() {
  loading.value = true
  catalogError.value = ''
  try {
    const catalog = await fetchLibraryCatalog()
    items.value = catalog.items ?? []
  } catch (reason) {
    catalogError.value = errorMessage(reason)
    emit('error', catalogError.value)
  } finally {
    loading.value = false
  }
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  selectedFile.value = input.files?.[0] || null
  if (selectedFile.value && !strategyName.value.trim()) {
    strategyName.value = normalizeStrategyName(selectedFile.value.name)
  }
}

function resetUploadForm() {
  selectedFile.value = null
  strategyName.value = ''
  overwrite.value = false
  if (fileInput.value) fileInput.value.value = ''
}

async function submitUpload() {
  if (!canUpload.value || !selectedFile.value) return
  uploading.value = true
  try {
    const form = new FormData()
    form.append('file', selectedFile.value)
    form.append('strategy_name', strategyName.value.trim())
    form.append('overwrite', overwrite.value ? '1' : '0')
    const response = await uploadStrategy(form, props.token)
    const installed = response.strategy
    const warningCount = installed?.warnings?.length || 0
    emit(
      'feedback',
      `${installed?.name || strategyName.value} 已安装到服务器${warningCount ? `，${warningCount} 项静态提示` : ''}。`,
    )
    resetUploadForm()
    await loadCatalog()
  } catch (reason) {
    emit('error', errorMessage(reason))
  } finally {
    uploading.value = false
  }
}

function openRenameDialog(item: StrategyLibraryItem) {
  if (operationBusy.value) return
  dialogError.value = ''
  renameTarget.value = item
  renameName.value = item.name
  renameTitle.value = item.title || item.name
}

function closeRenameDialog() {
  if (renamingName.value) return
  renameTarget.value = null
  renameName.value = ''
  renameTitle.value = ''
}

async function confirmRename() {
  const target = renameTarget.value
  if (!target || !canRename.value) return
  const requestedName = renameName.value.trim()
  const requestedTitle = renameTitle.value.trim()
  renamingName.value = target.name
  try {
    const response = await renameStrategy(target.name, { name: requestedName, title: requestedTitle }, props.token)
    const renamed = response.strategy
    emit(
      'feedback',
      `${target.title || target.name} 已重命名为 ${renamed?.title || requestedTitle}（${renamed?.name || requestedName}）。`,
    )
    renameTarget.value = null
    renameName.value = ''
    renameTitle.value = ''
    await loadCatalog()
  } catch (reason) {
    dialogError.value = errorMessage(reason)
    emit('error', dialogError.value)
  } finally {
    renamingName.value = ''
  }
}

function openDeleteDialog(item: StrategyLibraryItem) {
  if (!operationBusy.value) {
    dialogError.value = ''
    deleteTarget.value = item
  }
}

function closeDeleteDialog() {
  if (!deletingName.value) deleteTarget.value = null
}

async function confirmDelete() {
  const target = deleteTarget.value
  if (!target || operationBusy.value) return
  deletingName.value = target.name
  try {
    const response = await deleteStrategy(target.name, props.token)
    emit('feedback', `${target.title || target.name} 已从服务器策略库移除，归档 ${response.archive_id || '-'}。`)
    deleteTarget.value = null
    await loadCatalog()
  } catch (reason) {
    dialogError.value = errorMessage(reason)
    emit('error', dialogError.value)
  } finally {
    deletingName.value = ''
  }
}

function handleDialogKeydown(event: KeyboardEvent) {
  if (!renameTarget.value && !deleteTarget.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    if (renameTarget.value) closeRenameDialog()
    else closeDeleteDialog()
    return
  }
  if (event.key !== 'Tab') return
  const focusable = Array.from(
    dialogElement.value?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)') ?? [],
  )
  const first = focusable[0]
  const last = focusable.at(-1)
  if (!first || !last) {
    event.preventDefault()
    dialogElement.value?.focus()
    return
  }
  if (!dialogElement.value?.contains(document.activeElement)) {
    event.preventDefault()
    ;(event.shiftKey ? last : first).focus()
  } else if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

onMounted(() => {
  window.addEventListener('keydown', handleDialogKeydown)
  void loadCatalog()
})
onBeforeUnmount(() => window.removeEventListener('keydown', handleDialogKeydown))
</script>

<template>
  <section
    ref="panelElement"
    class="strategy-admin-panel"
    aria-labelledby="strategy-admin-title"
    :aria-busy="loading"
    tabindex="-1"
  >
    <header class="strategy-admin-head">
      <div class="strategy-admin-heading">
        <span class="strategy-admin-icon"><FileCode2 :size="20" aria-hidden="true" /></span>
        <div>
          <div class="strategy-admin-title-line">
            <h2 id="strategy-admin-title">服务器策略</h2>
            <span class="strategy-count">{{ items.length }} 个</span>
          </div>
          <p>管理策略文件、名称与运行结果</p>
        </div>
      </div>
      <div class="strategy-admin-head-actions">
        <button
          class="strategy-icon-button"
          type="button"
          title="刷新策略目录"
          aria-label="刷新策略目录"
          :disabled="loading"
          @click="loadCatalog"
        >
          <RefreshCw :size="16" aria-hidden="true" />
        </button>
        <button
          class="strategy-upload-toggle"
          type="button"
          :aria-expanded="uploadOpen"
          aria-controls="strategy-upload-form"
          :disabled="uploading"
          @click="uploadOpen = !uploadOpen"
        >
          <FileUp :size="15" aria-hidden="true" />
          {{ uploadOpen ? '收起上传' : '上传策略' }}
          <ChevronDown :size="14" :class="{ 'is-open': uploadOpen }" aria-hidden="true" />
        </button>
      </div>
    </header>

    <form
      v-show="uploadOpen"
      id="strategy-upload-form"
      class="strategy-upload-form"
      aria-label="上传策略"
      @submit.prevent="submitUpload"
    >
      <p class="strategy-upload-description">上传完整的 ZIP 策略包，安装后即可在策略库中使用。</p>
      <label class="strategy-upload-file">
        <span>策略文件 <small>.zip</small></span>
        <input ref="fileInput" type="file" accept=".zip" :disabled="operationBusy" @change="onFileChange" />
      </label>
      <label>
        <span>策略标识</span>
        <input
          v-model="strategyName"
          type="text"
          maxlength="80"
          placeholder="例如 momentum_v2"
          :disabled="operationBusy"
        />
      </label>
      <label class="strategy-overwrite">
        <input v-model="overwrite" type="checkbox" :disabled="operationBusy" />
        <span>覆盖同名策略</span>
      </label>
      <button class="strategy-upload-button" type="submit" :disabled="!canUpload">
        <FileUp :size="16" aria-hidden="true" />
        {{ uploading ? '安装中' : '上传并安装' }}
      </button>
    </form>

    <div class="strategy-admin-toolbar">
      <label>
        <Search :size="15" aria-hidden="true" />
        <input v-model="searchQuery" type="search" aria-label="搜索服务器策略" placeholder="搜索名称、类型或状态…" />
      </label>
      <span aria-live="polite">显示 {{ filteredItems.length }} / {{ items.length }}</span>
    </div>

    <div v-if="loading" class="strategy-admin-empty" role="status">正在读取服务器策略目录</div>
    <div v-else-if="catalogError" class="strategy-admin-empty is-error" role="alert">
      <strong>策略目录暂时无法加载</strong>
      <span>{{ catalogError }}</span>
      <button class="strategy-retry-button" type="button" @click="loadCatalog">重新加载</button>
    </div>
    <div v-else-if="!items.length" class="strategy-admin-empty" role="status">
      <FileCode2 :size="26" aria-hidden="true" />
      <strong>还没有服务器策略</strong>
      <span>上传策略包后，可在这里查看和管理。</span>
    </div>
    <div v-else-if="!filteredItems.length" class="strategy-admin-empty" role="status">没有匹配的策略</div>
    <div v-else class="strategy-admin-table-wrap" role="region" aria-label="服务器策略列表" tabindex="0">
      <table class="strategy-admin-table">
        <caption class="sr-only">
          服务器策略的状态、收益、回测日期和管理操作
        </caption>
        <thead>
          <tr>
            <th scope="col">策略</th>
            <th scope="col">状态</th>
            <th scope="col" class="is-numeric">累计收益</th>
            <th scope="col">最近回测</th>
            <th scope="col">缓存</th>
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in filteredItems" :key="item.name">
            <td>
              <a :href="`/strategies/${encodeURIComponent(item.name)}`" :title="item.title || item.name">{{
                item.title || item.name
              }}</a>
              <code :title="item.name">{{ item.name }}</code>
            </td>
            <td>
              <span class="strategy-status" :class="statusClass(item.status)">{{
                item.status_label || item.status || '-'
              }}</span>
            </td>
            <td class="is-numeric strategy-return" data-label="累计收益" :class="returnClass(item.cum_return)">
              {{ formatPercent(item.cum_return) }}
            </td>
            <td class="strategy-date" data-label="最近回测">{{ formatDate(item.timestamp) }}</td>
            <td data-label="缓存">
              <span class="strategy-cache" :class="{ 'is-valid': item.cache_status === 'valid' }">{{
                item.cache_status === 'valid' ? '可用' : item.cache_status || '-'
              }}</span>
            </td>
            <td>
              <div class="strategy-row-actions">
                <button
                  class="is-rename"
                  type="button"
                  title="重命名策略"
                  :aria-label="`重命名 ${item.title || item.name}`"
                  :disabled="operationBusy"
                  @click="openRenameDialog(item)"
                >
                  <Pencil :size="15" aria-hidden="true" />
                </button>
                <button
                  class="is-delete"
                  type="button"
                  title="删除策略"
                  :aria-label="`删除 ${item.title || item.name}`"
                  :disabled="operationBusy"
                  @click="openDeleteDialog(item)"
                >
                  <Trash2 :size="15" aria-hidden="true" />
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <Teleport to="body">
      <div v-if="renameTarget" class="strategy-dialog-backdrop" @mousedown.self="closeRenameDialog">
        <section
          ref="dialogElement"
          class="strategy-admin-dialog strategy-rename-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="strategy-rename-title"
          aria-describedby="strategy-rename-description"
          tabindex="-1"
        >
          <header>
            <div>
              <p>编辑策略</p>
              <h2 id="strategy-rename-title">重命名服务器策略</h2>
            </div>
            <button type="button" title="关闭" aria-label="关闭" :disabled="operationBusy" @click="closeRenameDialog">
              <X :size="18" aria-hidden="true" />
            </button>
          </header>
          <form @submit.prevent="confirmRename">
            <div class="strategy-rename-fields">
              <p id="strategy-rename-description">修改策略标识与显示标题，已有回测结果会保留。</p>
              <p v-if="dialogError" class="strategy-dialog-error" role="alert">{{ dialogError }}</p>
              <label>
                <span>策略标识</span>
                <input
                  v-model="renameName"
                  type="text"
                  maxlength="80"
                  pattern="[A-Za-z0-9_-]{1,80}"
                  autocomplete="off"
                  aria-describedby="strategy-name-hint"
                  :disabled="operationBusy"
                />
                <small id="strategy-name-hint">1–80 个英文字母、数字、下划线或短横线</small>
              </label>
              <label>
                <span>显示标题</span>
                <input v-model="renameTitle" type="text" maxlength="160" autocomplete="off" :disabled="operationBusy" />
              </label>
            </div>
            <footer>
              <button
                data-dialog-cancel
                class="is-secondary"
                type="button"
                :disabled="operationBusy"
                @click="closeRenameDialog"
              >
                取消
              </button>
              <button class="is-primary" type="submit" :disabled="!canRename">
                <Pencil :size="15" aria-hidden="true" />
                {{ renamingName ? '保存中' : '保存名称' }}
              </button>
            </footer>
          </form>
        </section>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="deleteTarget" class="strategy-dialog-backdrop" @mousedown.self="closeDeleteDialog">
        <section
          ref="dialogElement"
          class="strategy-admin-dialog strategy-delete-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="strategy-delete-title"
          aria-describedby="strategy-delete-description"
          tabindex="-1"
        >
          <header>
            <div>
              <p>移除策略</p>
              <h2 id="strategy-delete-title">删除服务器策略</h2>
            </div>
            <button
              type="button"
              title="关闭"
              aria-label="关闭"
              :disabled="Boolean(deletingName)"
              @click="closeDeleteDialog"
            >
              <X :size="18" aria-hidden="true" />
            </button>
          </header>
          <div class="strategy-delete-target">
            <strong>{{ deleteTarget.title || deleteTarget.name }}</strong>
            <code>{{ deleteTarget.name }}</code>
            <p id="strategy-delete-description">策略将从策略库移除，文件会归档保留。</p>
            <p v-if="dialogError" class="strategy-dialog-error" role="alert">{{ dialogError }}</p>
          </div>
          <footer>
            <button
              data-dialog-cancel
              class="is-secondary"
              type="button"
              :disabled="Boolean(deletingName)"
              @click="closeDeleteDialog"
            >
              取消
            </button>
            <button class="is-danger" type="button" :disabled="Boolean(deletingName)" @click="confirmDelete">
              <Trash2 :size="15" aria-hidden="true" />
              {{ deletingName ? '删除中' : '确认删除' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </section>
</template>

<style scoped>
.strategy-admin-panel {
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--ui-border);
  border-radius: 10px;
  background: var(--ui-surface);
  color: var(--ui-text);
  box-shadow: var(--ui-shadow-panel);
}
.strategy-admin-head,
.strategy-admin-heading,
.strategy-admin-title-line,
.strategy-admin-head-actions,
.strategy-admin-toolbar,
.strategy-admin-dialog header,
.strategy-admin-dialog footer {
  display: flex;
  align-items: center;
  gap: 10px;
}
.strategy-admin-head {
  justify-content: space-between;
  gap: 20px;
  padding: 20px 22px;
  border-bottom: 1px solid var(--ui-border-subtle);
}
.strategy-admin-heading {
  min-width: 0;
  gap: 12px;
}
.strategy-admin-icon {
  display: grid;
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  place-items: center;
  border: 1px solid var(--ui-primary-border);
  border-radius: 10px;
  color: var(--ui-primary);
  background: var(--ui-primary-soft);
}
.strategy-admin-title-line {
  flex-wrap: wrap;
  gap: 8px;
}
.strategy-admin-head h2,
.strategy-admin-dialog h2 {
  margin: 0;
  color: var(--ui-text);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.5;
  letter-spacing: 0;
}
.strategy-admin-heading p {
  margin: 3px 0 0;
  color: var(--ui-text-muted);
  font-size: 12px;
  line-height: 1.5;
}
.strategy-count {
  padding: 1px 7px;
  border-radius: var(--ui-radius-pill);
  color: var(--ui-text-muted);
  background: var(--ui-surface-subtle);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.strategy-admin-head-actions {
  flex: 0 0 auto;
  gap: 8px;
}
.strategy-icon-button,
.strategy-admin-table button,
.strategy-admin-dialog header button {
  display: grid;
  width: 34px;
  height: 34px;
  flex: 0 0 auto;
  place-items: center;
  border: 1px solid var(--ui-border);
  border-radius: 7px;
  background: var(--ui-surface);
  color: var(--ui-text-muted);
  cursor: pointer;
}
.strategy-upload-toggle,
.strategy-upload-button,
.strategy-retry-button,
.strategy-admin-dialog footer button {
  display: inline-flex;
  min-height: 36px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border: 1px solid var(--ui-border-strong);
  border-radius: 7px;
  padding: 8px 12px;
  background: var(--ui-surface);
  color: var(--ui-text);
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.5;
  cursor: pointer;
}
.strategy-upload-toggle {
  border-color: var(--ui-primary-border);
  color: var(--ui-primary);
  background: var(--ui-primary-soft);
}
.strategy-upload-toggle .is-open {
  transform: rotate(180deg);
}
.strategy-upload-form {
  display: grid;
  grid-template-columns: minmax(200px, 1.2fr) minmax(180px, 1fr) auto auto;
  align-items: end;
  gap: 14px;
  padding: 18px 22px;
  border-bottom: 1px solid var(--ui-border);
  background: var(--ui-surface-subtle);
}
.strategy-upload-description {
  grid-column: 1 / -1;
  margin: 0;
  color: var(--ui-text-muted);
  font-size: 12px;
  line-height: 1.6;
}
.strategy-upload-form label,
.strategy-rename-fields label {
  display: grid;
  min-width: 0;
  gap: 7px;
}
.strategy-upload-form label > span,
.strategy-rename-fields label > span {
  color: var(--ui-text);
  font-size: 12px;
  font-weight: 600;
}
.strategy-upload-file small {
  margin-left: 5px;
  color: var(--ui-text-faint);
  font-family: var(--ui-font-mono);
  font-weight: 400;
}
.strategy-upload-form input[type='text'],
.strategy-upload-form input[type='file'],
.strategy-rename-fields input,
.strategy-admin-toolbar input {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  height: 38px;
  border: 1px solid var(--ui-border-strong);
  border-radius: 7px;
  background: var(--ui-surface);
  color: var(--ui-text);
  padding: 0 11px;
  font: inherit;
  font-size: 13px;
  letter-spacing: 0;
}
.strategy-upload-form input[type='file'] {
  padding: 6px 8px;
  font-size: 12px;
}
.strategy-upload-form input::file-selector-button {
  margin-right: 8px;
  border: 0;
  border-radius: 4px;
  padding: 3px 7px;
  color: var(--ui-primary);
  background: var(--ui-primary-soft);
  font: inherit;
  cursor: pointer;
}
.strategy-overwrite {
  display: flex !important;
  align-items: center;
  min-height: 38px;
  gap: 7px !important;
  white-space: nowrap;
}
.strategy-overwrite input {
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: var(--ui-primary);
}
.strategy-upload-button,
.strategy-admin-dialog footer .is-primary {
  border-color: var(--ui-primary);
  background: var(--ui-primary);
  color: var(--ui-on-primary);
}
button {
  transition:
    background var(--ui-transition),
    border-color var(--ui-transition);
}
button:hover:not(:disabled) {
  border-color: var(--ui-primary-border);
  background: var(--ui-surface-hover);
}
.strategy-upload-button:hover:not(:disabled),
.strategy-admin-dialog footer .is-primary:hover:not(:disabled) {
  border-color: var(--ui-primary-hover);
  background: var(--ui-primary-hover);
}
button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
button:focus-visible,
a:focus-visible,
input:focus-visible,
.strategy-admin-table-wrap:focus-visible {
  outline: 2px solid var(--ui-focus-outline);
  outline-offset: 3px;
}
.strategy-admin-toolbar {
  justify-content: space-between;
  padding: 15px 22px;
  border-bottom: 1px solid var(--ui-border-subtle);
}
.strategy-admin-toolbar label {
  position: relative;
  display: flex;
  align-items: center;
  width: min(340px, 100%);
  min-width: 0;
}
.strategy-admin-toolbar label > svg {
  position: absolute;
  left: 12px;
  color: var(--ui-text-faint);
  pointer-events: none;
}
.strategy-admin-toolbar input {
  height: 36px;
  border-color: var(--ui-border);
  background: var(--ui-surface-subtle);
  padding-left: 35px;
}
.strategy-admin-toolbar input::placeholder {
  color: var(--ui-text-faint);
}
.strategy-admin-toolbar > span {
  flex: 0 0 auto;
  color: var(--ui-text-faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.strategy-admin-table-wrap {
  max-width: 100%;
  overflow: auto;
  overscroll-behavior-inline: contain;
}
.strategy-admin-table {
  width: 100%;
  min-width: 760px;
  border-collapse: collapse;
}
.strategy-admin-table th,
.strategy-admin-table td {
  padding: 13px 22px;
  border-bottom: 1px solid var(--ui-border-subtle);
  text-align: left;
  vertical-align: middle;
  white-space: nowrap;
}
.strategy-admin-table th {
  height: 40px;
  box-sizing: border-box;
  padding-top: 9px;
  padding-bottom: 9px;
  color: var(--ui-text-muted);
  background: var(--ui-surface-subtle);
  font-size: 11px;
  font-weight: 600;
}
.strategy-admin-table td {
  height: 64px;
  box-sizing: border-box;
  font-size: 12px;
}
.strategy-admin-table tbody tr:last-child td {
  border-bottom: 0;
}
.strategy-admin-table tbody tr:hover {
  background: var(--ui-surface-hover);
}
.strategy-admin-table td:first-child {
  width: 32%;
}
.strategy-admin-table td:first-child a,
.strategy-admin-table td:first-child code {
  display: block;
  max-width: 340px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.strategy-admin-table td:first-child a {
  color: var(--ui-text);
  font-size: 13px;
  font-weight: 650;
  text-decoration: none;
}
.strategy-admin-table td:first-child a:hover {
  color: var(--ui-primary);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.strategy-admin-table td:first-child code {
  margin-top: 4px;
  color: var(--ui-text-faint);
  font-family: var(--ui-font-mono);
  font-size: 10px;
}
.strategy-admin-table .is-numeric,
.strategy-admin-table td:last-child,
.strategy-admin-table th:last-child {
  text-align: right;
}
.strategy-return,
.strategy-date {
  font-family: var(--ui-font-mono);
  font-variant-numeric: tabular-nums;
}
.strategy-date {
  color: var(--ui-text-muted);
  font-size: 11px !important;
}
.strategy-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: 5px;
  color: var(--ui-text-muted);
  background: var(--ui-surface-subtle);
  font-size: 11px;
  font-weight: 550;
}
.strategy-status::before {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  content: '';
}
.strategy-status.is-completed,
.strategy-cache.is-valid {
  color: var(--ui-success);
}
.strategy-status.is-completed {
  background: var(--ui-success-soft);
}
.strategy-status.is-running {
  color: var(--ui-primary);
  background: var(--ui-primary-soft);
}
.strategy-status.is-failed {
  color: var(--ui-danger);
  background: var(--ui-danger-soft);
}
.strategy-cache {
  color: var(--ui-text-faint);
  font-size: 11px;
}
.strategy-row-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}
.strategy-admin-table button {
  width: 30px;
  height: 30px;
  border-color: transparent;
  background: transparent;
}
.strategy-admin-table button.is-delete:hover:not(:disabled) {
  color: var(--ui-danger);
  border-color: var(--ui-danger-border);
  background: var(--ui-danger-soft);
}
.is-positive {
  color: var(--ui-market-up);
  font-weight: 650;
}
.is-negative {
  color: var(--ui-market-down);
  font-weight: 650;
}
.strategy-admin-empty {
  display: grid;
  min-height: 160px;
  align-content: center;
  justify-items: center;
  gap: 10px;
  padding: 24px;
  color: var(--ui-text-muted);
  font-size: 13px;
  text-align: center;
  overflow-wrap: anywhere;
}
.strategy-admin-empty > strong {
  color: var(--ui-text);
  font-weight: 600;
}
.strategy-admin-empty > span {
  font-size: 12px;
}
.strategy-admin-empty.is-error > strong {
  color: var(--ui-danger);
}
.strategy-dialog-backdrop {
  position: fixed;
  z-index: 110;
  inset: 0;
  display: grid;
  place-items: center;
  overflow-y: auto;
  box-sizing: border-box;
  padding: 20px;
  background: rgb(12 24 37 / 48%);
  backdrop-filter: blur(3px);
}
.strategy-admin-dialog {
  width: min(460px, 100%);
  max-height: calc(100dvh - 40px);
  overflow: auto;
  border: 1px solid var(--ui-border);
  border-radius: 12px;
  background: var(--ui-surface);
  color: var(--ui-text);
  box-shadow: var(--ui-shadow-overlay);
}
.strategy-admin-dialog header,
.strategy-admin-dialog footer,
.strategy-delete-target {
  padding: 20px 22px;
}
.strategy-admin-dialog header {
  justify-content: space-between;
  border-bottom: 1px solid var(--ui-border-subtle);
}
.strategy-admin-dialog header p {
  margin: 0 0 4px;
  color: var(--ui-text-muted);
  font-size: 11px;
}
.strategy-delete-dialog header p {
  color: var(--ui-danger);
}
.strategy-rename-fields {
  display: grid;
  gap: 17px;
  padding: 20px 22px;
}
.strategy-rename-fields > p,
.strategy-delete-target p {
  margin: 0;
  color: var(--ui-text-muted);
  font-size: 12px;
  line-height: 1.7;
}
.strategy-rename-fields small {
  color: var(--ui-text-faint);
  font-size: 11px;
  line-height: 1.5;
}
.strategy-delete-target strong,
.strategy-delete-target code {
  display: block;
  overflow-wrap: anywhere;
}
.strategy-delete-target code {
  margin: 5px 0 16px;
  color: var(--ui-text-faint);
  font-family: var(--ui-font-mono);
  font-size: 12px;
}
.strategy-dialog-error {
  margin-top: 12px !important;
  padding: 10px 12px;
  border: 1px solid var(--ui-danger-border);
  border-radius: 7px;
  background: var(--ui-danger-soft);
  color: var(--ui-danger) !important;
  overflow-wrap: anywhere;
}
.strategy-admin-dialog footer {
  justify-content: flex-end;
  border-top: 1px solid var(--ui-border-subtle);
  background: var(--ui-surface-subtle);
}
.strategy-admin-dialog footer .is-danger {
  border-color: var(--ui-danger);
  background: var(--ui-danger);
  color: var(--ui-surface);
}
.strategy-admin-dialog footer .is-danger:hover:not(:disabled) {
  background: var(--ui-danger-soft);
  color: var(--ui-danger);
}
@media (max-width: 1100px) {
  .strategy-upload-form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .strategy-upload-button {
    justify-self: end;
  }
}
@media (max-width: 600px) {
  .strategy-admin-head {
    align-items: flex-start;
    flex-wrap: wrap;
    gap: 16px;
    padding: 18px 16px;
  }
  .strategy-admin-head-actions {
    margin-left: auto;
  }
  .strategy-upload-form {
    grid-template-columns: minmax(0, 1fr);
    padding: 16px;
  }
  .strategy-upload-button {
    width: 100%;
  }
  .strategy-admin-toolbar {
    flex-wrap: wrap;
    padding: 14px 16px;
  }
  .strategy-admin-toolbar label {
    flex: 1 1 180px;
  }
  .strategy-admin-toolbar > span {
    margin-left: auto;
  }
  .strategy-admin-table th,
  .strategy-admin-table td {
    padding-right: 16px;
    padding-left: 16px;
  }
  .strategy-admin-table td:first-child a,
  .strategy-admin-table td:first-child code {
    max-width: 230px;
  }
}
@media (max-width: 740px) {
  .strategy-admin-table-wrap {
    overflow: visible;
  }
  .strategy-admin-table,
  .strategy-admin-table tbody {
    display: block;
    min-width: 0;
    width: 100%;
  }
  .strategy-admin-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .strategy-admin-table tbody tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
    gap: 8px 12px;
    padding: 16px;
    border-bottom: 1px solid var(--ui-border-subtle);
  }
  .strategy-admin-table tbody tr:last-child {
    border-bottom: 0;
  }
  .strategy-admin-table td {
    width: auto;
    min-width: 0;
    height: auto;
    padding: 0;
    border: 0;
    text-align: left;
    white-space: normal;
  }
  .strategy-admin-table td:first-child {
    grid-column: 1 / 3;
    grid-row: 1;
    width: auto;
  }
  .strategy-admin-table td:first-child :is(a, code) {
    max-width: 100%;
    white-space: nowrap;
  }
  .strategy-admin-table td:nth-child(2) {
    grid-column: 1 / 3;
    grid-row: 2;
  }
  .strategy-admin-table td[data-label] {
    grid-row: 3;
    padding-top: 5px;
    overflow-wrap: anywhere;
    font-size: 11px;
  }
  .strategy-admin-table td[data-label]::before {
    display: block;
    content: attr(data-label);
    margin-bottom: 5px;
    color: var(--ui-text-faint);
    font: 10px/1.5 var(--ui-font-sans);
  }
  .strategy-admin-table td:last-child {
    grid-column: 3;
    grid-row: 1 / 3;
    align-self: start;
  }
  .strategy-admin-table .strategy-row-actions button {
    width: 40px;
    height: 40px;
    border-color: var(--ui-border);
    background: var(--ui-surface);
  }
}
@media (prefers-reduced-motion: reduce) {
  button {
    transition: none;
  }
}
</style>
