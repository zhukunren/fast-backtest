<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { FitAddon } from '@xterm/addon-fit'
import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { fetchLibraryCatalog, fetchLibraryNetValue } from '../../api/library'
import {
  createCodexTerminalSession,
  cleanupCodexTerminalSessions,
  fetchCodexTerminalSessions,
  fetchCodexTerminalStatus,
  fetchCodexTerminalTranscript,
  issueCodexTerminalAttachToken,
  markCodexTerminalExit,
  markCodexTerminalRunning,
  requestCodexTerminalKill,
  reconcileCodexTerminalSessions,
  type CodexLaunchPlan,
  type CodexTerminalSession,
  type CodexTerminalStatus,
} from '../../api/codexTerminal'
import type { NetValuePayload, StrategyLibraryItem } from '../../types/library'
import CodexNetValueMiniChart from './CodexNetValueMiniChart.vue'

const status = ref<CodexTerminalStatus | null>(null)
const sessions = ref<CodexTerminalSession[]>([])
const launchPlan = ref<CodexLaunchPlan | null>(null)
const loading = ref(false)
const actionMessage = ref('')
const actionError = ref('')
const transcriptVisible = ref(false)
const transcriptLines = ref<string[]>([])
const cleanupVisible = ref(false)
const cleanupLines = ref<string[]>([])
const libraryItems = ref<StrategyLibraryItem[]>([])
const selectedStrategyName = ref('')
const selectedNetValue = ref<NetValuePayload | null>(null)
const resultLoading = ref(false)
const resultError = ref('')
const terminalElement = ref<HTMLElement | null>(null)

let terminal: Terminal | null = null
let fitAddon: FitAddon | null = null
let socket: WebSocket | null = null
let activeSessionId = ''

const bridgeReady = computed(() => Boolean(status.value?.codex.available && status.value?.transport.available))
const policyLine = computed(() => {
  const policy = status.value?.policy
  if (!policy) return ''
  return `${policy.default_sandbox} / ${policy.default_approval}`
})
const assistantState = computed(() => {
  if (!status.value?.codex.available) return '助手未就绪'
  if (!status.value?.transport.available) return '等待连接服务'
  if (activeSessionId) return '会话进行中'
  return '可以开始'
})
const assistantHint = computed(() => {
  if (!status.value?.codex.available) return '本机 Codex CLI 不可用，请先检查安装和登录状态。'
  if (!status.value?.transport.available) return '终端连接服务未启动，请先启动 sidecar。'
  if (activeSessionId) return '正在通过真实 Codex CLI 会话工作，可随时结束或查看策略结果。'
  return '点击开始后，会打开一个独立工作区中的 AI 策略助手会话。'
})
const terminalLines = computed(() => {
  const lines: string[] = []
  if (!status.value) {
    lines.push('$ codex bridge status')
    lines.push('waiting for status payload')
    return lines
  }
  lines.push('$ codex bridge status')
  lines.push(`codex: ${status.value.codex.available ? status.value.codex.version : status.value.codex.error || 'unavailable'}`)
  lines.push(`transport: ${status.value.transport.kind}`)
  if (status.value.transport.reason) {
    lines.push(`reason: ${status.value.transport.reason}`)
  }
  if (launchPlan.value) {
    lines.push('')
    lines.push('$ launch argv')
    lines.push(launchPlan.value.argv.join(' '))
  }
  if (actionMessage.value) {
    lines.push('')
    lines.push(actionMessage.value)
  }
  if (actionError.value) {
    lines.push('')
    lines.push(actionError.value)
  }
  return lines
})
const selectedStrategy = computed(() => libraryItems.value.find(item => item.name === selectedStrategyName.value) || null)
const resultMetrics = computed(() => {
  const item = selectedStrategy.value
  return [
    { label: '累计收益', value: formatPercent(item?.cum_return) },
    { label: '最大回撤', value: formatPercent(item?.max_drawdown) },
    { label: '胜率', value: formatPercent(item?.win_rate) },
    { label: '交易数', value: formatPlain(item?.trade_count, 0) },
  ]
})

