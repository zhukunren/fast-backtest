<script setup lang="ts">
import WorkspaceHeading from '../../components/WorkspaceHeading.vue'
import {
  Activity,
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Database,
  Download,
  GitBranch,
  KeyRound,
  RefreshCw,
  RotateCw,
  ServerCog,
  ShieldCheck,
  Terminal,
  X,
  XCircle,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  AdminApiError,
  fetchAdminStatus,
  fetchDataAnomalies,
  fetchMaintenanceStatus,
  startDataUpdate,
  startVersionUpdate,
  type MaintenanceProgress,
  type DataAnomaly,
  type MaintenanceTaskResult,
  type RepositoryStatus,
} from '../../api/admin'
import { readStoredAdminToken, storeAdminToken } from '../../api/admin-auth'
import StrategyManagementPanel from './StrategyManagementPanel.vue'

const loading = ref(true)
const statusLoaded = ref(false)
const submitting = ref(false)
const pageError = ref('')
const adminSections = [
  { id: 'maintenance', label: '行情与版本', icon: Database },
  { id: 'server-strategies', label: '服务器策略', icon: ServerCog },
  { id: 'maintenance-record', label: '任务记录', icon: Terminal },
] as const
type AdminSection = (typeof adminSections)[number]['id']
function sectionFromUrl(): AdminSection {
  return adminSections.find((section) => '#' + section.id === window.location.hash)?.id ?? 'maintenance'
}
const activeAdminSection = ref<AdminSection>(sectionFromUrl())
function syncAdminSection() {
  activeAdminSection.value = sectionFromUrl()
}
function selectAdminSection(id: AdminSection) {
  activeAdminSection.value = id
  const url = new URL(window.location.href)
  url.hash = id
  window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash)
}

const actionMessage = ref('')
const actionTone = ref<'success' | 'warning' | 'danger'>('success')
const authRequired = ref(false)
const adminToken = ref(readStoredAdminToken())
const tokenInput = ref('')
const repository = ref<RepositoryStatus | null>(null)
const maintenance = ref<MaintenanceProgress>({ running: false, results: [] })
const latestTradeDate = ref('')
const anomalyRows = ref<DataAnomaly[]>([])
const anomalyOffset = ref(0)
const anomalyLoading = ref(false)
const anomalyError = ref('')
const anomalyPageSize = 20
let anomalyRequestId = 0
let anomalyLoadedCount = -1
const anomalySummary = computed(() => maintenance.value.data_anomalies)
const anomalyCount = computed(() => anomalySummary.value?.count || 0)
const anomalyReportLabel = computed(() => {
  const labels: Record<string, string> = {
    running: '采集中',
    completed: '采集已完成',
    failed: '采集中断',
    cancelled: '采集已取消',
  }
  return labels[anomalySummary.value?.status || ''] || '最近一次采集'
})
const versionDialogOpen = ref(false)
const versionDialog = ref<HTMLElement | null>(null)
let versionDialogTrigger: HTMLElement | null = null

const maxWorkers = ref(2)
const dryRun = ref(false)

let pollTimer: number | null = null
let statusRequestPending = false

