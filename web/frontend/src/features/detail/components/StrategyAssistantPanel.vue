<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import AssistantDiagnosticSummary from './AssistantDiagnosticSummary.vue'
import ResearchMarkdown from '../../../components/ResearchMarkdown.vue'
import { readLocalState, writeLocalState } from '../../../utils/localState'
import { createClientId } from '../../../utils/clientId'
import { registerLocalTaskPolling, trackAssistant } from '../../../stores/workspaceTasks'
import { Download, MessageCircle, Plus, Send, Square, X } from '@lucide/vue'
import { storeAdminToken } from '../../../api/admin-auth'
import { HttpError } from '../../../api/http'
import {
  assistantConversation,
  assistantConversations,
  assistantFiles,
  assistantStatus,
  cancelAssistant,
  createAssistantConversation,
  downloadAssistantFile,
  sendAssistantMessage,
  type AssistantConversation,
  type AssistantFile,
  type AssistantStatus,
} from '../../../api/strategyAssistant'

const props = defineProps<{
  name: string
  title: string
  generation: string
  context?: string
  conversationId?: string
}>()
const emit = defineEmits<{ close: []; locate: [target: { kind: 'date' | 'stock'; value: string }] }>()
const panel = ref<HTMLElement | null>(null)
const closeButton = ref<HTMLButtonElement | null>(null)
const transcript = ref<HTMLElement | null>(null)
const conversations = ref<AssistantConversation[]>([])
const selected = ref<AssistantConversation | null>(null)
const status = ref<AssistantStatus | null>(null)
const files = ref<AssistantFile[]>([])
const draft = ref(''),
  model = ref(''),
  error = ref(''),
  token = ref('')
const loading = ref(true),
  pending = ref(false),
  authRequired = ref(false)
const active = computed(() => Boolean(selected.value?.active_job))
const scope = computed(() => selected.value?.scope)
const changedVersion = computed(() => Boolean(selected.value && scope.value?.generation_id !== props.generation))
const following = ref(true),
  hasNewContent = ref(false),
  copiedId = ref('')
const draftFeedback = ref('')
const wideScreen = window.matchMedia('(min-width: 1100px)')
const docked = ref(wideScreen.matches)
const panelWidth = ref(Math.max(360, Math.min(640, Number(readLocalState('jshs.assistant-width', 460)) || 460)))
const draftKey = computed(
  () => `jshs.assistant-draft.v1:${props.name}:${selected.value?.id || `new:${props.generation}`}`,
)
let submission: { text: string; id: string } | null = null
let restoringDraft = false
function restoreDraft() {
  restoringDraft = true
  const saved = readLocalState<unknown>(draftKey.value, '')
  draft.value = typeof saved === 'string' ? saved.slice(0, 12000) : ''
  submission = null
  const pending = readLocalState<{ text?: unknown; id?: unknown } | null>(`${draftKey.value}:submission`, null)
  if (
    pending &&
    typeof pending.text === 'string' &&
    typeof pending.id === 'string' &&
    /^[a-zA-Z0-9-]{8,80}$/.test(pending.id) &&
    pending.text === draft.value.trim()
  ) {
    if (selected.value?.messages.some((message) => message.role === 'user' && message.request_id === pending.id)) {
      draft.value = ''
      writeLocalState(draftKey.value, null)
      writeLocalState(`${draftKey.value}:submission`, null)
    } else submission = { text: pending.text, id: pending.id }
  }
  draftFeedback.value = draft.value ? '已恢复未发送的问题' : ''
  restoringDraft = false
}
watch(draftKey, restoreDraft, { flush: 'sync' })
watch(
  draft,
  (value) => {
    if (restoringDraft) return
    draftFeedback.value = writeLocalState(draftKey.value, value || null)
      ? value
        ? '问题草稿已保存'
        : ''
      : '浏览器无法保存草稿'
  },
  { flush: 'sync' },
)
function onTranscriptScroll() {
  const element = transcript.value
  if (!element) return
  following.value = element.scrollHeight - element.scrollTop - element.clientHeight < 64
  if (following.value) hasNewContent.value = false
}
function updateLayout() {
  docked.value = wideScreen.matches
  if (docked.value) {
    document.body.dataset.assistantDocked = 'true'
    document.body.style.setProperty('--assistant-width', `${panelWidth.value}px`)
    document.body.style.overflow = previousOverflow
  } else {
    delete document.body.dataset.assistantDocked
    document.body.style.overflow = 'hidden'
  }
}
watch(panelWidth, () => {
  writeLocalState('jshs.assistant-width', panelWidth.value)
  updateLayout()
})
async function copyMessage(id: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedId.value = id
  } catch {
    error.value = '复制失败，可以选择回复文字后手动复制。'
  }
}
function includeContext() {
  if (!props.context || changedVersion.value) return
  draft.value = `${draft.value}${draft.value ? '\n\n' : ''}请分析当前查看内容：${props.context}`.slice(0, 12000)
}
function locate(target: { kind: 'date' | 'stock'; value: string }) {
  if (changedVersion.value) return
  emit('locate', target)
  if (!docked.value) emit('close')
}
const artifactLabels: Record<string, string> = {
  pending: '等待执行',
  queued: '排队中',
  running: '回测中',
  completed: '已完成',
  success: '已完成',
  failed: '失败',
  cancelled: '已取消',
}
const examples = [
  '这个策略的具体择时条件是什么？',
  '请分析最近一个交易日的信号和成交情况',
  '当前回测的主要回撤来自哪些交易？',
]
let timer: ReturnType<typeof setTimeout> | undefined
let pollFailures = 0
const releaseTaskPolling = registerLocalTaskPolling(
  (task) => task.kind === 'assistant' && task.name === props.name && task.id === selected.value?.id,
)
let epoch = 0,
  disposed = false
