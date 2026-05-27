<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { FitAddon } from '@xterm/addon-fit'
import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { startBacktestRun, fetchBacktestStatus } from '../../api/backtest'
import { fetchLibraryAnalysis, fetchLibraryDetail, fetchLibraryMetrics, fetchLibraryNetValue } from '../../api/library'
import {
  createCodexStrategySession,
  fetchCodexTerminalSessions,
  fetchCodexTerminalStatus,
  importCodexSessionStrategy,
  issueCodexTerminalAttachToken,
  markCodexTerminalExit,
  markCodexTerminalRunning,
  requestCodexTerminalKill,
  type CodexLaunchPlan,
  type CodexTerminalSession,
  type CodexTerminalStatus,
} from '../../api/codexTerminal'
import type {
  BacktestProgress,
  LibraryAnalysisResponse,
  LibraryDetailResponse,
  LibraryMetricsResponse,
  NetValuePayload,
} from '../../types/library'
import CodexNetValueMiniChart from './CodexNetValueMiniChart.vue'

const props = defineProps<{
  name: string
}>()

const status = ref<CodexTerminalStatus | null>(null)
const activeSession = ref<CodexTerminalSession | null>(null)
const launchPlan = ref<CodexLaunchPlan | null>(null)
const detail = ref<LibraryDetailResponse | null>(null)
const metrics = ref<LibraryMetricsResponse | null>(null)
const analysis = ref<LibraryAnalysisResponse | null>(null)
const netValue = ref<NetValuePayload | null>(null)
const backtestProgress = ref<BacktestProgress>({ running: false })
const terminalElement = ref<HTMLElement | null>(null)
const loading = ref(false)
const dataLoading = ref(false)
const actionMessage = ref('')
const actionError = ref('')
const importName = ref(`${props.name}_candidate`)
const importSourceDir = ref('candidate')
const importOverwrite = ref(false)
const storageKey = computed(() => `codex-strategy-session:${props.name}`)

let terminal: Terminal | null = null
let fitAddon: FitAddon | null = null
let socket: WebSocket | null = null
let pollTimer: number | null = null

const bridgeReady = computed(() => Boolean(status.value?.codex.available && status.value?.transport.available))
const title = computed(() => String(detail.value?.title || props.name))
const workspacePath = computed(() => launchPlan.value?.cwd || activeSession.value?.workspace_path || '')
const assistantHint = computed(() => {
  if (!status.value?.codex.available) return 'Codex CLI 不可用，请先完成本机安装和登录。'
  if (!status.value?.transport.available) return 'PTY/WebSocket 连接服务未启用，无法打开真实开发者终端。'
  if (activeSession.value) return '当前是真实 Codex CLI 会话；可以自由编辑、运行测试、创建候选策略。'
  return '启动后会进入独立工作区，右侧策略信息会写入 .codex_context.md 作为上下文。'
})
const metricCards = computed(() => [
  { label: '累计收益', value: formatPercent(metrics.value?.cum_return ?? detail.value?.cum_return) },
  { label: '最大回撤', value: formatPercent(metrics.value?.max_drawdown ?? detail.value?.max_drawdown) },
  { label: '胜率', value: formatPercent(metrics.value?.win_rate ?? detail.value?.win_rate) },
  { label: 'Sharpe', value: formatPlain(metrics.value?.sharpe, 2) },
])
const analysisScore = computed(() => {
  const raw = analysis.value?.score?.value
  return Number.isFinite(Number(raw)) ? Number(raw).toFixed(1) : '-'
})
const backtestLabel = computed(() => {
  if (!backtestProgress.value.running) return '回测空闲'
  const completed = Number(backtestProgress.value.completed || 0)
  const total = Number(backtestProgress.value.total || 0)
  const current = String(backtestProgress.value.current || '').trim()
  return `回测中 ${completed}/${total}${current ? ` · ${current}` : ''}`
})

onMounted(() => {
  void refreshStatus()
  void loadStrategyData()
  void refreshBacktestStatus()
  startPolling()
  window.addEventListener('resize', resizeTerminal)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeTerminal)
  stopPolling()
  detachTerminal()
})

