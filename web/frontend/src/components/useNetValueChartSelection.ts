import { computed, readonly, ref, shallowRef } from 'vue'
import { clamp, computeSliceMetrics, type RangeIndices } from '../utils/chart'

export interface ChartSelection extends RangeIndices {
  yMin: number
  yMax: number
}

interface CanvasDrag {
  startX: number
  startY: number
  currentX: number
  currentY: number
}
interface PointerStart {
  id: number
  x: number
  y: number
  index: number
  value: number
  moved: boolean
}

function rectangle(a: number, b: number, firstValue: number, lastValue: number): ChartSelection {
  return {
    startIndex: Math.min(a, b),
    endIndex: Math.max(a, b),
    yMin: Math.min(firstValue, lastValue),
    yMax: Math.max(firstValue, lastValue),
  }
}

export function useNetValueChartSelection(
  series: () => { dates: string[]; values: number[] },
  baseline: () => number | null,
) {
  const committed = shallowRef<{
    bounds: ChartSelection
    editorial: boolean
    summary: { dateRange: string; valueRange: string; returnRate: number; maxDrawdown: number }
  } | null>(null)
  const selectionShape = computed(() => committed.value?.bounds ?? null)
  const analysisRange = computed(() => {
    const chosen = committed.value
    return chosen?.editorial ? { startIndex: chosen.bounds.startIndex, endIndex: chosen.bounds.endIndex } : null
  })
  const selectionBoxPayload = computed(() => committed.value?.summary ?? null)
  const pendingIntervalStart = ref<number | null>(null)
  const intervalPreview = shallowRef<ChartSelection | null>(null)
  const analysisStatus = ref('')
  let pointer: PointerStart | null = null
  let canvasDrag: CanvasDrag | null = null

  function commit(shape: ChartSelection, editorial: boolean): boolean {
    const { dates, values } = series()
    const metrics = computeSliceMetrics(values, shape.startIndex, shape.endIndex, baseline())
    if (!metrics) return false
    committed.value = {
      bounds: shape,
      editorial,
      summary: {
        dateRange: `${dates[shape.startIndex]} ~ ${dates[shape.endIndex]}`,
        valueRange: `${shape.yMin.toFixed(4)} ~ ${shape.yMax.toFixed(4)}`,
        ...metrics,
      },
    }
    return true
  }

  function resetPreview() {
    intervalPreview.value = null
    pendingIntervalStart.value = null
  }
  function resetPointer() {
    pointer = null
    resetPreview()
    analysisStatus.value = ''
  }
  function clear() {
    committed.value = null
    canvasDrag = null
    resetPointer()
  }

  function dateSelection(range: RangeIndices): ChartSelection | null {
    const { values } = series()
    const startIndex = clamp(Math.min(range.startIndex, range.endIndex), 0, values.length - 1)
    const endIndex = clamp(Math.max(range.startIndex, range.endIndex), 0, values.length - 1)
    if (endIndex <= startIndex) {
      analysisStatus.value = '请再选择一个不同的交易日作为终点。'
      return null
    }
    resetPreview()
    analysisStatus.value = ''
    const selectedValues = values.slice(startIndex, endIndex + 1)
    return { startIndex, endIndex, yMin: Math.min(...selectedValues), yMax: Math.max(...selectedValues) }
  }

  function startPointer(id: number, x: number, y: number, index: number, value: number) {
    if (pointer || index < 0 || !Number.isFinite(value)) return false
    pointer = { id, x, y, index, value, moved: false }
    return true
  }
  function movePointer(id: number, x: number, y: number, index: number, value: number) {
    if (!pointer || pointer.id !== id || index < 0 || !Number.isFinite(value)) return false
    if (Math.max(Math.abs(x - pointer.x), Math.abs(y - pointer.y)) >= 5) pointer.moved = true
    if (!pointer.moved) return false
    pendingIntervalStart.value = null
    const preview = rectangle(pointer.index, index, pointer.value, value)
    intervalPreview.value = preview
    const { dates } = series()
    analysisStatus.value = `${dates[preview.startIndex]} 至 ${dates[preview.endIndex]}，松开保留统计。`
    return true
  }
  function finishPointer(
    id: number,
    index: number,
    value: number,
    mode: 'inspect' | 'select',
  ): ChartSelection | 'inspect' | null {
    const start = pointer
    if (!start || start.id !== id) return null
    pointer = null
    if (index < 0) return null
    if (start.moved) {
      intervalPreview.value = null
      if (start.index === index || !Number.isFinite(value)) {
        analysisStatus.value = '请横向框选至少两个交易日。'
        return null
      }
      pendingIntervalStart.value = null
      analysisStatus.value = ''
      return rectangle(start.index, index, start.value, value)
    }
    if (mode === 'inspect') return 'inspect'
    if (pendingIntervalStart.value !== null)
      return dateSelection({ startIndex: pendingIntervalStart.value, endIndex: index })
    intervalPreview.value = null
    pendingIntervalStart.value = index
    analysisStatus.value = `已选起点 ${series().dates[index]}，请点击另一个日期作为终点。`
    return null
  }
  function cancelPointer() {
    if (!pointer) return
    pointer = null
    intervalPreview.value = null
    analysisStatus.value = '本次拖选已取消，可以重新拖选或输入日期。'
  }

  function startCanvasDrag(x: number, y: number) {
    canvasDrag = { startX: x, startY: y, currentX: x, currentY: y }
  }
  function moveCanvasDrag(x: number, y: number) {
    if (!canvasDrag) return null
    canvasDrag.currentX = x
    canvasDrag.currentY = y
    return canvasDrag
  }
  function cancelCanvasDrag() {
    const active = canvasDrag !== null
    canvasDrag = null
    return active
  }
  function finishCanvasDrag(
    indexAt: (x: number) => number,
    valueAt: (y: number) => number,
  ): ChartSelection | 'hide-band' | null {
    const drag = canvasDrag
    if (!drag) return null
    canvasDrag = null
    if (Math.max(Math.abs(drag.currentX - drag.startX), Math.abs(drag.currentY - drag.startY)) < 6) return 'hide-band'
    const first = indexAt(Math.min(drag.startX, drag.currentX)),
      last = indexAt(Math.max(drag.startX, drag.currentX))
    if (first < 0 || last < 0) return null
    const limit = series().dates.length - 1,
      start = clamp(first, 0, limit),
      end = clamp(last, 0, limit)
    if (end <= start) return 'hide-band'
    const top = valueAt(Math.min(drag.startY, drag.currentY)),
      bottom = valueAt(Math.max(drag.startY, drag.currentY))
    return Number.isFinite(top) && Number.isFinite(bottom) ? rectangle(start, end, top, bottom) : null
  }
  return {
    selectionShape,
    analysisRange,
    selectionBoxPayload,
    intervalPreview: readonly(intervalPreview),
    pendingIntervalStart: readonly(pendingIntervalStart),
    analysisStatus: readonly(analysisStatus),
    get pointerId() {
      return pointer?.id ?? null
    },
    commit,
    clear,
    dateSelection,
    resetPreview,
    resetPointer,
    startPointer,
    movePointer,
    finishPointer,
    cancelPointer,
    startCanvasDrag,
    moveCanvasDrag,
    finishCanvasDrag,
    cancelCanvasDrag,
  }
}