let controller = new AbortController()
let returnFocus: HTMLElement | null = null,
  previousOverflow = ''

function fail(reason: unknown) {
  if (reason instanceof HttpError && reason.status === 401) {
    authRequired.value = true
    error.value = '请输入有效的管理员令牌。'
  } else error.value = reason instanceof Error ? reason.message : '分析服务暂不可用，请稍后重试'
}
function resetPolling() {
  epoch += 1
  pollFailures = 0
  clearTimeout(timer)
  controller.abort()
  controller = new AbortController()
}
async function refreshFiles(currentEpoch: number) {
  if (!selected.value) return
  const result = await assistantFiles(props.name, selected.value.id, controller.signal)
  if (!disposed && currentEpoch === epoch) files.value = result.files
}
function schedulePoll() {
  clearTimeout(timer)
  if (!active.value || disposed || authRequired.value || pollFailures >= 4) return
  const currentEpoch = epoch,
    cid = selected.value!.id
  timer = setTimeout(
    async () => {
      try {
        const result = await assistantConversation(props.name, cid, controller.signal)
        if (disposed || currentEpoch !== epoch) return
        pollFailures = 0
        const changed = JSON.stringify(selected.value?.messages) !== JSON.stringify(result.conversation.messages)
        selected.value = result.conversation
        trackAssistant(props.name, result.conversation)
        if (following.value) await scrollToEnd()
        else if (changed) hasNewContent.value = true
        if (!active.value) await refreshFiles(currentEpoch)
      } catch (reason) {
        if (!disposed && currentEpoch === epoch) {
          fail(reason)
          if (reason instanceof HttpError && [401, 403, 404].includes(reason.status)) return
          pollFailures += 1
        }
      }
      if (!disposed && currentEpoch === epoch) schedulePoll()
    },
    1200 * 2 ** pollFailures,
  )
}
async function scrollToEnd() {
  following.value = true
  hasNewContent.value = false
  await nextTick()
  if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
}
async function choose(cid: string) {
  resetPolling()
  const currentEpoch = epoch
  pending.value = true
  error.value = ''
  files.value = []
  try {
    const result = await assistantConversation(props.name, cid, controller.signal)
    if (disposed || currentEpoch !== epoch) return
    selected.value = result.conversation
    trackAssistant(props.name, result.conversation)
    if (!active.value) await refreshFiles(currentEpoch)
    schedulePoll()
    await scrollToEnd()
  } catch (reason) {
    if (!disposed && currentEpoch === epoch) fail(reason)
  } finally {
    if (!disposed && currentEpoch === epoch) pending.value = false
  }
}
function newConversation() {
  resetPolling()
  selected.value = null
  files.value = []
  error.value = ''
  submission = null
}
async function load() {
  resetPolling()
  const currentEpoch = epoch
  loading.value = true
  error.value = ''
  try {
    // Establish the owner cookie before starting any parallel requests.
    const history = await assistantConversations(props.name, controller.signal)
    if (disposed || currentEpoch !== epoch) return
    conversations.value = history.conversations
    const ready = await assistantStatus(props.name, controller.signal)
    if (disposed || currentEpoch !== epoch) return
    status.value = ready
    authRequired.value = false
    model.value = ready.models.find((item) => item.default)?.id || ready.models[0]?.id || ''
    const previous =
      conversations.value.find((item) => item.id === props.conversationId) ||
      conversations.value.find((item) => item.scope.generation_id === props.generation)
    if (previous) await choose(previous.id)
  } catch (reason) {
    if (!disposed && currentEpoch === epoch) fail(reason)
  } finally {
    if (!disposed) loading.value = false
  }
}
async function authorize() {
  storeAdminToken(token.value.trim())
  await load()
}
async function send() {
  const text = draft.value.trim()
  const submittedDraftKey = draftKey.value
  if (!text || pending.value || active.value || !status.value?.authenticated) return
  pending.value = true
  error.value = ''
  const currentEpoch = epoch
  try {
    if (!submission || submission.text !== text) submission = { text, id: createClientId() }
    const requestId = submission.id
    if (!selected.value) {
      const created = await createAssistantConversation(props.name, props.generation)
      if (disposed || currentEpoch !== epoch) return
      selected.value = created
      submission = { text, id: requestId }
      draft.value = text
      conversations.value.unshift(created)
    }
    const sentKey = draftKey.value
    writeLocalState(`${sentKey}:submission`, { text, id: requestId })
    if (sentKey !== submittedDraftKey) writeLocalState(submittedDraftKey, null)
    const result = await sendAssistantMessage(props.name, selected.value.id, text, requestId, model.value)
    // A response can arrive after the panel closes; still track the accepted task and clear its submitted draft.
    trackAssistant(props.name, result)
    writeLocalState(sentKey, null)
    writeLocalState(`${sentKey}:submission`, null)
    if (disposed || currentEpoch !== epoch) return
    selected.value = result
    conversations.value = [result, ...conversations.value.filter((item) => item.id !== result.id)]
    draft.value = ''
    writeLocalState(submittedDraftKey, null)
    submission = null
    files.value = []
    schedulePoll()
    await scrollToEnd()
  } catch (reason) {
    if (!disposed && currentEpoch === epoch) {
      fail(reason)
      if (selected.value) {
        try {
          const result = await assistantConversation(props.name, selected.value.id, controller.signal)
          if (!disposed && currentEpoch === epoch) {
            selected.value = result.conversation
            trackAssistant(props.name, result.conversation)
            schedulePoll()
          }
        } catch {
          /* Retain the question and request ID for a safe retry. */
        }
      }
    }
  } finally {
    if (!disposed) pending.value = false
  }
}
async function stop() {
  if (!selected.value || pending.value) return
  pending.value = true
  const currentEpoch = epoch
  try {
    const result = await cancelAssistant(props.name, selected.value.id)
    if (!disposed && currentEpoch === epoch) {
      selected.value = result
      trackAssistant(props.name, result)
      schedulePoll()
    }
  } catch (reason) {
    if (!disposed && currentEpoch === epoch) fail(reason)
  } finally {
    if (!disposed) pending.value = false
  }
}
async function download(file: AssistantFile) {
  if (!selected.value) return
  try {
    const blob = await downloadAssistantFile(props.name, selected.value.id, file.path)
    if (disposed) return
    const url = URL.createObjectURL(blob),
      anchor = document.createElement('a')
    anchor.href = url
    anchor.download = file.path.split('/').at(-1) || 'analysis'
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (reason) {
    if (!disposed) fail(reason)
  }
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    emit('close')
    return
  }
  if (event.key !== 'Tab' || docked.value) return
  const nodes = Array.from(
    panel.value?.querySelectorAll<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), textarea:not(:disabled), select:not(:disabled), a[href]',
    ) || [],
  )
  if (event.shiftKey && document.activeElement === nodes[0]) {
    event.preventDefault()
    nodes.at(-1)?.focus()
  } else if (!event.shiftKey && document.activeElement === nodes.at(-1)) {
    event.preventDefault()
    nodes[0]?.focus()
  }
}
onMounted(async () => {
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  previousOverflow = document.body.style.overflow
  restoreDraft()
  updateLayout()
  wideScreen.addEventListener('change', updateLayout)
  closeButton.value?.focus()
  await load()
})
onBeforeUnmount(() => {
  disposed = true
  releaseTaskPolling()
  resetPolling()
  wideScreen.removeEventListener('change', updateLayout)
  delete document.body.dataset.assistantDocked
  document.body.style.removeProperty('--assistant-width')
  document.body.style.overflow = previousOverflow
  if (returnFocus?.isConnected) returnFocus.focus()
})
</script>