async function refreshAll() {
  loading.value = true
  actionError.value = ''
  try {
    const [nextStatus, nextSessions] = await Promise.all([
      fetchCodexTerminalStatus(),
      fetchCodexTerminalSessions(),
    ])
    status.value = nextStatus
    sessions.value = nextSessions.sessions
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : 'request_failed'
  } finally {
    loading.value = false
  }
}

async function loadLibraryPanel() {
  resultLoading.value = true
  resultError.value = ''
  try {
    const catalog = await fetchLibraryCatalog()
    libraryItems.value = Array.isArray(catalog.items) ? catalog.items : []
    if (!selectedStrategyName.value && libraryItems.value.length) {
      selectedStrategyName.value = libraryItems.value[0].name
    }
    if (selectedStrategyName.value) {
      selectedNetValue.value = await fetchLibraryNetValue(selectedStrategyName.value)
    }
  } catch (err) {
    resultError.value = err instanceof Error ? err.message : 'request_failed'
  } finally {
    resultLoading.value = false
  }
}

async function selectStrategy(name: string) {
  selectedStrategyName.value = name
  selectedNetValue.value = null
  if (!name) return
  resultLoading.value = true
  resultError.value = ''
  try {
    selectedNetValue.value = await fetchLibraryNetValue(name)
  } catch (err) {
    resultError.value = err instanceof Error ? err.message : 'request_failed'
  } finally {
    resultLoading.value = false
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

function openStrategyDetail() {
  if (!selectedStrategyName.value) return
  window.open(`/strategy/${encodeURIComponent(selectedStrategyName.value)}/modern`, '_blank', 'noopener,noreferrer')
}

async function startSession() {
  loading.value = true
  actionError.value = ''
  actionMessage.value = ''
  const response = await createCodexTerminalSession({
    prompt: '',
    no_alt_screen: true,
  })
  loading.value = false
  if (!response.ok) {
    const payload = response.data
    if (payload?.detail?.launch_plan) {
      launchPlan.value = payload.detail.launch_plan
    }
    actionError.value = payload?.message || payload?.error || `session start failed: ${response.status}`
    return
  }
  const session = response.data?.session
  const wsUrl = status.value?.transport.websocket_url
  if (!session || !wsUrl) {
    actionError.value = 'sidecar websocket url is unavailable'
    return
  }
  launchPlan.value = session.launch_plan
  actionMessage.value = `session created: ${session.session_id}`.trim()
  await refreshAll()
  await connectTerminal(wsUrl, session.launch_plan, session.terminal_token || '')
  activeSessionId = session.session_id
}

async function connectTerminal(wsUrl: string, plan: CodexLaunchPlan, terminalToken: string, mode: 'start' | 'attach' = 'start') {
  await nextTick()
  if (!terminalElement.value) {
    actionError.value = 'terminal element is not ready'
    return
  }
  disposeTerminal()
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
      void refreshAll()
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

async function killSession() {
  if (!activeSessionId) return
  await requestCodexTerminalKill(activeSessionId)
  if (socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: 'kill' }))
  }
  actionMessage.value = `kill requested: ${activeSessionId}`
  await refreshAll()
}

async function attachSession(session: CodexTerminalSession) {
  const wsUrl = status.value?.transport.websocket_url
  if (!wsUrl) {
    actionError.value = 'sidecar websocket url is unavailable'
    return
  }
  const response = await issueCodexTerminalAttachToken(session.session_id)
  if (!response.ok || !response.data?.session?.terminal_token) {
    actionError.value = `attach token failed: ${response.status}`
    return
  }
  activeSessionId = session.session_id
  launchPlan.value = response.data.session.launch_plan
  await connectTerminal(wsUrl, response.data.session.launch_plan, response.data.session.terminal_token, 'attach')
}

async function loadTranscript(session: CodexTerminalSession) {
  const payload = await fetchCodexTerminalTranscript(session.session_id, 200)
  transcriptLines.value = payload.entries.map(entry => JSON.stringify(entry))
  transcriptVisible.value = true
}