const taskResults = computed(() => maintenance.value.results ?? [])
const hasMaintenanceRecord = computed(() =>
  Boolean(
    maintenance.value.task_kind ||
    maintenance.value.running ||
    maintenance.value.cancelled ||
    maintenance.value.failed ||
    maintenance.value.error ||
    taskResults.value.length,
  ),
)
const isDataTask = computed(() => maintenance.value.task_kind === 'data_update')
const taskFailed = computed(() =>
  Boolean(
    maintenance.value.failed ||
    maintenance.value.error ||
    taskResults.value.some((result) => result.status === 'failed'),
  ),
)
const taskPercent = computed(() => {
  if (isDataTask.value && maintenance.value.data_progress) {
    if (!maintenance.value.running && !taskFailed.value && !maintenance.value.cancelled) return 100
    const { total, completed } = maintenance.value.data_progress
    return total ? Math.min(100, Math.max(0, (completed / total) * 100)) : 0
  }
  const total = Number(maintenance.value.total || 0)
  const completed = Number(maintenance.value.completed || 0)
  return total ? Math.min(100, Math.max(0, (completed / total) * 100)) : 0
})
const taskTitle = computed(() => (maintenance.value.task_kind === 'version_update' ? '版本更新' : '数据更新'))
const taskStateLabel = computed(() => {
  if (!statusLoaded.value) return loading.value ? '读取中' : '未连接'
  if (maintenance.value.running) return '运行中'
  if (maintenance.value.cancelled) return '已取消'
  if (taskFailed.value) return '存在失败项'
  if (taskResults.value.length) return isDataTask.value && anomalyCount.value ? '已完成 · 有异常' : '已完成'
  return '空闲'
})
const taskStateClass = computed(() => {
  if (!statusLoaded.value) return 'is-muted'
  if (maintenance.value.running) return 'is-update'
  if (maintenance.value.cancelled) return 'is-warning'
  if (isDataTask.value && anomalyCount.value && !taskFailed.value) return 'is-warning'
  return taskFailed.value ? 'is-danger' : 'is-ready'
})
const taskStatusText = computed(() => {
  if (maintenance.value.running) {
    if (isDataTask.value) {
      return [dataProgressText.value, formatDuration(maintenance.value.elapsed_sec)].filter(Boolean).join(' · ')
    }
    const completed = Number(maintenance.value.completed || 0)
    const total = Number(maintenance.value.total || 0)
    const current = String(maintenance.value.current || '').trim()
    return [current, total ? `${completed}/${total}` : '', formatDuration(maintenance.value.elapsed_sec)]
      .filter(Boolean)
      .join(' · ')
  }
  if (maintenance.value.cancelled) return '任务已取消'
  if (taskFailed.value && !taskResults.value.some((result) => result.status === 'failed')) return '任务失败，请查看日志'
  if (!taskResults.value.length) return '暂无维护任务'
  const failed = taskResults.value.filter((result) => result.status === 'failed').length
  return failed ? `完成，${failed} 项失败` : '已完成'
})
const dataProgressText = computed(() => {
  if (!isDataTask.value) return '等待更新'
  if (!maintenance.value.running) {
    if (maintenance.value.cancelled) return '更新已取消'
    if (taskFailed.value) return '更新失败，请查看任务记录'
    return maintenance.value.data_progress?.dry_run ? '试运行已完成' : '更新已完成'
  }
  const progress = maintenance.value.data_progress
  if (!progress) {
    const total = Number(maintenance.value.total || 0)
    const completed = Number(maintenance.value.completed || 0)
    return [maintenance.value.current || '准备更新', total ? `${completed}/${total}` : ''].filter(Boolean).join(' · ')
  }
  const labels: Record<string, string> = {
    preparing: '准备更新',
    loading_history: '读取历史行情元数据',
    catalog: '获取股票列表与交易日历',
    downloading: '下载行情',
    merging: '合并行情',
    writing: progress.dry_run ? '检查行情数据' : '保存行情',
    verifying: '校验行情',
    publishing: '保存最新行情信息',
    completed: '完成更新收尾',
  }
  const label = labels[progress.stage] || '正在更新'
  if (!['downloading', 'merging', 'verifying'].includes(progress.stage) || !progress.total) return label
  const unit = progress.unit === 'rows' ? '行' : progress.unit === 'stocks' ? '只股票' : '个交易日'
  return `${label} · ${progress.completed}/${progress.total} ${unit}`
})
const dataProgressDeterminate = computed(() => {
  if (!maintenance.value.running) return !taskFailed.value && !maintenance.value.cancelled
  const progress = maintenance.value.data_progress
  return progress
    ? ['downloading', 'merging', 'verifying'].includes(progress.stage) && progress.total > 0
    : Boolean(maintenance.value.total)
})
const dataConsole = ref<HTMLElement | null>(null)
const dataUpdateLog = computed(() => {
  const output = maintenance.value.data_log ?? taskResults.value.at(-1)
  if (!output) return ''
  if ('stdout' in output) return [output.stdout, output.stderr].filter(Boolean).join('\n')
  return [output.stdout_tail, output.stderr_tail].filter(Boolean).join('\n')
})
watch(dataUpdateLog, async () => {
  const console = dataConsole.value
  const follow = !console || console.scrollHeight - console.clientHeight - console.scrollTop < 40
  await nextTick()
  if (follow && dataConsole.value) dataConsole.value.scrollTop = dataConsole.value.scrollHeight
})
const repositoryStateLabel = computed(() => {
  if (loading.value && !statusLoaded.value) return '读取中'
  if (!repository.value?.available) return '不可用'
  if (repository.value.dirty) return '有本地改动'
  if (repository.value.diverged) return '历史已分叉'
  if (repository.value.update_available) return `可更新 ${repository.value.behind || 0} 个提交`
  if (repository.value.ahead) return `本地领先 ${repository.value.ahead} 个提交`
  return '已同步'
})
const repositoryStateClass = computed(() => {
  if (!repository.value?.available || repository.value.diverged) return 'is-danger'
  if (repository.value.dirty) return 'is-warning'
  if (repository.value.update_available) return 'is-update'
  return 'is-ready'
})
const canStartDataUpdate = computed(() => {
  return statusLoaded.value && !loading.value && !authRequired.value && !maintenance.value.running && !submitting.value
})
const canStartVersionUpdate = computed(() => Boolean(repository.value?.can_update && canStartDataUpdate.value))
const restartCompleted = computed(
  () =>
    !maintenance.value.running &&
    !maintenance.value.cancelled &&
    !maintenance.value.cancellation_requested &&
    !taskFailed.value &&
    taskResults.value.some(
      (result) =>
        result.restart_scheduled &&
        result.restart_instance_id &&
        repository.value?.instance_id &&
        result.restart_instance_id !== repository.value.instance_id &&
        result.revision === repository.value.revision,
    ),
)
const restartScheduled = computed(
  () =>
    !restartCompleted.value &&
    !maintenance.value.running &&
    !maintenance.value.cancelled &&
    !maintenance.value.cancellation_requested &&
    !taskFailed.value &&
    taskResults.value.some((result) => result.restart_required && result.restart_scheduled),
)
const restartRequired = computed(
  () =>
    !maintenance.value.running &&
    !restartCompleted.value &&
    !restartScheduled.value &&
    taskResults.value.some((result) => result.restart_required),
)
const repositoryGuardText = computed(() => {
  if (!statusLoaded.value) return '连接成功后可检查版本状态'
  if (repository.value?.error) return repository.value.error
  if (!repository.value?.available) return '暂时无法读取仓库状态'
  if (repository.value.dirty) return '请先处理本地改动，再更新版本'
  if (repository.value.diverged) return '本地与远端历史已分叉，请先处理分支差异'
  if (!repository.value.can_update) return '当前仓库不满足自动更新条件'
  return '已通过检查，可安全快进更新'
})