<template>
  <Teleport to="body">
    <div
      class="assistant-backdrop"
      :class="{ 'is-docked': docked }"
      :style="{ '--assistant-panel-width': `${panelWidth}px` }"
      @mousedown.self="emit('close')"
    >
      <section
        ref="panel"
        class="strategy-assistant"
        role="dialog"
        :aria-modal="!docked"
        aria-labelledby="assistant-title"
        @keydown="keydown"
      >
        <header class="assistant-heading">
          <div>
            <span><MessageCircle :size="15" />AI 助手</span>
            <h2 id="assistant-title">{{ title }}</h2>
          </div>
          <button
            ref="closeButton"
            type="button"
            class="assistant-icon"
            aria-label="关闭 AI 助手"
            @click="emit('close')"
          >
            <X :size="20" />
          </button>
        </header>
        <label v-if="docked" class="assistant-width-control"
          >面板宽度<input
            v-model.number="panelWidth"
            type="range"
            min="360"
            max="640"
            step="20"
            aria-label="AI 面板宽度"
        /></label>
        <div class="assistant-toolbar">
          <select
            aria-label="分析会话"
            :value="selected?.id || ''"
            :disabled="pending || loading"
            @change="
              ($event.target as HTMLSelectElement).value
                ? choose(($event.target as HTMLSelectElement).value)
                : newConversation()
            "
          >
            <option value="">新分析</option>
            <option v-for="item in conversations" :key="item.id" :value="item.id">{{ item.title }}</option>
          </select>
          <button type="button" class="secondary-btn" :disabled="pending" @click="newConversation">
            <Plus :size="14" />新分析
          </button>
        </div>
        <p class="assistant-scope">
          {{
            scope?.definition_only || (!scope && !generation)
              ? '当前策略定义 · 暂无历史回测'
              : `回测区间 ${scope?.start || '—'} 至 ${scope?.end || '—'}`
          }}
          · 源码受保护
        </p>
        <p v-if="changedVersion" class="assistant-notice">此会话关联此前的回测版本。新建分析可使用页面当前结果。</p>
        <p v-if="scope && !scope.source_matches_run" class="assistant-notice">
          当前定义与历史源码未验证一致，历史原因分析存在证据限制，诊断重跑暂不可用。
        </p>
        <form v-if="authRequired" class="assistant-auth" @submit.prevent="authorize">
          <label for="assistant-token">管理员令牌</label
          ><input id="assistant-token" v-model="token" type="password" autocomplete="off" />
          <button class="primary-btn" :disabled="!token.trim() || loading">连接</button>
        </form>
        <p v-if="error" class="assistant-error" role="alert">
          {{ error }} <button v-if="!authRequired" type="button" @click="load">重新连接</button>
        </p>
        <div
          key="assistant-transcript"
          ref="transcript"
          class="assistant-transcript"
          role="log"
          aria-label="AI 助手对话"
          aria-live="polite"
          aria-relevant="additions"
          @scroll="onTranscriptScroll"
        >
          <p v-if="loading" role="status">正在连接分析服务…</p>
          <div v-else-if="!selected?.messages.length" class="assistant-welcome">
            <MessageCircle :size="28" />
            <h3>从一个具体问题开始</h3>
            <p>可以解释策略、追踪未成交原因、分析信号，或重新回测验证。新分析结果单独保存。</p>
            <button v-for="example in examples" :key="example" type="button" @click="draft = example">
              {{ example }}
            </button>
          </div>
          <article
            v-for="message in selected?.messages || []"
            :key="message.id"
            class="assistant-message"
            :class="message.role"
          >
            <strong>{{ message.role === 'user' ? '你' : 'AI 助手' }}</strong>
            <ResearchMarkdown
              v-if="message.role === 'assistant'"
              class="assistant-answer"
              :text="message.text"
              :evidence-enabled="!changedVersion"
              @locate="locate"
            />
            <p v-else class="assistant-answer">{{ message.text }}</p>
            <button
              v-if="message.role === 'assistant' && message.text"
              class="assistant-copy"
              type="button"
              @click="copyMessage(message.id, message.text)"
            >
              {{ copiedId === message.id ? '已复制' : '复制回复' }}
            </button>
            <p v-if="message.status === 'streaming'" class="assistant-activity" role="status">
              {{ message.activity || '正在分析…' }}
            </p>
            <p v-if="message.error" class="assistant-error">{{ message.error }}</p>
            <p v-for="artifact in message.artifacts || []" :key="artifact.request_id" class="assistant-evidence">
              诊断回测：{{ artifactLabels[artifact.status] || '状态待确认'
              }}{{ artifact.error ? ` · ${artifact.error}` : '' }}
            </p>
          </article>
        </div>
        <button v-if="hasNewContent" type="button" class="assistant-new-content" @click="scrollToEnd">
          有新内容 · 回到最新回复
        </button>
        <AssistantDiagnosticSummary
          v-if="selected && !active"
          :name="name"
          :conversation-id="selected.id"
          :files="files"
        />
        <div v-if="files.length && !active" class="assistant-files" aria-label="分析产物">
          <button v-for="file in files" :key="file.path" type="button" @click="download(file)">
            <Download :size="13" />{{ file.path }}
          </button>
        </div>
        <form class="assistant-composer" @submit.prevent="send">
          <button v-if="context && !changedVersion" type="button" class="assistant-context" @click="includeContext">
            带入当前查看内容：{{ context }}
          </button>
          <textarea
            v-model="draft"
            aria-label="策略问题"
            placeholder="询问这个策略或相关回测结果…"
            maxlength="12000"
            rows="3"
            :disabled="loading || authRequired || pending"
          />
          <div class="assistant-compose-actions">
            <select v-model="model" aria-label="分析模型" :disabled="active || pending">
              <option v-for="item in status?.models || []" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
            <button v-if="active" class="secondary-btn" type="button" :disabled="pending" @click="stop">
              <Square :size="13" />停止分析
            </button>
            <button
              v-else
              class="primary-btn"
              type="submit"
              :disabled="!draft.trim() || pending || loading || !status?.authenticated"
            >
              <Send :size="13" />{{ pending ? '正在提交' : '发送问题' }}
            </button>
          </div>
          <p v-if="status && !status.authenticated" class="assistant-notice">请联系管理员连接 Codex 服务。</p>
          <p v-if="draftFeedback" class="assistant-footnote" role="status">{{ draftFeedback }}</p>
          <p class="assistant-footnote">仅讨论本策略。关闭面板后分析继续，可重新打开查看或停止。</p>
        </form>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
@import './strategy-assistant.css';
</style>
