<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { capitalFrames, capitalScore, capitalStockName, capitalWeekday } from './topnSlotCapital'

interface Point {
  x: number
  y: number
}

const root = ref<HTMLElement | null>(null)
const width = ref(660)
const index = ref(0)
const fraction = ref(1)
const playing = ref(false)
const current = computed(() => capitalFrames[index.value]!)
const fromAssets = ref([...capitalFrames[0]!.assets])
const fromPositions = ref([...capitalFrames[0]!.positions])
const fromOrder = ref([...capitalFrames[0]!.order])
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
const scale = 5.8
const money = (value: number) => value.toFixed(2)
const short = (date: string) => date.slice(5)
const ease = (value: number) => value * value * (3 - 2 * value)
const tween = computed(() => ease(fraction.value))
const moving = computed(() => (fraction.value < 1 ? current.value.move : undefined))
const values = computed(() =>
  current.value.assets.map((value, i) => fromAssets.value[i]! + (value - fromAssets.value[i]!) * tween.value),
)
const average = computed(() => values.value.reduce((sum, value) => sum + value, 0) / 4)
const actual = computed(() =>
  current.value.positions.map((code, i) =>
    moving.value?.type === 'exit' && moving.value.slot === i ? fromPositions.value[i]! : code,
  ),
)
const completedSale = computed(() => current.value.receipt && moving.value?.type !== 'exit')

const layout = computed(() => {
  const size = width.value
  const compact = size < 620
  if (compact) {
    const candidateWidth = (size - 10) / 2,
      slotWidth = (size - 12) / 2
    return {
      width: size,
      compact,
      slotX: 0,
      plotWidth: size,
      gutter: size - 42,
      height: 697,
      candidates: current.value.order.slice(0, 4).map((code, i) => ({
        code,
        x: (i % 2) * (candidateWidth + 10),
        y: 73 + Math.floor(i / 2) * 54,
        w: candidateWidth,
      })),
      slots: [0, 1, 2, 3].map((i) => ({
        x: (i % 2) * (slotWidth + 12),
        w: slotWidth,
        base: 435 + Math.floor(i / 2) * 235,
      })),
      receipt: { x: 0, y: 441, w: size, h: 54 },
    }
  }
  const candidateWidth = size * 0.29,
    slotX = candidateWidth + 34,
    plotWidth = size - slotX - 84,
    slotWidth = (plotWidth - 14) / 2
  return {
    width: size,
    compact,
    slotX,
    plotWidth,
    gutter: size - 42,
    height: 593,
    candidates: current.value.order.map((code, i) => ({ code, x: 0, y: 73 + i * 52, w: candidateWidth })),
    slots: [0, 1, 2, 3].map((i) => ({
      x: slotX + (i % 2) * (slotWidth + 14),
      w: slotWidth,
      base: 250 + Math.floor(i / 2) * 215,
    })),
    receipt: { x: slotX, y: 496, w: size - slotX, h: 79 },
  }
})
const candidates = computed(() => {
  const previous = layout.value.compact ? fromOrder.value.slice(0, 4) : fromOrder.value
  return layout.value.candidates.map((candidate, rank) => {
    let old = previous.indexOf(candidate.code)
    if (old < 0) old = rank
    const oldX = layout.value.compact ? (old % 2) * (candidate.w + 10) : 0
    const oldY = layout.value.compact ? 73 + Math.floor(old / 2) * 54 : 73 + old * 52
    return {
      ...candidate,
      rank,
      x: oldX + (candidate.x - oldX) * tween.value,
      y: oldY + (candidate.y - oldY) * tween.value,
      selected: current.value.picked.includes(candidate.code),
      slot: current.value.pending.indexOf(candidate.code),
    }
  })
})
const slots = computed(() =>
  layout.value.slots.map((slot, i) => {
    const value = values.value[i]!,
      height = value * scale,
      y = slot.base - height,
      code = actual.value[i]
    const receiving = moving.value?.slot === i && moving.value.type === 'enter'
    const leaving = moving.value?.slot === i && moving.value.type === 'exit'
    const pending = receiving ? null : current.value.pending[i]
    let status = '现金'
    if (current.value.blocked === i) status = '跌停，无法卖出'
    else if (leaving) status = '收盘卖出中'
    else if (current.value.exiting === i) status = '当日收盘待卖出'
    else if (receiving) status = '接收买入计划'
    else if (pending) status = `待买 ${short(current.value.nextBuy!)} 09:30`
    else if (code)
      status =
        current.value.time === '09:30'
          ? current.value.bought?.includes(code)
            ? '开盘买入成交'
            : '继续持仓'
          : `本日 ${value >= current.value.dayBase[i]! ? '+' : ''}${((value / current.value.dayBase[i]! - 1) * 100).toFixed(2)}%`
    return { ...slot, i, value, height, y, code, receiving, leaving, pending, status }
  }),
)
const meanLines = computed(() =>
  [...new Set(layout.value.slots.map((slot) => slot.base))].map((base) => base - average.value * scale),
)
const description = computed(
  () =>
    current.value.detail +
    ' 面积按资产金额同比例显示。' +
    slots.value.map((slot) => `槽位${slot.i + 1} ${slot.code || '现金'} ${money(slot.value)}万元`).join('，'),
)

