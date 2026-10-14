<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Check, Pause, Play, SkipForward, X } from '@lucide/vue'
import TopnSlotCapitalAnimation from './TopnSlotCapitalAnimation.vue'
import {
  isPortfolioEngine,
  portfolioExplanations,
  type EngineChoice,
  type PortfolioEngineId,
} from './portfolioExplanation'

const props = defineProps<{
  open: boolean
  selectedEngine: string
  engines: EngineChoice[]
  runMode: string
  selectionLocked: boolean
}>()
const emit = defineEmits<{ close: []; select: [engine: PortfolioEngineId] }>()
const panel = ref<HTMLElement | null>(null)
const first = ref<HTMLSelectElement | null>(null)
const preview = ref<PortfolioEngineId>('slot_broker')
const step = ref(0)
const playing = ref(false)
const options = computed(() => props.engines.filter((engine) => isPortfolioEngine(engine.id)))
const capability = computed(() => options.value.find((engine) => engine.id === preview.value))
const supported = computed(() => capability.value?.modes?.includes(props.runMode) === true)
const explanation = computed(() => portfolioExplanations[preview.value])
const capitalAnimation = computed(() => preview.value === 'slot' || preview.value === 'slot_broker')
const current = computed(() => explanation.value.steps[step.value]!)
const weights = computed(() => ('target' in current.value ? current.value : null))
const slots = computed(() => ('stocks' in current.value ? current.value : null))
const lastStep = computed(() => explanation.value.steps.length - 1)
const cash = computed(() => 100 - (slots.value?.stocks.filter(Boolean).length || 0) * 25)
const assets = ['A', 'B', 'C', '现金']
let timer: ReturnType<typeof setTimeout> | undefined
let returnFocus: HTMLElement | null = null
let previousOverflow: string | undefined