async function refreshStatus() {
  try {
    const [nextStatus, nextSessions] = await Promise.all([
      fetchCodexTerminalStatus(),
      fetchCodexTerminalSessions().catch(() => ({ sessions: [] })),
    ])
    status.value = nextStatus
    restoreStoredSession(nextSessions.sessions)
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : 'status_failed'
  }
}

function restoreStoredSession(sessions: CodexTerminalSession[]) {
  if (activeSession.value) return
  const storedSessionId = window.localStorage.getItem(storageKey.value)
  if (!storedSessionId) return
  const session = sessions.find(item => item.session_id === storedSessionId)
  if (!session) return
  activeSession.value = session
  launchPlan.value = session.launch_plan
}

async function loadStrategyData() {
  dataLoading.value = true
  try {
    const [nextDetail, nextMetrics, nextAnalysis, nextNetValue] = await Promise.all([
      fetchLibraryDetail(props.name),
      fetchLibraryMetrics(props.name).catch(() => null),
      fetchLibraryAnalysis(props.name).catch(() => null),
      fetchLibraryNetValue(props.name).catch(() => null),
    ])
    detail.value = nextDetail
    metrics.value = nextMetrics
    analysis.value = nextAnalysis
    netValue.value = nextNetValue
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : 'strategy_data_failed'
  } finally {
    dataLoading.value = false
  }
}

async function refreshBacktestStatus() {
  try {
    backtestProgress.value = await fetchBacktestStatus()
  } catch {
    backtestProgress.value = { running: false }
  }
}

function startPolling() {
  if (pollTimer != null) return
  pollTimer = window.setInterval(async () => {
    const wasRunning = backtestProgress.value.running
    await refreshBacktestStatus()
    if (wasRunning && !backtestProgress.value.running) {
      await loadStrategyData()
    }
  }, 2500)
}

function stopPolling() {
  if (pollTimer == null) return
  window.clearInterval(pollTimer)
  pollTimer = null
}

async function startSession() {
  loading.value = true
  actionError.value = ''
  actionMessage.value = ''
  await refreshStatus()
  const response = await createCodexStrategySession(props.name, { no_alt_screen: true })
  loading.value = false
  if (!response.ok) {
    actionError.value = response.data?.message || response.data?.error || `session start failed: ${response.status}`
    return
  }
  const session = response.data?.session
  const wsUrl = status.value?.transport.websocket_url
  if (!session || !wsUrl) {
    actionError.value = 'sidecar websocket url is unavailable'
    return
  }
  activeSession.value = session
  launchPlan.value = session.launch_plan
  window.localStorage.setItem(storageKey.value, session.session_id)
  actionMessage.value = response.data?.context_path
    ? `.codex_context.md 已写入：${response.data.context_path}`
    : `session created: ${session.session_id}`
  await connectTerminal(wsUrl, session.launch_plan, session.terminal_token || '', 'start')
}

async function reconnectSession() {
  if (!activeSession.value) return
  const wsUrl = status.value?.transport.websocket_url
  if (!wsUrl) {
    actionError.value = 'sidecar websocket url is unavailable'
    return
  }
  const response = await issueCodexTerminalAttachToken(activeSession.value.session_id)
  if (!response.ok || !response.data?.session?.terminal_token) {
    actionError.value = `attach token failed: ${response.status}`
    return
  }
  activeSession.value = response.data.session
  launchPlan.value = response.data.session.launch_plan
  window.localStorage.setItem(storageKey.value, response.data.session.session_id)
  await connectTerminal(wsUrl, response.data.session.launch_plan, response.data.session.terminal_token, 'attach')
}