function pointAlong(points: Point[], progress: number): Point {
  const distances = points.slice(1).map((point, i) => Math.hypot(point.x - points[i]!.x, point.y - points[i]!.y))
  let distance = progress * distances.reduce((sum, value) => sum + value, 0)
  for (let i = 0; i < distances.length; i++) {
    if (distance <= distances[i]! || i === distances.length - 1) {
      const ratio = distances[i] ? Math.min(1, distance / distances[i]!) : 1
      return {
        x: points[i]!.x + (points[i + 1]!.x - points[i]!.x) * ratio,
        y: points[i]!.y + (points[i + 1]!.y - points[i]!.y) * ratio,
      }
    }
    distance -= distances[i]!
  }
  return points.at(-1)!
}
const packet = computed(() => {
  const move = moving.value
  if (!move) return null
  const chart = layout.value,
    slot = slots.value[move.slot]!,
    target = { x: slot.x + slot.w * 0.5, y: slot.y + 43 }
  let points: Point[]
  if (move.type === 'exit') {
    points = chart.compact
      ? [target, { x: target.x, y: chart.receipt.y + 34 }]
      : [
          target,
          { x: chart.gutter, y: target.y },
          { x: chart.gutter, y: chart.receipt.y + 42 },
          { x: chart.receipt.x + chart.receipt.w * 0.5, y: chart.receipt.y + 42 },
        ]
  } else {
    const candidate = candidates.value.find((item) => item.code === move.code)!
    const start = { x: candidate.x + candidate.w * 0.5, y: candidate.y + 18 }
    if (chart.compact) points = [start, { x: target.x, y: move.slot < 2 ? 236 : 500 }, target]
    else {
      const channel = move.slot < 2 ? 58 : 278
      points = [
        start,
        { x: chart.slotX - 16, y: start.y },
        { x: chart.slotX - 16, y: channel },
        { x: target.x, y: channel },
        target,
      ]
    }
  }
  return {
    ...move,
    ...pointAlong(points, tween.value),
    path: points.map((point, i) => `${i ? 'L' : 'M'} ${point.x} ${point.y}`).join(' '),
  }
})

let raf: number | null = null
let hold: ReturnType<typeof setTimeout> | null = null
let start = 0,
  elapsed = 0
let observer: ResizeObserver | undefined
const duration = () => (current.value.move ? 1500 : 900)
function clearHold() {
  if (hold !== null) clearTimeout(hold)
  hold = null
}
function pause() {
  playing.value = false
  clearHold()
  if (raf !== null) {
    cancelAnimationFrame(raf)
    raf = null
    elapsed = fraction.value * duration()
  }
}
function schedule() {
  clearHold()
  if (!playing.value) return
  if (index.value === capitalFrames.length - 1) return pause()
  hold = setTimeout(() => go(index.value + 1), 1700)
}
function animate(now: number) {
  fraction.value = Math.min(1, (now - start + elapsed) / duration())
  if (fraction.value < 1) raf = requestAnimationFrame(animate)
  else {
    raf = null
    elapsed = 0
    schedule()
  }
}
function go(next: number, animated = true) {
  clearHold()
  if (raf !== null) cancelAnimationFrame(raf)
  raf = null
  fromAssets.value = [...values.value]
  fromPositions.value = [...actual.value]
  fromOrder.value = [...current.value.order]
  index.value = Math.max(0, Math.min(capitalFrames.length - 1, next))
  fraction.value = animated && !reduced.matches && current.value.blocked === undefined ? 0 : 1
  elapsed = 0
  start = performance.now()
  if (fraction.value < 1) raf = requestAnimationFrame(animate)
  else schedule()
}
function play() {
  if (playing.value) return pause()
  playing.value = true
  if (index.value === capitalFrames.length - 1) go(0, false)
  else if (fraction.value < 1) {
    if (raf === null) {
      start = performance.now()
      raf = requestAnimationFrame(animate)
    }
  } else go(index.value + 1)
}
function step(next: number, animated = true) {
  pause()
  go(next, animated)
}
function seek(event: Event) {
  const next = Number((event.target as HTMLInputElement).value)
  step(next, false)
}
function visibilityChanged() {
  if (document.hidden) pause()
}
function motionPreferenceChanged() {
  if (!reduced.matches) return
  if (raf !== null) cancelAnimationFrame(raf)
  raf = null
  fraction.value = 1
  elapsed = 0
  schedule()
}
onMounted(() => {
  observer = new ResizeObserver(() => {
    if (root.value?.clientWidth) width.value = Math.max(260, Math.floor(root.value.clientWidth))
  })
  observer.observe(root.value!)
  if (root.value?.clientWidth) width.value = Math.max(260, Math.floor(root.value.clientWidth))
  document.addEventListener('visibilitychange', visibilityChanged)
  reduced.addEventListener('change', motionPreferenceChanged)
})
onBeforeUnmount(() => {
  pause()
  observer?.disconnect()
  document.removeEventListener('visibilitychange', visibilityChanged)
  reduced.removeEventListener('change', motionPreferenceChanged)
})
</script>