function pause() {
  playing.value = false
  if (timer) clearTimeout(timer)
  timer = undefined
}
function advance() {
  pause()
  step.value = Math.min(step.value + 1, lastStep.value)
}
function schedule() {
  timer = setTimeout(() => {
    if (!props.open || !playing.value) return
    step.value += 1
    if (step.value === lastStep.value) pause()
    else schedule()
  }, 2400)
}
function play() {
  if (playing.value) return pause()
  if (step.value === lastStep.value) step.value = 0
  playing.value = true
  schedule()
}
function seek(event: Event) {
  pause()
  step.value = Number((event.target as HTMLInputElement).value)
}
function apply() {
  if (!supported.value || props.selectionLocked) return
  emit('select', preview.value)
}
function releaseFocus() {
  if (previousOverflow === undefined) return
  document.body.style.overflow = previousOverflow
  previousOverflow = undefined
  if (returnFocus?.isConnected) returnFocus.focus()
  returnFocus = null
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab') return
  const nodes = Array.from(
    panel.value?.querySelectorAll<HTMLElement>('button:not(:disabled), select:not(:disabled), input:not(:disabled)') ||
      [],
  )
  if (event.shiftKey && document.activeElement === nodes[0]) {
    event.preventDefault()
    nodes.at(-1)?.focus()
  } else if (!event.shiftKey && document.activeElement === nodes.at(-1)) {
    event.preventDefault()
    nodes[0]?.focus()
  }
}
function visibilityChanged() {
  if (document.hidden) pause()
}
watch(preview, () => {
  pause()
  step.value = 0
})
watch(
  () => props.open,
  async (open) => {
    pause()
    if (!open) return releaseFocus()
    preview.value = isPortfolioEngine(props.selectedEngine) ? props.selectedEngine : 'slot_broker'
    step.value = 0
    returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    await nextTick()
    if (props.open) first.value?.focus()
  },
  { immediate: true },
)
document.addEventListener('visibilitychange', visibilityChanged)
onBeforeUnmount(() => {
  pause()
  releaseFocus()
  document.removeEventListener('visibilitychange', visibilityChanged)
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="backtest-dialog-backdrop portfolio-help-backdrop" @mousedown.self="emit('close')">
      <section
        id="portfolio-explanation-dialog"
        ref="panel"
        class="backtest-dialog portfolio-help"
        role="dialog"
        aria-modal="true"
        aria-labelledby="portfolio-help-title"
        aria-describedby="portfolio-help-example"
        @keydown="keydown"
      >
        <header class="backtest-dialog-head">
          <div>
            <h2 id="portfolio-help-title">组合方式说明</h2>
            <span id="portfolio-help-example">{{
              capitalAnimation
                ? '机制示意 · 真实代码、示意行情与数值，独立于本次回测参数'
                : '机制示意 · 虚构股票与数值，独立于本次回测参数'
            }}</span>
          </div>
          <button type="button" aria-label="关闭组合方式说明" @click="emit('close')"><X :size="18" /></button>
        </header>
        <div class="portfolio-help-content">
          <div class="portfolio-help-controls">
            <label for="portfolio-help-engine"
              >组合方式
              <select id="portfolio-help-engine" ref="first" v-model="preview">
                <option v-for="engine in options" :key="engine.id" :value="engine.id">{{ engine.label }}</option>
              </select>
            </label>
            <div v-if="!capitalAnimation" class="portfolio-playback">
              <button type="button" class="dialog-secondary" :aria-pressed="playing" @click="play">
                <Pause v-if="playing" :size="15" /><Play v-else :size="15" />
                {{ playing ? '暂停' : step === lastStep ? '重新播放' : '播放动画' }}
              </button>
              <button type="button" class="dialog-secondary" :disabled="step === lastStep" @click="advance">
                <SkipForward :size="15" />下一步
              </button>
            </div>
          </div>
          <p class="portfolio-choice">{{ explanation.choice }}</p>
          <TopnSlotCapitalAnimation v-if="capitalAnimation" :key="preview" />
          <template v-else>
            <p class="portfolio-contract">{{ explanation.contract }}</p>
            <h3 class="portfolio-stage" aria-live="polite">{{ current.title }}</h3>
            <div
              v-if="weights"
              class="portfolio-weight-scene"
              role="img"
              :aria-label="`${current.title}。${current.detail}`"
            >
              <div v-for="row in ['target', 'actual'] as const" :key="row" class="portfolio-weight-row">
                <div>{{ row === 'target' ? '目标配比' : '实际账户' }}</div>
                <div class="portfolio-weight-bar" aria-hidden="true">
                  <div
                    v-for="(value, index) in weights[row]"
                    :key="index"
                    :class="`asset-${index}`"
                    :style="{ width: value + '%' }"
                  ></div>
                </div>
                <div class="portfolio-weight-labels">
                  <span
                    v-for="(value, index) in weights[row]"
                    v-show="value > 0"
                    :key="index"
                    :class="`weight-label-${index}`"
                    >{{ assets[index] }} {{ value }}%</span
                  >
                </div>
              </div>
              <p class="portfolio-event">{{ current.event }}</p>
            </div>
            <div
              v-else-if="slots"
              class="portfolio-slot-scene"
              role="img"
              :aria-label="`${current.title}。${current.detail}`"
            >
              <p class="portfolio-signal">
                信号 → {{ preview === 'legacy' ? '交易分段' : '槽位选择' }} · {{ slots.hint }}
              </p>
              <div v-for="group in [0, 1]" :key="group" class="portfolio-slot-group">
                <div class="portfolio-group-label">{{ group === 0 ? '第一组' : '第二组' }}</div>
                <div class="portfolio-slot-grid">
                  <div v-for="offset in [0, 1]" :key="offset" class="portfolio-slot">
                    <div class="portfolio-slot-top">
                      <span>槽位 {{ group * 2 + offset + 1 }}</span>
                      <Transition name="portfolio-stock" mode="out-in">
                        <span
                          :key="slots.stocks[group * 2 + offset] || 'cash'"
                          class="portfolio-stock"
                          :class="{ occupied: slots.stocks[group * 2 + offset] }"
                        >
                          {{ slots.stocks[group * 2 + offset] || '空' }}
                        </span>
                      </Transition>
                    </div>
                    <span v-if="slots.returns">{{ slots.returns[group * 2 + offset] }}</span>
                    <span v-else-if="preview === 'broker'">{{
                      slots.stocks[group * 2 + offset] ? '实际持仓 ' + slots.stocks[group * 2 + offset] : '暂无持仓'
                    }}</span>
                    <span v-else>{{
                      slots.stocks[group * 2 + offset] ? slots.stocks[group * 2 + offset] + ' 持仓 25 万' : '现金 25 万'
                    }}</span>
                  </div>
                </div>
              </div>
              <div v-if="preview === 'broker'" class="portfolio-account">
                <span>一个组合账户 · 共享现金</span>
                <div class="portfolio-weight-bar" aria-hidden="true">
                  <div class="asset-0" :style="{ width: 100 - cash + '%' }"></div>
                  <div class="asset-3" :style="{ width: cash + '%' }"></div>
                </div>
                <span>持仓 {{ 100 - cash }} 万 · 可用现金 {{ cash }} 万</span>
                <p class="portfolio-event">{{ current.event }}</p>
              </div>
              <div v-else-if="preview === 'legacy'" class="portfolio-merge">各槽位分段收益 → {{ current.event }}</div>
              <div v-else class="portfolio-merge">四个槽位各自管理现金 → 汇总组合净值</div>
              <p v-if="preview === 'slot_broker'" class="portfolio-ledger"><span>成交账本</span>{{ current.event }}</p>
            </div>
            <label class="portfolio-timeline" for="portfolio-help-time">
              <span
                >进度 <span>{{ step + 1 }} / {{ lastStep + 1 }}</span></span
              >
              <input
                id="portfolio-help-time"
                type="range"
                min="0"
                :max="lastStep"
                :value="step"
                step="1"
                @input="seek"
              />
            </label>
            <p class="portfolio-detail" aria-live="polite">{{ current.detail }}</p>
            <p class="portfolio-footnote">
              忽略费用、手数与价格跳动（固定权重示例仅展示价格导致的配比漂移）；实际成交由各引擎及配置决定。
            </p>
          </template>
        </div>
        <footer class="backtest-dialog-actions portfolio-help-actions">
          <p v-if="!supported" role="status">当前运行模式不支持此组合方式，可继续查看说明。</p>
          <p v-else-if="selectionLocked" role="status">任务运行期间不能修改组合方式。</p>
          <div>
            <button class="dialog-secondary" type="button" @click="emit('close')">关闭说明</button>
            <button class="dialog-primary" type="button" :disabled="!supported || selectionLocked" @click="apply">
              <Check :size="15" />使用此组合方式
            </button>
          </div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.portfolio-help-backdrop {
  z-index: 100;
}
.portfolio-help {
  display: flex;
  flex-direction: column;
  width: min(740px, 100%);
  max-height: calc(100dvh - 48px);
  overflow: hidden;
}
.portfolio-help > header,
.portfolio-help-actions {
  flex-shrink: 0;
}
.portfolio-help-content {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 18px 24px 0;
}
.portfolio-help-controls,
.portfolio-playback,
.portfolio-help-actions > div {
  display: flex;
  align-items: end;
  flex-wrap: wrap;
  gap: 10px;
}
.portfolio-help-controls > label {
  display: grid;
  gap: 8px;
  flex: 1 1 220px;
  color: var(--ui-text-muted);
  font-size: 12px;
}
.portfolio-help-controls select {
  width: 100%;
  min-width: 0;
  background: var(--ui-surface);
  color: var(--ui-text);
  border: 1px solid var(--ui-border);
  border-radius: 4px;
  padding: 9px 10px;
  font: inherit;
  font-size: 13px;
}
.portfolio-help button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 36px;
  padding: 7px 11px;
  font: inherit;
  font-size: 12px;
}
.portfolio-help button:disabled {
  opacity: 0.5;
  cursor: default;
}
.portfolio-help button:focus-visible,
.portfolio-help select:focus-visible,
.portfolio-help input:focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 2px;
}
.portfolio-choice,
.portfolio-contract,
.portfolio-detail,
.portfolio-footnote,
.portfolio-event {
  margin: 12px 0;
  font-size: 12px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.portfolio-choice {
  color: var(--ui-text);
}
.portfolio-contract,
.portfolio-footnote,
.portfolio-event {
  color: var(--ui-text-muted);
}
.portfolio-stage {
  margin: 20px 0 16px;
  font-size: 14px;
  font-weight: 500;
}
.portfolio-weight-scene {
  min-height: 220px;
}
.portfolio-weight-row {
  margin-bottom: 26px;
  font-size: 13px;
}
.portfolio-weight-bar {
  display: flex;
  width: 100%;
  height: 30px;
  margin: 12px 0;
  overflow: hidden;
  background: var(--ui-surface-subtle);
}
.portfolio-weight-bar > div {
  flex-shrink: 0;
  transition: width 650ms ease;
}
.asset-0 {
  background: var(--ui-primary-soft);
}
.asset-1 {
  background: var(--ui-warning-soft);
}
.asset-2 {
  background: var(--ui-success-soft);
}
.asset-3 {
  background: var(--ui-border);
}
.portfolio-weight-labels {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 24px;
  color: var(--ui-text);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.portfolio-weight-labels > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.portfolio-weight-labels > span::before {
  content: '';
  width: 9px;
  height: 9px;
}
.weight-label-0::before {
  background: var(--ui-primary-soft);
}
.weight-label-1::before {
  background: var(--ui-warning-soft);
}
.weight-label-2::before {
  background: var(--ui-success-soft);
}
.weight-label-3::before {
  background: var(--ui-border);
}
.portfolio-signal {
  font-size: 12px;
  line-height: 1.7;
  color: var(--ui-text-muted);
}
.portfolio-slot-group {
  margin: 14px 0;
}
.portfolio-group-label {
  margin-bottom: 7px;
  color: var(--ui-text-muted);
  font-size: 12px;
}
.portfolio-slot-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
}
.portfolio-slot {
  border: 1px solid var(--ui-border);
  border-radius: 4px;
  padding: 12px;
  font-size: 12px;
}
.portfolio-slot-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
  color: var(--ui-text-muted);
}
.portfolio-stock {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--ui-surface-subtle);
  color: var(--ui-text);
}
.portfolio-stock.occupied {
  background: var(--ui-primary-soft);
}
.portfolio-stock-enter-active,
.portfolio-stock-leave-active {
  transition: transform 325ms ease;
}
.portfolio-stock-enter-from {
  transform: translateY(-32px);
}
.portfolio-stock-leave-to {
  transform: translateX(24px);
}
.portfolio-account,
.portfolio-merge,
.portfolio-ledger {
  margin: 18px 0;
  font-size: 12px;
  line-height: 1.7;
}
.portfolio-ledger {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  border-top: 1px solid var(--ui-border);
  padding-top: 12px;
  color: var(--ui-text-muted);
}
.portfolio-ledger > span {
  color: var(--ui-text);
}
.portfolio-timeline {
  display: grid;
  gap: 10px;
  margin-top: 22px;
  font-size: 12px;
}
.portfolio-timeline > span {
  display: flex;
  justify-content: space-between;
  font-variant-numeric: tabular-nums;
}
.portfolio-timeline input {
  width: 100%;
  margin: 0;
  accent-color: var(--ui-primary);
}
.portfolio-help-actions {
  display: block;
  border-top: 1px solid var(--ui-border);
  margin-top: 18px;
}
.portfolio-help-actions > div {
  justify-content: flex-end;
}
.portfolio-help-actions > p {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--ui-text-muted);
}
@media (prefers-reduced-motion: reduce) {
  .portfolio-weight-bar > div,
  .portfolio-stock-enter-active,
  .portfolio-stock-leave-active {
    transition: none;
  }
}
@media (max-width: 480px) {
  .portfolio-help {
    max-height: calc(100dvh - 24px);
  }
  .portfolio-help-content {
    padding: 16px 18px 0;
  }
  .portfolio-slot-grid {
    gap: 8px;
  }
  .portfolio-slot {
    padding: 10px;
  }
  .portfolio-playback {
    width: 100%;
  }
}
</style>