async function reconcileSessions() {
  const response = await reconcileCodexTerminalSessions()
  if (!response.ok) {
    actionError.value = `reconcile failed: ${response.status}`
    return
  }
  actionMessage.value = `reconcile changed: ${response.data?.changed.length || 0}`
  await refreshAll()
}

async function previewCleanup() {
  const response = await cleanupCodexTerminalSessions(false)
  if (!response.ok || !response.data) {
    actionError.value = `cleanup preview failed: ${response.status}`
    return
  }
  cleanupLines.value = response.data.candidates.map(item => JSON.stringify(item))
  cleanupVisible.value = true
}

function resizeTerminal() {
  if (!fitAddon || !socket || socket.readyState !== WebSocket.OPEN) return
  fitAddon.fit()
  const dims = fitAddon.proposeDimensions()
  if (dims) {
    socket.send(JSON.stringify({ type: 'resize', cols: dims.cols, rows: dims.rows }))
  }
}

function disposeTerminal() {
  if (socket) {
    try {
      socket.send(JSON.stringify({ type: 'kill' }))
    } catch {
      // best-effort cleanup
    }
    socket.close()
    socket = null
  }
  terminal?.dispose()
  terminal = null
  fitAddon = null
  activeSessionId = ''
}

onMounted(() => {
  void refreshAll()
  void loadLibraryPanel()
  window.addEventListener('resize', resizeTerminal)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeTerminal)
  disposeTerminal()
})
</script>