<template>
  <div id="slot-capital-review" ref="root" class="slot-capital-review">
    <div class="capital-heading">
      <h3>每日 TopN 与槽位资金</h3>
      <span class="small muted">2 组 × 2 槽位 · 初始 100 万，每槽 25 万 · 面积与资产金额成正比</span>
    </div>
    <div class="capital-rules small">
      <span>买：信号日 → 下一交易日 09:30 开盘</span><span>卖：信号日 15:00 收盘</span>
    </div>
    <div class="capital-controls">
      <button id="capital-play" class="dialog-secondary" type="button" :aria-pressed="playing" @click="play">
        {{ playing ? '暂停' : index === capitalFrames.length - 1 ? '重新播放' : '播放动画' }}
      </button>
      <button
        id="capital-prev"
        class="dialog-secondary"
        type="button"
        :disabled="index === 0"
        @click="step(index - 1, false)"
      >
        上一步
      </button>
      <button
        id="capital-next"
        class="dialog-secondary"
        type="button"
        :disabled="index === capitalFrames.length - 1"
        @click="step(index + 1)"
      >
        下一步
      </button>
    </div>
    <div class="capital-date-band">
      <time id="capital-date" :datetime="current.date">{{ current.date }} {{ capitalWeekday(current.date) }}</time>
      <span id="capital-time" class="small muted"
        >{{ current.time }} · {{ current.time === '09:30' ? '开盘' : '收盘' }}</span
      >
      <span id="capital-count" class="small muted">{{ index + 1 }} / {{ capitalFrames.length }}</span>
    </div>
    <div id="capital-phase" aria-live="polite">{{ current.phase }}</div>
    <div id="capital-summary" class="small muted">
      组合资产 {{ money(average * 4) }} 万 · 当前四等分参照 {{ money(average) }} 万 / 槽
    </div>
    <svg
      id="capital-svg"
      class="capital-diagram"
      :viewBox="`0 0 ${layout.width} ${layout.height}`"
      :style="{ height: layout.height + 'px' }"
      :data-step="index"
      :data-date="current.date"
      :data-time="current.time"
      :data-average="average"
      role="img"
      aria-labelledby="capital-title capital-desc"
    >
      <title id="capital-title">{{ current.date }} {{ current.time }} {{ current.phase }}</title>
      <desc id="capital-desc">{{ description }}</desc>
      <text x="0" y="24">{{ current.ranked ? '当日候选 / Top4' : '当日新候选代码' }}</text>
      <text x="0" y="46" class="small muted">
        {{ current.date }} · {{ current.ranked ? '收盘排序' : current.time === '09:30' ? '待收盘排序' : '待排序' }}
      </text>
      <text :x="layout.compact ? 0 : layout.slotX" :y="layout.compact ? 223 : 24">槽位资产（万元）</text>
      <g v-if="!layout.compact && current.buySignal" class="small muted">
        <text x="0" y="418">开盘买入计划来自</text>
        <text x="0" y="439">{{ current.buySignal }} 收盘</text>
      </g>
      <g
        v-for="candidate in candidates"
        :key="candidate.code"
        :data-candidate="candidate.code"
        :data-candidate-date="current.date"
      >
        <rect
          :x="candidate.x"
          :y="candidate.y"
          :width="candidate.w"
          height="47"
          :fill="candidate.selected ? 'var(--capital-selected)' : 'var(--capital-cash)'"
          :fill-opacity="candidate.selected ? 0.14 : 0.65"
        />
        <rect
          v-if="candidate.selected"
          :x="candidate.x"
          :y="candidate.y"
          width="3"
          height="47"
          fill="var(--capital-selected)"
        />
        <text :x="candidate.x + 7" :y="candidate.y + 18" class="small muted">
          {{ current.ranked ? candidate.rank + 1 : '—' }}
        </text>
        <text :x="candidate.x + 23" :y="candidate.y + 18" class="small">{{ candidate.code }}</text>
        <text :x="candidate.x + 7" :y="candidate.y + 38" class="small muted">
          {{ capitalStockName(candidate.code) }}
        </text>
        <text
          :x="candidate.x + candidate.w - 8"
          :y="candidate.y + 38"
          class="small muted capital-score"
          text-anchor="end"
        >
          {{ current.ranked ? capitalScore(current.date, candidate.code) : '—' }}
        </text>
        <text
          v-if="candidate.slot >= 0 && moving?.code !== candidate.code"
          :x="candidate.x + candidate.w - 8"
          :y="candidate.y + 18"
          class="small"
          text-anchor="end"
        >
          →{{ candidate.slot + 1 }}
        </text>
      </g>
      <text v-if="layout.compact" x="0" y="201" class="small muted">展示 4 只；代码随交易日更新</text>
      <g v-for="line in meanLines" :key="line">
        <line
          :x1="layout.slotX"
          :y1="line"
          :x2="layout.slotX + layout.plotWidth"
          :y2="line"
          stroke="var(--ui-text-muted)"
          stroke-width="1"
          stroke-dasharray="4 4"
          stroke-opacity=".6"
          :data-average-line="average"
        />
        <g v-if="!layout.compact && moving?.type !== 'exit'" class="small muted">
          <text :x="layout.slotX + layout.plotWidth + 9" :y="line - 5">四等分</text>
          <text :x="layout.slotX + layout.plotWidth + 9" :y="line + 14">{{ money(average) }}万</text>
        </g>
      </g>
      <g
        v-for="slot in slots"
        :key="slot.i"
        :data-slot="slot.i + 1"
        :data-holding="slot.code || ''"
        :data-pending="slot.pending || ''"
        :data-equity="slot.value"
        :data-cash="slot.code ? 0 : slot.value"
      >
        <rect
          :x="slot.x"
          :y="slot.y"
          :width="slot.w"
          :height="slot.height"
          :fill="slot.code ? 'var(--capital-held-fill)' : 'var(--capital-cash)'"
          :data-asset-area="slot.w * slot.height"
          data-asset-rect="true"
        >
          <title>
            槽位 {{ slot.i + 1 }} · {{ slot.code ? capitalStockName(slot.code) + ' ' + slot.code : '现金' }} · 资产
            {{ money(slot.value) }} 万 · 四等分参照 {{ money(average) }} 万
          </title>
        </rect>
        <text v-if="!slot.receiving" :x="slot.x + 10" :y="slot.y + 20" class="small muted">
          {{ slot.i < 2 ? '一' : '二' }}组 · 槽位{{ slot.i + 1 }}
        </text>
        <text v-if="!slot.receiving && !slot.leaving" :x="slot.x + 10" :y="slot.y + 43" class="small">
          {{ slot.code || slot.pending || '现金' }}
        </text>
        <text v-if="!(layout.compact && slot.leaving)" :x="slot.x + 10" :y="slot.y + 75">
          {{ money(slot.value) }} 万
        </text>
        <text v-if="!(layout.compact && slot.leaving)" :x="slot.x + 10" :y="slot.y + 102" class="small muted">
          {{ slot.status }}
        </text>
        <circle
          v-if="current.blocked === slot.i"
          :cx="slot.x + slot.w - 13"
          :cy="slot.y + 15"
          r="5"
          fill="var(--ui-danger)"
        />
      </g>
      <g>
        <rect
          v-if="!layout.compact"
          :x="layout.receipt.x"
          :y="layout.receipt.y"
          :width="layout.receipt.w"
          :height="layout.receipt.h"
          fill="none"
          stroke="var(--ui-border)"
        />
        <text :x="layout.receipt.x + 10" :y="layout.receipt.y + (layout.compact ? 14 : 21)" class="small muted">
          卖出成交记录
        </text>
        <template v-if="completedSale">
          <text :x="layout.receipt.x + 10" :y="layout.receipt.y + (layout.compact ? 36 : 43)" class="small">
            000858.SZ · 05-21 15:00 收盘卖出
          </text>
          <text v-if="!layout.compact" :x="layout.receipt.x + 10" :y="layout.receipt.y + 64" class="small muted">
            槽位 2 保留现金 20.25 万
          </text>
        </template>
        <text
          v-else-if="moving?.type !== 'exit'"
          :x="layout.receipt.x + 10"
          :y="layout.receipt.y + (layout.compact ? 36 : 48)"
          class="small muted"
        >
          资金留在原槽位，不重新平分
        </text>
      </g>
      <g
        v-if="packet"
        :style="{ '--packet-color': packet.type === 'exit' ? 'var(--capital-held)' : 'var(--capital-selected)' }"
      >
        <path
          :d="packet.path"
          fill="none"
          stroke="var(--packet-color)"
          stroke-width="1.6"
          stroke-linejoin="round"
          stroke-opacity=".7"
          :data-motion-path="packet.type"
        />
        <g
          :data-moving-stock="packet.code"
          :data-motion="packet.type"
          :transform="`translate(${packet.x},${packet.y})`"
        >
          <rect x="-43" y="-16" width="86" height="32" fill="var(--ui-surface)" />
          <rect x="-43" y="-16" width="86" height="32" fill="var(--packet-color)" fill-opacity=".3" />
          <text x="0" y="5" class="small" text-anchor="middle">{{ packet.code }}</text>
        </g>
      </g>
    </svg>
    <label class="capital-sr-only" for="capital-scrub">动画步骤</label>
    <input
      id="capital-scrub"
      type="range"
      min="0"
      :max="capitalFrames.length - 1"
      :value="index"
      step="1"
      @input="seek"
    />
    <div id="capital-detail" class="capital-detail small" aria-live="polite">{{ current.detail }}</div>
    <div class="capital-legend small">
      <span><i class="capital-dot selected"></i>当日 Top4</span><span><i class="capital-dot held"></i>股票资产</span
      ><span><i class="capital-dot cash"></i>现金</span><span><i class="capital-reference"></i>当前四等分参照</span>
      <span class="muted">真实代码；信号、涨跌、资金与交易为教学示意，省略费用和手数。</span>
    </div>
  </div>