async function connectTerminal(wsUrl: string, plan: CodexLaunchPlan, terminalToken: string, mode: 'start' | 'attach') {
  await nextTick()
  if (!terminalElement.value) {
    actionError.value = 'terminal element is not ready'
    return
  }
  detachTerminal()
  terminal = new Terminal({
    cursorBlink: true,
    fontFamily: 'Consolas, "Cascadia Mono", "SFMono-Regular", monospace',
    fontSize: 13,
    lineHeight: 1.35,
    convertEol: true,
    theme: {
      background: '#0b1020',
      foreground: '#dbeafe',
      cursor: '#f8fafc',
      selectionBackground: '#334155',
    },
  })
  fitAddon = new FitAddon()
  terminal.loadAddon(fitAddon)
  terminal.open(terminalElement.value)
  fitAddon.fit()
  terminal.focus()
  terminal.writeln('$ connecting to codex terminal sidecar')

  socket = new WebSocket(wsUrl)
  socket.addEventListener('open', () => {
    const dims = fitAddon?.proposeDimensions()
    socket?.send(JSON.stringify({
      type: mode,
      launch_plan: plan,
      terminal_token: terminalToken,
      cols: dims?.cols || 120,
      rows: dims?.rows || 36,
    }))
  })
  socket.addEventListener('message', event => {
    let message: any
    try {
      message = JSON.parse(String(event.data))
    } catch {
      return
    }
    if (message.type === 'ready') {
      terminal?.writeln('$ sidecar ready')
      return
    }
    if (message.type === 'started') {
      terminal?.writeln(`$ codex started pid=${message.pid}`)
      void markCodexTerminalRunning(plan.session_id, Number(message.pid || 0) || null)
      return
    }
    if (message.type === 'attached') {
      terminal?.writeln(`$ attached session=${message.session_id} pid=${message.pid}`)
      return
    }
    if (message.type === 'output' && typeof message.data === 'string') {
      terminal?.write(message.data)
      return
    }
    if (message.type === 'exit') {
      terminal?.writeln('')
      terminal?.writeln(`$ codex exited code=${message.exitCode}`)
      void markCodexTerminalExit(plan.session_id, message.exitCode ?? null, message.signal ?? null)
      void refreshStatus()
      return
    }
    if (message.type === 'error') {
      terminal?.writeln('')
      terminal?.writeln(`$ sidecar error: ${message.message || 'unknown_error'}`)
    }
  })
  socket.addEventListener('close', () => {
    terminal?.writeln('')
    terminal?.writeln('$ terminal sidecar connection closed')
  })
  socket.addEventListener('error', () => {
    actionError.value = 'sidecar websocket connection failed'
  })
  terminal.onData(data => {
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: 'input', data }))
    }
  })
}

function detachTerminal() {
  if (socket) {
    socket.close()
    socket = null
  }
  terminal?.dispose()
  terminal = null
  fitAddon = null
}

async function killSession() {
  if (!activeSession.value) return
  const sessionId = activeSession.value.session_id
  await requestCodexTerminalKill(sessionId)
  if (socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: 'kill' }))
  }
  detachTerminal()
  activeSession.value = null
  window.localStorage.removeItem(storageKey.value)
  actionMessage.value = `kill requested: ${sessionId}`
  await refreshStatus()
}

async function runCurrentBacktest() {
  actionError.value = ''
  const response = await startBacktestRun({ names: [props.name] })
  if (!response.ok) {
    actionError.value = response.data?.error || `backtest failed: ${response.status}`
    return
  }
  actionMessage.value = '回测任务已提交'
  backtestProgress.value = response.data?.progress || { running: true, current: props.name }
}

async function importStrategy() {
  if (!activeSession.value) {
    actionError.value = '请先启动 Codex 会话'
    return
  }
  actionError.value = ''
  const response = await importCodexSessionStrategy(activeSession.value.session_id, {
    name: importName.value,
    source_dir: importSourceDir.value,
    overwrite: importOverwrite.value,
  })
  if (!response.ok) {
    actionError.value = response.data?.error || `import failed: ${response.status}`
    return
  }
  actionMessage.value = `已导入策略库：${response.data?.name || importName.value}，请运行回测生成正式结果。`
}

function resizeTerminal() {
  if (!fitAddon || !socket || socket.readyState !== WebSocket.OPEN) return
  fitAddon.fit()
  const dims = fitAddon.proposeDimensions()
  if (dims) {
    socket.send(JSON.stringify({ type: 'resize', cols: dims.cols, rows: dims.rows }))
  }
}

function formatPercent(value: unknown): string {
  const num = Number(value)
  if (!Number.isFinite(num)) return '-'
  return `${(num * 100).toFixed(2)}%`
}