<template>
  <section class="codex-terminal-page">
    <div class="codex-assistant-hero">
      <div>
        <p class="codex-terminal-kicker">AI Strategy Assistant</p>
        <h2>策略助手工作台</h2>
        <p class="codex-assistant-subtitle">{{ assistantHint }}</p>
      </div>
      <div class="codex-terminal-actions">
        <button class="codex-terminal-btn secondary" type="button" :disabled="loading" @click="refreshAll">
          刷新
        </button>
        <button class="codex-terminal-btn secondary" type="button" :disabled="loading" @click="reconcileSessions">
          同步状态
        </button>
        <button class="codex-terminal-btn secondary" type="button" :disabled="loading" @click="previewCleanup">
          清理预览
        </button>
        <button class="codex-terminal-btn primary" type="button" :disabled="loading || !bridgeReady" @click="startSession">
          开始策略助手
        </button>
        <button class="codex-terminal-btn secondary" type="button" :disabled="!activeSessionId" @click="killSession">
          结束会话
        </button>
      </div>
    </div>

    <div class="codex-terminal-status-grid">
      <article class="codex-terminal-status">
        <span class="codex-terminal-status-label">助手状态</span>
        <strong>{{ assistantState }}</strong>
        <small>{{ status?.codex.version || 'Codex CLI' }}</small>
      </article>
      <article class="codex-terminal-status">
        <span class="codex-terminal-status-label">连接服务</span>
        <strong>{{ status?.transport.available ? '已启用' : '未启用' }}</strong>
        <small>{{ status?.transport.reason || status?.transport.kind || 'pending' }}</small>
      </article>
      <article class="codex-terminal-status">
        <span class="codex-terminal-status-label">运行边界</span>
        <strong>{{ policyLine || '读取中' }}</strong>
        <small>独立工作区</small>
      </article>
      <article class="codex-terminal-status">
        <span class="codex-terminal-status-label">会话</span>
        <strong>{{ status?.sessions.active_count ?? 0 }} / {{ status?.sessions.known_count ?? 0 }}</strong>
        <small>active / known</small>
      </article>
    </div>

    <div class="codex-terminal-workspace">
      <section class="codex-terminal-panel codex-terminal-main codex-assistant-session">
        <div class="codex-terminal-section-head">
          <div>
            <h3>AI 助手会话</h3>
            <span>会话会在独立工作区中运行，策略结果可在下方查看。</span>
          </div>
        </div>
        <div class="codex-terminal-screen" aria-live="polite">
          <div v-if="bridgeReady" ref="terminalElement" class="codex-terminal-xterm" />
          <pre v-else>{{ terminalLines.join('\n') }}</pre>
        </div>
      </section>

      <aside class="codex-terminal-panel codex-terminal-side codex-assistant-guide">
        <div class="codex-guide-block">
          <span>当前流程</span>
          <strong>提出想法 → 生成候选 → 回测验证 → 查看结果</strong>
        </div>
        <div class="codex-guide-block">
          <span>发布边界</span>
          <strong>候选策略不会自动进入正式策略库</strong>
        </div>
        <div class="codex-guide-block">
          <span>工作区</span>
          <strong>每次会话独立隔离</strong>
        </div>
        <div class="codex-terminal-paths">
          <span>最近工作区</span>
          <code>{{ launchPlan?.cwd || status?.workspace.workspace_root || '-' }}</code>
        </div>
      </aside>
    </div>

    <section class="codex-terminal-panel codex-result-panel">
      <div class="codex-terminal-section-head">
        <div>
          <h3>策略库结果</h3>
          <span>{{ selectedStrategy?.title || selectedStrategyName || '未选择' }}</span>
        </div>
        <div class="codex-result-actions">
          <button class="codex-terminal-mini-btn" type="button" :disabled="resultLoading" @click="loadLibraryPanel">
            刷新
          </button>
          <button class="codex-terminal-mini-btn" type="button" :disabled="!selectedStrategyName" @click="openStrategyDetail">
            详情
          </button>
        </div>
      </div>
      <div class="codex-result-toolbar">
        <label class="codex-terminal-field codex-result-select">
          <span>策略</span>
          <select :value="selectedStrategyName" :disabled="resultLoading" @change="selectStrategy(($event.target as HTMLSelectElement).value)">
            <option v-for="item in libraryItems" :key="item.name" :value="item.name">
              {{ item.title || item.name }}
            </option>
          </select>
        </label>
      </div>
      <div class="codex-result-metrics">
        <article v-for="metric in resultMetrics" :key="metric.label">
          <span>{{ metric.label }}</span>
          <strong>{{ metric.value }}</strong>
        </article>
      </div>
      <div v-if="resultError" class="codex-result-empty">结果加载失败：{{ resultError }}</div>
      <div v-else-if="resultLoading" class="codex-result-empty">正在加载策略结果...</div>
      <CodexNetValueMiniChart v-else :data="selectedNetValue" />
    </section>

    <section class="codex-terminal-panel codex-terminal-sessions">
      <div class="codex-terminal-section-head">
        <h3>会话记录</h3>
        <span>{{ sessions.length }} 条</span>
      </div>
      <div v-if="sessions.length === 0" class="codex-terminal-empty">暂无会话</div>
      <div v-else class="codex-terminal-session-list">
        <article v-for="session in sessions" :key="session.session_id" class="codex-terminal-session">
          <strong>{{ session.session_id }}</strong>
          <span>{{ session.status }}</span>
          <code>{{ session.launch_plan.cwd }}</code>
          <div class="codex-terminal-session-actions">
            <button class="codex-terminal-mini-btn" type="button" :disabled="!bridgeReady" @click="attachSession(session)">
              接回
            </button>
            <button class="codex-terminal-mini-btn" type="button" @click="loadTranscript(session)">
              日志
            </button>
          </div>
        </article>
      </div>
    </section>

    <section v-if="transcriptVisible" class="codex-terminal-panel codex-terminal-transcript">
      <div class="codex-terminal-section-head">
        <h3>Transcript</h3>
        <button class="codex-terminal-mini-btn" type="button" @click="transcriptVisible = false">关闭</button>
      </div>
      <pre>{{ transcriptLines.join('\n') }}</pre>
    </section>

    <section v-if="cleanupVisible" class="codex-terminal-panel codex-terminal-transcript">
      <div class="codex-terminal-section-head">
        <h3>Cleanup Preview</h3>
        <button class="codex-terminal-mini-btn" type="button" @click="cleanupVisible = false">关闭</button>
      </div>
      <pre>{{ cleanupLines.join('\n') }}</pre>
    </section>
  </section>
</template>