</template>

<style scoped>
.slot-capital-review {
  --capital-selected: var(--ui-primary);
  --capital-held: var(--ui-success);
  --capital-held-fill: color-mix(in srgb, var(--ui-success) 18%, var(--ui-surface));
  --capital-cash: var(--ui-border);
  color: var(--ui-text);
  font-size: 14px;
  line-height: 1.5;
}
.capital-heading {
  margin-bottom: 12px;
}
.capital-heading h3 {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 500;
}
.small {
  font-size: 12px;
}
.muted {
  color: var(--ui-text-muted);
}
.capital-rules {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 20px;
  margin-bottom: 16px;
}
.capital-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.capital-controls button {
  min-height: 36px;
  padding: 7px 11px;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.capital-controls button:disabled {
  opacity: 0.5;
  cursor: default;
}
.capital-controls button:focus-visible,
#capital-scrub:focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 2px;
}
.capital-date-band {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 12px;
  margin-top: 18px;
}
#capital-date,
#capital-phase {
  font-weight: 500;
}
#capital-count {
  margin-left: auto;
}
#capital-phase,
#capital-summary {
  margin-top: 8px;
}
#capital-summary,
.capital-date-band {
  font-variant-numeric: tabular-nums;
}
.capital-diagram {
  width: 100%;
  display: block;
}
.capital-diagram text {
  fill: var(--ui-text);
  font-size: 14px;
  font-weight: 400;
}
.capital-diagram .small,
.capital-diagram .small text {
  font-size: 12px;
}
.capital-diagram .muted,
.capital-diagram .muted text {
  fill: var(--ui-text-muted);
}
#capital-scrub {
  width: 100%;
  margin: 10px 0 0;
  accent-color: var(--ui-primary);
}
.capital-detail {
  margin-top: 12px;
  min-height: 36px;
}
.capital-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin-top: 12px;
}
.capital-legend > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.capital-dot {
  display: inline-block;
  width: 9px;
  height: 9px;
}
.capital-dot.selected {
  background: var(--capital-selected);
}
.capital-dot.held {
  background: var(--capital-held);
}
.capital-dot.cash {
  background: var(--capital-cash);
}
.capital-reference {
  display: inline-block;
  width: 14px;
  border-top: 1px dashed var(--ui-text-muted);
}
.capital-sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
</style>
