<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { CircleHelp, X } from '@lucide/vue'
import { isDarkMode } from '../../stores/themeStore'

const props = defineProps<{ engine: string }>()
const engines = ['slot_broker', 'fixed_rebalance', 'target_weight'] as const
type DemoEngine = (typeof engines)[number]
const supportedEngine = (value: string): DemoEngine =>
  engines.includes(value as DemoEngine) ? (value as DemoEngine) : 'slot_broker'
const trigger = ref<HTMLButtonElement | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)
const frame = ref<HTMLIFrameElement | null>(null)
const opened = ref(false)
const ready = ref(false)
const frameHeight = ref(900)
const demoEngine = ref<DemoEngine>(supportedEngine(props.engine))
const source = `${import.meta.env.BASE_URL}portfolio-rules/index.html`
const themeVariables = [
  '--ui-surface',
  '--ui-surface-subtle',
  '--ui-surface-hover',
  '--ui-text',
  '--ui-text-muted',
  '--ui-border',
  '--ui-primary',
  '--ui-primary-hover',
  '--ui-primary-border',
  '--ui-on-primary',
  '--ui-primary-soft',
  '--ui-accent',
  '--ui-danger',
  '--ui-focus-outline',
  '--ui-font-sans',
]
let previousOverflow: string | null = null

function configure() {
  if (!opened.value || !frame.value?.contentWindow) return
  const style = getComputedStyle(document.documentElement)
  frame.value.contentWindow.postMessage(
    {
      type: 'portfolio-rules:configure',
      engine: demoEngine.value,
      theme: isDarkMode.value ? 'dark' : 'light',
      variables: Object.fromEntries(themeVariables.map((name) => [name, style.getPropertyValue(name).trim()])),
    },
    '*',
  )
}

async function open(engine = supportedEngine(props.engine)) {
  if (opened.value) return
  demoEngine.value = engine
  ready.value = false
  opened.value = true
  previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  await nextTick()
  dialog.value?.showModal()
}

function restoreScroll() {
  if (previousOverflow === null) return
  document.body.style.overflow = previousOverflow
  previousOverflow = null
}

function close() {
  dialog.value?.close()
  opened.value = false
  restoreScroll()
  void nextTick(() => trigger.value?.focus())
}

function receiveMessage(event: MessageEvent) {
  if (!opened.value || !frame.value?.contentWindow || event.source !== frame.value.contentWindow) return
  const data = event.data
  if (!data || typeof data !== 'object') return
  if (data.type === 'portfolio-rules:ready') {
    ready.value = true
    configure()
  } else if (data.type === 'portfolio-rules:resize' && Number.isFinite(data.height)) {
    frameHeight.value = Math.max(300, Math.min(5000, Math.ceil(data.height)))
  } else if (data.type === 'portfolio-rules:selection' && engines.includes(data.engine)) {
    demoEngine.value = data.engine
  } else if (data.type === 'portfolio-rules:close') {
    close()
  }
}

function handleLoad() {
  configure()
}

watch(isDarkMode, configure)
watch(
  () => props.engine,
  (engine) => {
    demoEngine.value = supportedEngine(engine)
    configure()
  },
)
onMounted(() => {
  window.addEventListener('message', receiveMessage)
  const requested = new URLSearchParams(window.location.search).get('portfolio_demo')
  if (requested !== null) void open(supportedEngine(requested || props.engine))
})
onBeforeUnmount(() => {
  window.removeEventListener('message', receiveMessage)
  dialog.value?.close()
  restoreScroll()
})
</script>

<template>
  <div class="portfolio-rules-demo">
    <button ref="trigger" class="demo-trigger" type="button" @click="open()">
      <CircleHelp :size="15" aria-hidden="true" />持仓规则演示
    </button>
    <Teleport to="body">
      <dialog
        v-if="opened"
        ref="dialog"
        class="portfolio-demo-dialog"
        aria-labelledby="portfolio-demo-title"
        @cancel.prevent="close"
        @click="$event.target === dialog && close()"
      >
        <header class="demo-dialog-heading">
          <div>
            <h2 id="portfolio-demo-title">持仓规则演示</h2>
            <p>查看三种组合方式的买卖、实际持仓与现金变化。</p>
          </div>
          <button class="demo-close" type="button" aria-label="关闭持仓规则演示" autofocus @click="close">
            <X :size="18" aria-hidden="true" />
          </button>
        </header>
        <div class="demo-dialog-content">
          <p v-if="!ready" class="demo-loading" role="status">正在加载演示…</p>
          <iframe
            ref="frame"
            :src="source"
            title="三种组合持仓规则交互演示"
            sandbox="allow-scripts"
            :style="{ height: `${frameHeight}px` }"
            @load="handleLoad"
          />
        </div>
      </dialog>
    </Teleport>
  </div>
</template>

<style scoped>
.demo-trigger,
.demo-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 36px;
  padding: 8px 12px;
  border: 1px solid var(--ui-border);
  border-radius: 6px;
  background: var(--ui-surface);
  color: var(--ui-text-muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.demo-trigger:hover,
.demo-close:hover {
  background: var(--ui-surface-hover);
  color: var(--ui-brand);
}
.demo-trigger:focus-visible,
.demo-close:focus-visible {
  outline: 2px solid var(--ui-brand);
  outline-offset: 3px;
}
.portfolio-demo-dialog {
  width: min(900px, calc(100vw - 40px));
  max-height: calc(100dvh - 48px);
  padding: 0;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-md);
  background: var(--ui-surface);
  color: var(--ui-text);
  box-shadow: var(--ui-shadow-overlay);
}
.portfolio-demo-dialog::backdrop {
  background: color-mix(in srgb, var(--ui-text) 30%, transparent);
}
.demo-dialog-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 24px;
  border-bottom: 1px solid var(--ui-border);
}
.demo-dialog-heading h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
}
.demo-dialog-heading p {
  margin: 6px 0 0;
  color: var(--ui-text-muted);
  font-size: 12px;
}
.demo-close {
  flex: 0 0 auto;
}
.demo-dialog-content {
  padding: 22px 24px;
}
.demo-dialog-content iframe {
  display: block;
  width: 100%;
  border: 0;
}
.demo-loading {
  margin: 0 0 16px;
  color: var(--ui-text-muted);
  font-size: 13px;
}
@media (max-width: 600px) {
  .portfolio-demo-dialog {
    width: calc(100vw - 16px);
    max-height: calc(100dvh - 24px);
  }
  .demo-dialog-heading,
  .demo-dialog-content {
    padding: 16px;
  }
}
</style>