watch(versionDialogOpen, async (open) => {
  if (open) versionDialogTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  await nextTick()
  if (open) versionDialog.value?.querySelector<HTMLButtonElement>('.is-secondary')?.focus()
  else versionDialogTrigger?.focus()
})

function formatDuration(value?: number): string {
  const seconds = Number(value || 0)
  if (!seconds) return ''
  if (seconds < 60) return `${seconds.toFixed(0)} 秒`
  return `${Math.floor(seconds / 60)} 分 ${Math.floor(seconds % 60)} 秒`
}

function shortRevision(value?: string): string {
  return String(value || '').slice(0, 12) || '-'
}

function friendlyError(reason: unknown): string {
  const message = reason instanceof Error ? reason.message : String(reason || '')
  const labels: Record<string, string> = {
    admin_auth_required: '管理令牌无效或未提供。',
    admin_local_only: '当前管理接口仅允许本机访问。',
    cross_site_request_rejected: '请求来源未获授权。',
    sensitive_auth_not_configured: 'Web 对外绑定前必须配置管理令牌。',
    sensitive_local_only: '当前敏感接口仅允许本机访问。',
    backtest_running: '回测正在运行，请等待回测结束。',
    maintenance_running: '已有维护任务正在运行。',
    server_restarting: '服务正在重启，请稍后重试。',
  }
  return labels[message] || message || '请求失败，请稍后重试。'
}

function handleApiError(reason: unknown) {
  if (reason instanceof AdminApiError && reason.status === 401) {
    pageError.value = authRequired.value ? '管理令牌无效或已失效，请重新验证。' : ''
    authRequired.value = true
    stopPolling()
    return
  }
  pageError.value = friendlyError(reason)
}

function showChildFeedback(message: string) {
  pageError.value = ''
  actionTone.value = 'success'
  actionMessage.value = message
}

function showChildError(message: string) {
  actionMessage.value = ''
  pageError.value = friendlyError(message)
}

async function loadStatus() {
  loading.value = true
  pageError.value = ''
  try {
    const status = await fetchAdminStatus(adminToken.value)
    repository.value = status.repository
    applyMaintenanceProgress(status.maintenance)
    statusLoaded.value = true
    authRequired.value = false
    if (status.maintenance.running || anomalySummary.value?.status === 'running') ensurePolling()
  } catch (reason) {
    statusLoaded.value = false
    handleApiError(reason)
  } finally {
    loading.value = false
  }
}

function applyMaintenanceProgress(progress: MaintenanceProgress) {
  const previousReport = anomalySummary.value?.report_id
  maintenance.value = progress
  if ('latest_trade_date' in progress) latestTradeDate.value = progress.latest_trade_date || ''
  if (progress.data_anomalies?.report_id !== previousReport) {
    anomalyRequestId += 1
    anomalyLoading.value = false
    anomalyOffset.value = 0
    anomalyRows.value = []
    anomalyLoadedCount = -1
    anomalyError.value = ''
  }
  if (!anomalyCount.value) {
    anomalyRows.value = []
    anomalyOffset.value = 0
    anomalyError.value = ''
  } else if (!anomalyLoading.value && (anomalyLoadedCount !== anomalyCount.value || anomalyError.value)) {
    void loadDataAnomalies()
  }
}

