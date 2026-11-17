<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { CircleHelp, X } from '@lucide/vue'
import { isDarkMode } from '../../stores/themeStore'
import type { DemoKind } from './codexPolicies'

const props = defineProps<{ engine: string; demoKind?: DemoKind | null }>()
const engines = ['slot_broker', 'fixed_rebalance', 'target_weight'] as const
type DemoEngine = (typeof engines)[number]
// IDs in the embedded demonstration protocol are independent of registered engine IDs.
const demos: Record<DemoKind, DemoEngine> = {
  slots: 'slot_broker',
  fixed_weights: 'fixed_rebalance',
  target_weights: 'target_weight',
}
const supportedEngine = (value: string): DemoEngine | null =>
  engines.includes(value as DemoEngine) ? (value as DemoEngine) : null
const initialDemo = computed(() =>
  props.demoKind === undefined ? supportedEngine(props.engine) : props.demoKind ? demos[props.demoKind] : null,
)
const trigger = ref<HTMLButtonElement | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)
const frame = ref<HTMLIFrameElement | null>(null)
const opened = ref(false)
const ready = ref(false)
const demoEngine = ref<DemoEngine | null>(initialDemo.value)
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
  if (!opened.value || !demoEngine.value || !frame.value?.contentWindow) return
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

async function open(engine = initialDemo.value) {
  if (opened.value || !engine) return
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
watch(initialDemo, (engine) => {
  demoEngine.value = engine
  if (!engine && opened.value) close()
  configure()
})
onMounted(() => {
  window.addEventListener('message', receiveMessage)
  const requested = new URLSearchParams(window.location.search).get('portfolio_demo')
  if (requested !== null)
    void open(
      requested
        ? supportedEngine(requested) || (requested === props.engine ? initialDemo.value : null)
        : initialDemo.value,
    )
})
onBeforeUnmount(() => {
  window.removeEventListener('message', receiveMessage)
  dialog.value?.close()
  restoreScroll()
})
</script>

<template>
  <div class="portfolio-rules-demo">
    <button ref="trigger" class="demo-trigger" type="button" :disabled="!initialDemo" @click="open()">
      <CircleHelp :size="15" aria-hidden="true" />{{ initialDemo ? '持仓规则演示' : '暂无该组合规则演示' }}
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
            <p>看信号如何变成持仓，资金如何流动。</p>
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
  width: min(1320px, calc(100vw - 32px));
  height: min(780px, calc(100dvh - 32px));
  max-width: none;
  max-height: none;
  padding: 0;
  border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius-md);
  background: var(--ui-surface);
  color: var(--ui-text);
  box-shadow: var(--ui-shadow-overlay);
}
.portfolio-demo-dialog[open] {
  display: flex;
  flex-direction: column;
}
.portfolio-demo-dialog::backdrop {
  background: color-mix(in srgb, var(--ui-text) 30%, transparent);
}
.demo-dialog-heading {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--ui-border);
}
.demo-dialog-heading h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
}
.demo-dialog-heading p {
  margin: 3px 0 0;
  color: var(--ui-text-muted);
  font-size: 12px;
}
.demo-close {
  flex: 0 0 auto;
}
.demo-dialog-content {
  position: relative;
  flex: 1 1 0;
  min-height: 0;
  padding: 12px 16px 16px;
}
.demo-dialog-content iframe {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
}
.demo-loading {
  position: absolute;
  inset: 12px 16px auto;
  margin: 0;
  color: var(--ui-text-muted);
  font-size: 13px;
}
@media (max-width: 600px) {
  .portfolio-demo-dialog {
    width: calc(100vw - 16px);
    height: calc(100dvh - 16px);
  }
  .demo-dialog-heading,
  .demo-dialog-content {
    padding: 10px;
  }
  .demo-dialog-heading p {
    display: none;
  }
}
</style>