function formatPlain(value: unknown, digits = 2): string {
  const num = Number(value)
  if (!Number.isFinite(num)) return '-'
  return num.toFixed(digits)
}
</script>

<template>
  <section class="codex-strategy-page">
    <header class="codex-strategy-header">
      <div>
        <p class="codex-terminal-kicker">Codex Developer Terminal</p>
        <h2>{{ title }}</h2>
        <p>{{ assistantHint }}</p>
      </div>
      <div class="codex-terminal-actions">
        <a class="codex-terminal-btn secondary" :href="`/strategy/${encodeURIComponent(name)}/modern`">策略详情</a>
        <button class="codex-terminal-btn secondary" type="button" :disabled="loading" @click="refreshStatus">刷新连接</button>
        <button class="codex-terminal-btn primary" type="button" :disabled="loading || !bridgeReady || Boolean(activeSession)" @click="startSession">
          启动 Codex
        </button>
        <button class="codex-terminal-btn secondary" type="button" :disabled="!activeSession || !bridgeReady" @click="reconnectSession">
          接回
        </button>
        <button class="codex-terminal-btn secondary" type="button" :disabled="!activeSession" @click="killSession">
          结束会话
        </button>
      </div>
    </header>

    <div class="codex-strategy-grid">
      <section class="codex-terminal-panel codex-strategy-terminal">
        <div class="codex-terminal-section-head">
          <div>
            <h3>开发者终端</h3>
            <span>{{ activeSession?.session_id || '尚未启动会话' }}</span>
          </div>
          <code>{{ workspacePath || '独立工作区将在启动时创建' }}</code>
        </div>
        <div class="codex-terminal-screen">
          <div v-if="bridgeReady" ref="terminalElement" class="codex-terminal-xterm" />
          <pre v-else>$ codex bridge status
codex: {{ status?.codex.version || status?.codex.error || 'loading' }}
transport: {{ status?.transport.kind || 'loading' }}
reason: {{ status?.transport.reason || '-' }}</pre>
        </div>
      </section>

      <aside class="codex-terminal-panel codex-strategy-side">
        <div class="codex-terminal-section-head">
          <div>
            <h3>策略上下文</h3>
            <span>{{ dataLoading ? '读取中' : name }}</span>
          </div>
          <strong class="codex-strategy-score">{{ analysisScore }}</strong>
        </div>

        <div class="codex-result-metrics compact">
          <article v-for="metric in metricCards" :key="metric.label">
            <span>{{ metric.label }}</span>
            <strong>{{ metric.value }}</strong>
          </article>
        </div>

        <CodexNetValueMiniChart :data="netValue" />

        <div class="codex-strategy-actions">
          <button class="codex-terminal-btn secondary" type="button" :disabled="backtestProgress.running" @click="runCurrentBacktest">
            {{ backtestProgress.running ? backtestLabel : '回测当前策略' }}
          </button>
          <button class="codex-terminal-btn secondary" type="button" :disabled="dataLoading" @click="loadStrategyData">
            刷新分析
          </button>
        </div>

        <div class="codex-strategy-import">
          <div class="codex-terminal-section-head">
            <h3>导入策略库</h3>
            <span>显式发布候选</span>
          </div>
          <label class="codex-terminal-field">
            <span>策略名</span>
            <input v-model="importName" type="text" />
          </label>
          <label class="codex-terminal-field">
            <span>工作区相对目录</span>
            <input v-model="importSourceDir" type="text" />
          </label>
          <label class="codex-terminal-toggle">
            <input v-model="importOverwrite" type="checkbox" />
            <span>允许覆盖同名策略</span>
          </label>
          <button class="codex-terminal-btn primary" type="button" :disabled="!activeSession" @click="importStrategy">
            导入策略库
          </button>
        </div>

        <div class="codex-strategy-notes">
          <span>保留完整 Codex CLI</span>
          <p>策略生成、代码编辑、测试命令和文件操作都在终端内完成。Web 只提供上下文、回测和入库按钮。</p>
        </div>
      </aside>
    </div>

    <div v-if="actionError || actionMessage" class="codex-strategy-feedback" :class="{ danger: actionError }">
      {{ actionError || actionMessage }}
    </div>
  </section>
</template>