async function loadDataAnomalies(offset = anomalyOffset.value) {
  const reportId = anomalySummary.value?.report_id
  if (!reportId) return
  const requestId = ++anomalyRequestId
  anomalyLoading.value = true
  anomalyError.value = ''
  try {
    const page = await fetchDataAnomalies(adminToken.value, offset, anomalyPageSize)
    if (requestId !== anomalyRequestId || reportId !== anomalySummary.value?.report_id) return
    if (page.report_id !== reportId) {
      await loadStatus()
      return
    }
    anomalyRows.value = page.items
    anomalyOffset.value = page.offset
    anomalyLoadedCount = page.count
  } catch (reason) {
    if (requestId !== anomalyRequestId) return
    anomalyError.value = friendlyError(reason)
    if (reason instanceof AdminApiError && [401, 403].includes(reason.status)) handleApiError(reason)
  } finally {
    if (requestId === anomalyRequestId) {
      anomalyLoading.value = false
      if (!anomalyError.value && anomalyLoadedCount >= 0 && anomalyLoadedCount < anomalyCount.value) {
        void loadDataAnomalies()
      }
    }
  }
}

function formatAnomalyPrice(value: number) {
  return value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 4 })
}

async function connectWithToken() {
  adminToken.value = tokenInput.value.trim()
  storeAdminToken(adminToken.value)
  await loadStatus()
  if (!authRequired.value) tokenInput.value = ''
}

async function syncTaskStatus() {
  if (statusRequestPending || authRequired.value) return
  statusRequestPending = true
  const wasRunning = maintenance.value.running
  const wasCollecting = anomalySummary.value?.status === 'running'
  try {
    applyMaintenanceProgress(await fetchMaintenanceStatus(adminToken.value))
    if (maintenance.value.running || anomalySummary.value?.status === 'running') {
      ensurePolling()
    } else if (wasRunning) {
      stopPolling()
      actionTone.value = maintenance.value.cancelled ? 'warning' : taskFailed.value ? 'danger' : 'success'
      actionMessage.value = maintenance.value.cancelled
        ? `${taskTitle.value}已取消。`
        : taskFailed.value
          ? `${taskTitle.value}完成，但存在失败项。`
          : `${taskTitle.value}已完成。`
      await loadStatus()
    } else if (wasCollecting) {
      stopPolling()
      await loadStatus()
    }
  } catch (reason) {
    handleApiError(reason)
  } finally {
    statusRequestPending = false
  }
}

function ensurePolling() {
  if (pollTimer != null) return
  pollTimer = window.setInterval(() => void syncTaskStatus(), 2000)
}

function stopPolling() {
  if (pollTimer == null) return
  window.clearInterval(pollTimer)
  pollTimer = null
}

async function submitDataUpdate() {
  if (!canStartDataUpdate.value) return
  submitting.value = true
  pageError.value = ''
  actionMessage.value = ''
  try {
    const response = await startDataUpdate(
      {
        dry_run: dryRun.value,
        max_workers: Number(maxWorkers.value),
      },
      adminToken.value,
    )
    applyMaintenanceProgress(response.progress || { running: true, task_kind: 'data_update' })
    actionTone.value = 'success'
    actionMessage.value = '数据更新任务已提交。'
    ensurePolling()
  } catch (reason) {
    handleApiError(reason)
  } finally {
    submitting.value = false
  }
}

function openVersionDialog() {
  if (canStartVersionUpdate.value) versionDialogOpen.value = true
}

function closeVersionDialog() {
  if (!submitting.value) versionDialogOpen.value = false
}

async function confirmVersionUpdate() {
  if (!canStartVersionUpdate.value) return
  submitting.value = true
  pageError.value = ''
  actionMessage.value = ''
  try {
    const response = await startVersionUpdate(adminToken.value)
    applyMaintenanceProgress(response.progress || { running: true, task_kind: 'version_update' })
    versionDialogOpen.value = false
    actionTone.value = 'success'
    actionMessage.value = 'GitHub 更新任务已提交。'
    ensurePolling()
  } catch (reason) {
    versionDialogOpen.value = false
    handleApiError(reason)
  } finally {
    submitting.value = false
  }
}

function resultClass(result: MaintenanceTaskResult): string {
  if (result.status === 'completed') return 'is-ready'
  if (result.status === 'skipped') return 'is-warning'
  return 'is-danger'
}

function resultLabel(result: MaintenanceTaskResult): string {
  if (result.status === 'completed') return '完成'
  if (result.status === 'skipped') return '跳过'
  return '失败'
}

function resultOutput(result: MaintenanceTaskResult): string {
  return [result.stdout_tail, result.stderr_tail]
    .map((value) => String(value || '').trim())
    .filter(Boolean)
    .join('\n')
}

function handleKeydown(event: KeyboardEvent) {
  if (!versionDialogOpen.value) return
  if (event.key === 'Escape') closeVersionDialog()
  if (event.key !== 'Tab') return
  const buttons = versionDialog.value?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')
  const first = buttons?.[0]
  const last = buttons?.[buttons.length - 1]
  if (!first || !last) {
    event.preventDefault()
    return
  }
  if (!versionDialog.value?.contains(document.activeElement) || (event.shiftKey && document.activeElement === first)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
  window.addEventListener('hashchange', syncAdminSection)
  window.addEventListener('popstate', syncAdminSection)
  void loadStatus()
})

