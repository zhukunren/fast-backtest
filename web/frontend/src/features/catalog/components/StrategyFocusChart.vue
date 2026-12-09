<script setup lang="ts">
import UserFacingMessage from '../../../components/UserFacingMessage.vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { fetchLibraryNetValue } from '../../../api/strategies'
import type { NetValuePayload, StrategyLibraryItem } from '../../../types/library'
import ChartSelectionStats from '../../../components/ChartSelectionStats.vue'
import { buildNavSelectionStats } from '../../../utils/navSelection'

const props = defineProps<{ item: StrategyLibraryItem }>()
const containerRef = ref<HTMLDivElement | null>(null)
const data = ref<NetValuePayload | null>(null)
const loading = ref(false)
const error = ref('')
const selectedIndex = ref(0)
const hoverIndex = ref<number | null>(null)
interface FocusBox {
  startIndex: number
  endIndex: number
  top: number
  bottom: number
}
const selectedBox = ref<FocusBox | null>(null)
const previewBox = ref<FocusBox | null>(null)
let pointer: {
  id: number
  index: number
  x: number
  y: number
  clientX: number
  clientY: number
  moved: boolean
} | null = null
let controller: AbortController | null = null

async function loadCurve() {
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true
  data.value = null
  error.value = ''
  hoverIndex.value = null
  clearBox()
  try {
    const result = await fetchLibraryNetValue(props.item.name, request.signal)
    if (request.signal.aborted) return
    const resultDates = result.dates || []
    const resultValues = result.net_value || []
    if (
      resultDates.length !== resultValues.length ||
      resultValues.some((value) => typeof value !== 'number' || !Number.isFinite(value) || value <= 0)
    ) {
      throw new Error('净值数据不完整，请重试。')
    }
    data.value = result
    selectedIndex.value = Math.max(0, resultDates.length - 1)
  } catch (cause) {
    if (!request.signal.aborted) error.value = cause instanceof Error ? cause.message : '净值加载失败'
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}
watch(() => [props.item.name, props.item.cache_generation_id, props.item.timestamp], loadCurve, { immediate: true })
onBeforeUnmount(() => controller?.abort())
const values = computed(() => data.value?.net_value || [])
const dates = computed(() => data.value?.dates || [])
const index = computed(() => Math.min(hoverIndex.value ?? selectedIndex.value, values.value.length - 1))
const curve = computed(() => {
  if (values.value.length < 2) return null
  const low = Math.min(...values.value),
    high = Math.max(...values.value)
  const padding = Math.max((high - low) * 0.12, 0.02)
  const y = (value: number) => 174 - ((value - low + padding) / (high - low + padding * 2)) * 160
  const x = (point: number) => 8 + (point * 304) / (values.value.length - 1)
  const points = values.value.map((value, point) => `${x(point).toFixed(2)},${y(value).toFixed(2)}`).join(' ')
  return { points, area: `8,184 ${points} 312,184`, x: x(index.value), y: y(values.value[index.value]!), low, high }
})
function inspectPointer(event: PointerEvent, commit = false) {
  const rect = (event.currentTarget as SVGSVGElement).getBoundingClientRect()
  const ratio = Math.max(0, Math.min(1, (((event.clientX - rect.left) / rect.width) * 320 - 8) / 304))
  const point = Math.round(ratio * (values.value.length - 1))
  if (commit) selectedIndex.value = point
  hoverIndex.value = point
}
const rangeStats = computed(() =>
  buildNavSelectionStats(dates.value, values.value, previewBox.value ?? selectedBox.value),
)
const box = computed(() => {
  const range = previewBox.value ?? selectedBox.value
  if (!range || values.value.length < 2) return null
  return {
    x: 8 + (range.startIndex * 304) / (values.value.length - 1),
    width: Math.max(3, ((range.endIndex - range.startIndex) * 304) / (values.value.length - 1)),
    y: Math.min(range.top, 164),
    height: Math.max(20, range.bottom - range.top),
  }
})
function clearBox() {
  selectedBox.value = null
  previewBox.value = null
  pointer = null
}
function focusPoint(event: PointerEvent) {
  const rect = (event.currentTarget as SVGSVGElement).getBoundingClientRect()
  const x = Math.max(8, Math.min(312, ((event.clientX - rect.left) / rect.width) * 320))
  const y = Math.max(10, Math.min(184, ((event.clientY - rect.top) / rect.height) * 190))
  return { x, y, index: Math.round(((x - 8) / 304) * (values.value.length - 1)) }
}
function startBox(event: PointerEvent) {
  if (event.button !== 0 || pointer) return
  const point = focusPoint(event)
  pointer = { ...point, id: event.pointerId, clientX: event.clientX, clientY: event.clientY, moved: false }
  const surface = event.currentTarget as SVGSVGElement
  surface.focus({ preventScroll: true })
  surface.setPointerCapture?.(event.pointerId)
}
function moveBox(event: PointerEvent) {
  if (!pointer) {
    inspectPointer(event)
    return
  }
  if (event.pointerId !== pointer.id) return
  const point = focusPoint(event)
  if (Math.max(Math.abs(event.clientX - pointer.clientX), Math.abs(event.clientY - pointer.clientY)) >= 5)
    pointer.moved = true
  if (!pointer.moved) return
  previewBox.value = {
    startIndex: Math.min(pointer.index, point.index),
    endIndex: Math.max(pointer.index, point.index),
    top: Math.min(pointer.y, point.y),
    bottom: Math.max(pointer.y, point.y),
  }
}
function finishBox(event: PointerEvent) {
  if (!pointer || event.pointerId !== pointer.id) return
  const current = pointer
  const point = focusPoint(event)
  pointer = null
  ;(event.currentTarget as SVGSVGElement).releasePointerCapture?.(event.pointerId)
  if (current.moved && current.index !== point.index) {
    selectedBox.value = {
      startIndex: Math.min(current.index, point.index),
      endIndex: Math.max(current.index, point.index),
      top: Math.min(current.y, point.y),
      bottom: Math.max(current.y, point.y),
    }
    void nextTick(() => {
      const card = containerRef.value?.querySelector<HTMLElement>('.focus-range-stats')
      const bounds = card?.getBoundingClientRect()
      if (bounds && (bounds.bottom > window.innerHeight || bounds.top < 0)) card?.scrollIntoView({ block: 'nearest' })
    })
  }
  previewBox.value = null
  selectedIndex.value = point.index
  hoverIndex.value = null
}
function cancelBox() {
  pointer = null
  previewBox.value = null
}
function stepFocus(step: number) {
  hoverIndex.value = null
  selectedIndex.value = Math.max(0, Math.min(values.value.length - 1, selectedIndex.value + step))
}
</script>

<template>
  <div ref="containerRef" class="focus-nav-chart" :aria-busy="loading">
    <div v-if="loading" class="focus-nav-placeholder" role="status">正在载入净值…</div>
    <div v-else-if="error" class="focus-nav-placeholder" role="status">
      <UserFacingMessage :message="error" /><button type="button" @click="loadCurve">重新加载</button>
    </div>
    <template v-else-if="curve">
      <div class="focus-nav-readout">
        <span>{{ dates[index] }}</span
        ><strong>{{ values[index]?.toFixed(4) }}<small>净值</small></strong>
      </div>
      <div class="focus-nav-plot">
        <span class="focus-nav-scale is-high">{{ curve.high.toFixed(2) }}</span
        ><span class="focus-nav-scale is-low">{{ curve.low.toFixed(2) }}</span>
        <svg
          viewBox="0 0 320 190"
          preserveAspectRatio="none"
          role="img"
          :aria-label="`${item.title || item.name}净值走势`"
          tabindex="0"
          aria-keyshortcuts="ArrowLeft ArrowRight Escape"
          @pointerdown.prevent="startBox"
          @pointermove="moveBox"
          @pointerup="finishBox"
          @pointercancel="cancelBox"
          @lostpointercapture="cancelBox"
          @pointerleave="!pointer && (hoverIndex = null)"
          @contextmenu.prevent="clearBox"
          @keydown.esc.stop.prevent="clearBox"
          @keydown.left.stop.prevent="stepFocus(-1)"
          @keydown.right.stop.prevent="stepFocus(1)"
        >
          <path d="M8 24H312 M8 96H312 M8 174H312" class="focus-nav-grid" />
          <polygon :points="curve.area" fill="var(--ui-chart-area)" />
          <polyline
            :points="curve.points"
            fill="none"
            stroke="var(--ui-chart-line)"
            stroke-width="2"
            vector-effect="non-scaling-stroke"
            stroke-linejoin="round"
          />
          <rect
            v-if="box"
            :x="box.x"
            :y="box.y"
            :width="box.width"
            :height="box.height"
            class="focus-nav-selection"
            :class="{ 'is-preview': previewBox }"
          />
          <line :x1="curve.x" :x2="curve.x" y1="10" y2="184" class="focus-nav-cursor" />
          <circle
            :cx="curve.x"
            :cy="curve.y"
            r="3.5"
            fill="var(--ui-chart-line)"
            stroke="var(--ui-surface)"
            stroke-width="2"
          />
        </svg>
      </div>
      <input
        v-model.number="selectedIndex"
        type="range"
        :min="0"
        :max="values.length - 1"
        step="1"
        aria-label="研究聚焦净值日期"
        :aria-valuetext="`${dates[selectedIndex]}，净值 ${values[selectedIndex]?.toFixed(4)}`"
        @input="hoverIndex = null"
        @keydown.left.stop
        @keydown.right.stop
      />
      <div class="focus-nav-dates">
        <span>{{ dates[0] }}</span
        ><span>{{ dates.at(-1) }}</span>
      </div>
      <p class="focus-nav-help">拖动框选统计 · 右键 / Esc 清除</p>
      <ChartSelectionStats
        v-if="rangeStats"
        class="focus-range-stats"
        :stats="rangeStats"
        :preview="Boolean(previewBox)"
        @clear="clearBox"
      />
    </template>
    <div v-else class="focus-nav-placeholder">暂无可用净值</div>
  </div>
</template>

<style scoped>
.focus-nav-chart {
  min-width: 0;
  margin: 16px 0 12px;
}
.focus-nav-readout {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  color: var(--ui-text-muted);
  font-size: 12px;
}
.focus-nav-readout strong {
  color: var(--ui-text);
  font: 650 22px/1.2 var(--ui-font-numeric);
  font-variant-numeric: tabular-nums;
}
.focus-nav-readout small {
  margin-left: 7px;
  color: var(--ui-text-faint);
  font: 12px var(--ui-font-sans);
}
.focus-nav-plot {
  position: relative;
  height: 196px;
  margin-top: 10px;
  padding: 6px;
  border: 1px solid var(--ui-border-subtle);
  border-radius: var(--ui-radius-sm);
  background: var(--ui-surface-subtle);
}
.focus-nav-plot svg {
  display: block;
  width: 100%;
  height: 100%;
  cursor: crosshair;
  touch-action: none;
}
.focus-nav-plot svg:focus {
  outline: none;
}
.focus-nav-plot svg:focus-visible {
  outline: 2px solid var(--ui-focus-outline);
  outline-offset: 3px;
  border-radius: 4px;
}
.focus-nav-grid {
  stroke: var(--ui-border);
  stroke-width: 1;
  fill: none;
  opacity: 0.65;
}
.focus-nav-cursor {
  stroke: var(--ui-text-faint);
  stroke-dasharray: 3 4;
  opacity: 0.7;
}
.focus-nav-scale {
  position: absolute;
  left: 8px;
  color: var(--ui-text-faint);
  font: 500 11px var(--ui-font-mono);
  pointer-events: none;
}
.focus-nav-scale.is-high {
  top: 6px;
}
.focus-nav-scale.is-low {
  bottom: 6px;
}
.focus-nav-chart input[type='range'] {
  display: block;
  width: 100%;
  margin: 10px 0 6px;
  height: 14px;
  accent-color: var(--ui-primary);
  cursor: ew-resize;
}
.focus-nav-dates {
  display: flex;
  justify-content: space-between;
  color: var(--ui-text-faint);
  font: 11px var(--ui-font-mono);
  gap: 8px;
}
.focus-nav-placeholder {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  gap: 12px;
  min-height: 220px;
  border: 1px dashed var(--ui-border);
  border-radius: var(--ui-radius-sm);
  color: var(--ui-text-muted);
  font-size: 12.5px;
  text-align: center;
}
.focus-nav-placeholder button {
  padding: 7px 14px;
  background: var(--ui-surface);
  border: 1px solid var(--ui-border);
  color: var(--ui-primary);
  border-radius: var(--ui-radius-sm);
  cursor: pointer;
}
.focus-nav-selection {
  fill: var(--ui-chart-area);
  stroke: var(--ui-primary);
  stroke-width: 1.5;
  vector-effect: non-scaling-stroke;
  pointer-events: none;
}
.focus-nav-selection.is-preview {
  stroke-dasharray: 4 3;
}
.focus-nav-help {
  margin: 8px 0 0;
  font-size: 11.5px;
  color: var(--ui-text-faint);
}
.focus-range-stats {
  margin-top: 12px;
}
</style>