onBeforeUnmount(() => {
  anomalyRequestId += 1
  stopPolling()
  window.removeEventListener('keydown', handleKeydown)
  window.removeEventListener('hashchange', syncAdminSection)
  window.removeEventListener('popstate', syncAdminSection)
})
</script>

<template>
  <section class="maintenance-page">
    <WorkspaceHeading class="maintenance-header" title="管理后台" :icon="ServerCog"
      ><template #meta>管理行情数据、应用版本与服务器策略。</template>
      <button class="maintenance-button is-secondary" type="button" :disabled="loading" @click="loadStatus">
        <RefreshCw :size="15" :class="{ 'is-spinning': loading }" aria-hidden="true" />
        {{ loading ? '读取中' : '刷新状态' }}
      </button>
    </WorkspaceHeading>

    <div v-if="pageError" class="maintenance-feedback is-danger" role="alert">
      <XCircle :size="17" aria-hidden="true" /><span>{{ pageError }}</span>
    </div>
    <div
      v-else-if="actionMessage && !authRequired"
      class="maintenance-feedback"
      :class="`is-${actionTone}`"
      role="status"
    >
      <CheckCircle2 v-if="actionTone === 'success'" :size="17" aria-hidden="true" />
      <AlertTriangle v-else :size="17" aria-hidden="true" /><span>{{ actionMessage }}</span>
    </div>

    <section v-if="authRequired" class="maintenance-auth" aria-labelledby="admin-auth-title">
      <span class="maintenance-auth-icon"><KeyRound :size="24" aria-hidden="true" /></span>
      <h2 id="admin-auth-title">管理令牌</h2>
      <p>验证身份后，即可管理数据更新、应用版本和策略资源。</p>
      <form @submit.prevent="connectWithToken">
        <label for="admin-token">管理令牌</label>
        <input
          id="admin-token"
          v-model="tokenInput"
          type="password"
          autocomplete="current-password"
          placeholder="输入管理令牌"
          required
          :disabled="loading"
        />
        <button class="maintenance-button is-primary" type="submit" :disabled="loading || !tokenInput.trim()">
          <ShieldCheck :size="16" aria-hidden="true" />{{ loading ? '验证中…' : '验证' }}
        </button>
      </form>
      <small><ShieldCheck :size="14" aria-hidden="true" />仅供授权管理员访问</small>
    </section>

    <section
      v-else-if="loading && !statusLoaded"
      class="maintenance-loading"
      role="status"
      aria-label="正在读取管理状态"
    >
      <RefreshCw class="is-spinning" :size="22" aria-hidden="true" />
      <strong>正在读取管理状态</strong><span>连接行情、版本与维护任务</span>
    </section>

    <template v-else>
      <section class="maintenance-summary" aria-label="维护状态概览">
        <div>
          <span class="summary-label"><Activity :size="16" aria-hidden="true" />维护任务</span>
          <strong :class="taskStateClass"><i class="status-dot"></i>{{ taskStateLabel }}</strong>
          <small>{{ taskStatusText }}</small>
        </div>
        <div>
          <span class="summary-label"><CalendarDays :size="16" aria-hidden="true" />行情更新至</span>
          <strong class="is-mono">{{ latestTradeDate || '—' }}</strong>
          <small>{{ latestTradeDate ? '本地最新交易日' : '暂无可用行情日期' }}</small>
        </div>
        <div>
          <span class="summary-label"><GitBranch :size="16" aria-hidden="true" />当前版本</span>
          <strong class="is-mono">{{ shortRevision(repository?.revision) }}</strong>
          <small :title="repository?.subject"
            >{{ repository?.branch || '未知分支' }} · {{ repository?.subject || '暂无提交信息' }}</small
          >
        </div>
        <div>
          <span class="summary-label"><ShieldCheck :size="16" aria-hidden="true" />版本状态</span>
          <strong :class="repositoryStateClass">{{ repositoryStateLabel }}</strong>
          <small>{{ repository?.target_ref || '暂未获取远端信息' }}</small>
        </div>
      </section>

      <nav class="workspace-sections maintenance-navigation" aria-label="管理分区">
        <button
          v-for="section in adminSections"
          :key="section.id"
          type="button"
          :aria-pressed="activeAdminSection === section.id"
          :aria-controls="section.id"
          @click="selectAdminSection(section.id)"
        >
          <component :is="section.icon" :size="16" aria-hidden="true" />{{ section.label }}
        </button>
      </nav>
      <div v-if="restartCompleted" class="maintenance-feedback is-success" role="status">
        <CheckCircle2 :size="17" aria-hidden="true" /><span>服务已自动重启，新版本已生效。</span>
      </div>
      <div v-else-if="restartScheduled" class="maintenance-feedback is-success" role="status">
        <CheckCircle2 :size="17" aria-hidden="true" /><span>更新完成，已安排服务自动重启，请稍后刷新页面。</span>
      </div>
      <div v-else-if="restartRequired" class="maintenance-feedback is-warning" role="status">
        <AlertTriangle :size="17" aria-hidden="true" /><span>新版本已写入，重启 Web 服务后生效。</span>
      </div>

      <div
        v-show="activeAdminSection === 'maintenance'"
        id="maintenance"
        class="maintenance-grid"
        aria-label="行情与版本"
      >
        <section class="maintenance-panel" aria-labelledby="data-update-title">
          <header class="maintenance-panel-head">
            <div>
              <span class="maintenance-panel-icon"><Database :size="20" aria-hidden="true" /></span>
              <div>
                <h2 id="data-update-title">更新数据</h2>
                <p>同步最新行情，准备研究数据</p>
              </div>
            </div>
            <span class="maintenance-badge" :class="isDataTask ? taskStateClass : 'is-muted'">
              <i class="status-dot"></i>{{ isDataTask ? taskStateLabel : '待更新' }}
            </span>
          </header>
          <div class="data-update-status">
            <div class="data-update-date">
              <span>最新行情日期</span><strong>{{ latestTradeDate || '暂无可用行情日期' }}</strong>
            </div>
            <template v-if="isDataTask">
              <div class="data-update-progress-label" role="status" aria-live="polite">
                <span>{{ dataProgressText }}</span
                ><strong v-if="dataProgressDeterminate">{{ Math.round(taskPercent) }}%</strong>
              </div>
              <div
                v-if="maintenance.running || dataProgressDeterminate"
                class="maintenance-progress"
                :class="{ 'is-indeterminate': !dataProgressDeterminate }"
                role="progressbar"
                aria-label="数据更新进度"
                aria-valuemin="0"
                aria-valuemax="100"
                :aria-valuenow="dataProgressDeterminate ? Math.round(taskPercent) : undefined"
                :aria-valuetext="dataProgressText"
              >
                <span :style="dataProgressDeterminate ? { width: `${taskPercent}%` } : undefined"></span>
              </div>
              <small v-if="maintenance.running"
                >{{ formatDuration(maintenance.elapsed_sec) || '刚刚开始' }} · 任务状态自动刷新</small
              >
              <details class="data-update-console" :open="maintenance.running || taskFailed">
                <summary>
                  <span><Terminal :size="14" aria-hidden="true" />更新控制台</span
                  ><small>{{ maintenance.running ? '实时输出' : '最近日志' }}</small>
                </summary>
                <pre ref="dataConsole" role="log" aria-label="数据更新日志" tabindex="0">{{
                  dataUpdateLog || (maintenance.running ? '等待更新程序输出…' : '暂无更新日志')
                }}</pre>
              </details>
            </template>
            <p v-else class="data-update-intro">获取股票行情与交易日历，更新后即可用于策略回测。</p>
            <section
              v-if="anomalySummary?.report_id || anomalySummary?.error"
              class="data-anomalies"
              aria-labelledby="data-anomalies-title"
            >
              <header>
                <h3 id="data-anomalies-title"><AlertTriangle :size="15" aria-hidden="true" />行情异常</h3>
                <span
                  class="maintenance-badge"
                  :class="anomalyCount || anomalySummary.error ? 'is-warning' : 'is-muted'"
                >
                  {{ anomalySummary.error ? '读取失败' : `${anomalyCount.toLocaleString()} 条` }}
                </span>
              </header>
              <p v-if="anomalyCount" role="status">价格关系异常，供应商原始价格和记录已保留。</p>
              <p v-else-if="!anomalySummary.error">本次采集暂未发现价格关系异常。</p>
              <small v-if="anomalySummary.updated_at">
                {{ anomalyReportLabel }} · {{ new Date(anomalySummary.updated_at).toLocaleString('zh-CN') }}
              </small>
              <p v-if="anomalyError || anomalySummary.error" class="data-anomalies-error" role="alert">
                {{ anomalyError || anomalySummary.error }}
              </p>
              <div
                v-if="anomalyRows.length"
                class="data-anomalies-scroll"
                role="region"
                aria-label="异常行情明细"
                tabindex="0"
              >
                <table>
                  <thead>
                    <tr>
                      <th scope="col">日期</th>
                      <th scope="col">股票代码</th>
                      <th scope="col">开盘</th>
                      <th scope="col">最高</th>
                      <th scope="col">最低</th>
                      <th scope="col">收盘</th>
                      <th scope="col">异常原因</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in anomalyRows" :key="`${row.stock_code}:${row.trade_date}`">
                      <td>{{ row.trade_date }}</td>
                      <td>{{ row.stock_code }}</td>
                      <td>{{ formatAnomalyPrice(row.open) }}</td>
                      <td>{{ formatAnomalyPrice(row.high) }}</td>
                      <td>{{ formatAnomalyPrice(row.low) }}</td>
                      <td>{{ formatAnomalyPrice(row.close) }}</td>
                      <td>{{ row.issue }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p v-else-if="anomalyLoading" role="status">正在读取异常明细…</p>
              <footer>
                <small v-if="anomalyRows.length"
                  >第 {{ anomalyOffset + 1 }}–{{ anomalyOffset + anomalyRows.length }} 条，共
                  {{ anomalyCount }} 条</small
                >
                <div>
                  <button
                    type="button"
                    class="maintenance-button"
                    aria-label="刷新异常行情"
                    :disabled="anomalyLoading"
                    @click="loadStatus"
                  >
                    <RefreshCw :size="13" aria-hidden="true" />刷新
                  </button>
                  <button
                    v-if="anomalyCount > anomalyPageSize"
                    type="button"
                    class="maintenance-button"
                    aria-label="上一页异常行情"
                    :disabled="anomalyLoading || anomalyOffset === 0"
                    @click="loadDataAnomalies(Math.max(0, anomalyOffset - anomalyPageSize))"
                  >
                    上一页
                  </button>
                  <button
                    v-if="anomalyCount > anomalyPageSize"
                    type="button"
                    class="maintenance-button"
                    aria-label="下一页异常行情"
                    :disabled="anomalyLoading || anomalyOffset + anomalyPageSize >= anomalyCount"
                    @click="loadDataAnomalies(anomalyOffset + anomalyPageSize)"
                  >
                    下一页
                  </button>
                </div>
              </footer>
            </section>
          </div>
          <form class="maintenance-form" @submit.prevent="submitDataUpdate">
            <div class="maintenance-field-grid">
              <label class="maintenance-field">
                <span>下载并发数</span
                ><input
                  v-model.number="maxWorkers"
                  type="number"
                  min="1"
                  max="32"
                  required
                  :disabled="!canStartDataUpdate"
                /><small>同时处理的下载任务，1–32</small>
              </label>
              <label class="maintenance-option">
                <input v-model="dryRun" type="checkbox" :disabled="!canStartDataUpdate" />
                <span><strong>试运行</strong><small>检查更新流程，不写入行情</small></span>
              </label>
            </div>
            <footer class="maintenance-panel-actions">
              <span
                ><ShieldCheck :size="14" aria-hidden="true" />{{
                  dryRun ? '本次仅检查数据' : '更新完成后自动校验'
                }}</span
              >
              <button class="maintenance-button is-primary" type="submit" :disabled="!canStartDataUpdate">
                <RotateCw
                  :size="15"
                  :class="{ 'is-spinning': maintenance.running && isDataTask }"
                  aria-hidden="true"
                />{{ maintenance.running && isDataTask ? '更新中' : '开始更新' }}
              </button>
            </footer>
          </form>
        </section>

        <section class="maintenance-panel" aria-labelledby="version-update-title">
          <header class="maintenance-panel-head">
            <div>
              <span class="maintenance-panel-icon"><GitBranch :size="20" aria-hidden="true" /></span>
              <div>
                <h2 id="version-update-title">GitHub 版本</h2>
                <p>检查远端版本，保持应用同步</p>
              </div>
            </div>
            <span class="maintenance-badge" :class="repositoryStateClass"
              ><i class="status-dot"></i>{{ repositoryStateLabel }}</span
            >
          </header>
          <div class="repository-details">
            <dl>
              <div>
                <dt>当前分支</dt>
                <dd>{{ repository?.branch || '—' }}</dd>
              </div>
              <div>
                <dt>当前提交</dt>
                <dd class="is-mono">{{ shortRevision(repository?.revision) }}</dd>
              </div>
              <div>
                <dt>更新目标</dt>
                <dd>{{ repository?.target_ref || '—' }}</dd>
              </div>
              <div>
                <dt>远端提交</dt>
                <dd class="is-mono">{{ shortRevision(repository?.target_revision) }}</dd>
              </div>
              <div>
                <dt>领先 / 落后</dt>
                <dd>{{ repository?.ahead ?? '—' }} / {{ repository?.behind ?? '—' }}</dd>
              </div>
              <div>
                <dt>工作区</dt>
                <dd :class="repository?.dirty ? 'is-warning' : ''">
                  {{
                    !repository?.available
                      ? '未知'
                      : repository.dirty
                        ? `${repository.dirty_count || 0} 项改动`
                        : '干净'
                  }}
                </dd>
              </div>
            </dl>
            <div class="repository-guard" :class="repositoryStateClass">
              <ShieldCheck v-if="repository?.can_update" :size="16" aria-hidden="true" /><AlertTriangle
                v-else
                :size="16"
                aria-hidden="true"
              /><span>{{ repositoryGuardText }}</span>
            </div>
          </div>
          <footer class="maintenance-panel-actions version-actions">
            <span>{{ repository?.update_available ? '检测到新提交' : '更新前将重新检查远端' }}</span>
            <button
              class="maintenance-button is-secondary"
              type="button"
              :disabled="!canStartVersionUpdate"
              @click="openVersionDialog"
            >
              <Download :size="15" aria-hidden="true" />检查并更新
            </button>
          </footer>
        </section>
      </div>

      <div v-show="activeAdminSection === 'server-strategies'" id="server-strategies" class="maintenance-strategies">
        <StrategyManagementPanel
          :token="adminToken"
          :busy="!canStartDataUpdate"
          @feedback="showChildFeedback"
          @error="showChildError"
        />
      </div>

      <section
        v-if="!hasMaintenanceRecord"
        v-show="activeAdminSection === 'maintenance-record'"
        id="maintenance-record"
        class="workspace-empty"
      >
        <Terminal :size="24" aria-hidden="true" /><strong>暂无维护任务记录</strong>
        <p>行情更新或版本维护的执行结果会显示在这里。</p>
      </section>
      <section
        v-if="hasMaintenanceRecord"
        v-show="activeAdminSection === 'maintenance-record'"
        id="maintenance-record"
        class="maintenance-results"
        aria-labelledby="maintenance-results-title"
      >
        <header>
          <div>
            <span class="maintenance-panel-icon"><ServerCog :size="19" aria-hidden="true" /></span>
            <div>
              <h2 id="maintenance-results-title">{{ maintenance.task_kind ? `${taskTitle}记录` : '任务记录' }}</h2>
              <p>最近一次维护任务的执行结果</p>
            </div>
          </div>
          <span v-if="maintenance.task_kind" class="maintenance-badge" :class="taskStateClass">{{
            taskStateLabel
          }}</span>
        </header>
        <div
          v-if="maintenance.running && !isDataTask"
          class="maintenance-progress"
          role="progressbar"
          aria-label="维护任务进度"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-valuenow="Math.round(taskPercent)"
        >
          <span :style="{ width: `${taskPercent}%` }"></span>
        </div>
        <div v-if="maintenance.error" class="maintenance-task-error" role="alert">{{ maintenance.error }}</div>
        <div v-if="taskResults.length" class="maintenance-result-list">
          <article v-for="(result, index) in taskResults" :key="`${result.task}-${index}`" class="maintenance-result">
            <div class="maintenance-result-head">
              <div>
                <CheckCircle2
                  v-if="result.status === 'completed'"
                  :size="16"
                  class="is-ready"
                  aria-hidden="true"
                /><XCircle v-else :size="16" :class="resultClass(result)" aria-hidden="true" /><strong>{{
                  result.label || result.task
                }}</strong
                ><small>{{ formatDuration(result.duration_sec) || '少于 1 秒' }}</small>
              </div>
              <span class="maintenance-badge" :class="resultClass(result)">{{ resultLabel(result) }}</span>
            </div>
            <pre v-if="resultOutput(result)">{{ resultOutput(result) }}</pre>
          </article>
        </div>
        <div v-else class="maintenance-results-empty">
          <Terminal :size="19" aria-hidden="true" /><span>{{
            maintenance.running
              ? '任务正在执行，完成后将在这里显示结果'
              : maintenance.cancelled
                ? '任务已取消，暂无执行结果'
                : taskFailed
                  ? '任务未成功完成，请查看更新控制台'
                  : '暂无维护记录，执行更新后将在这里显示结果'
          }}</span>
        </div>
      </section>
      <p v-else class="maintenance-idle-history" role="status">
        <Terminal :size="15" aria-hidden="true" />暂无维护记录，执行更新后将在这里显示结果
      </p>
    </template>

    <Teleport to="body">
      <div v-if="versionDialogOpen" class="maintenance-dialog-backdrop" @mousedown.self="closeVersionDialog">
        <section
          ref="versionDialog"
          class="maintenance-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="version-dialog-title"
          aria-describedby="version-dialog-description"
        >
          <header>
            <div>
              <h2 id="version-dialog-title">从 GitHub 更新</h2>
            </div>
            <button type="button" title="关闭" aria-label="关闭" :disabled="submitting" @click="closeVersionDialog">
              <X :size="18" aria-hidden="true" />
            </button>
          </header>
          <p id="version-dialog-description">
            将应用更新至远端版本，仅允许快进更新。
            {{
              repository?.automatic_restart
                ? '完成后服务将自动重启，页面可能短暂断开，请稍后刷新。'
                : '完成后需重启 Web 服务使新版本生效。'
            }}
          </p>
          <dl>
            <div>
              <dt>当前提交</dt>
              <dd class="is-mono">{{ shortRevision(repository?.revision) }}</dd>
            </div>
            <div>
              <dt>更新目标</dt>
              <dd>{{ repository?.target_ref || '—' }}</dd>
            </div>
          </dl>
          <footer>
            <button
              class="maintenance-button is-secondary"
              type="button"
              :disabled="submitting"
              @click="closeVersionDialog"
            >
              取消
            </button>
            <button
              class="maintenance-button is-primary"
              type="button"
              :disabled="submitting"
              @click="confirmVersionUpdate"
            >
              <Download :size="15" aria-hidden="true" />{{ submitting ? '提交中' : '确认更新' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </section>
</template>

<style scoped src="./admin-page.css"></style>
