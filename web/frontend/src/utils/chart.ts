export type ChartRangeValue = 'all' | 10 | 60

export interface RangeIndices {
  startIndex: number
  endIndex: number
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

export function normalizeRangeValue(value: unknown): ChartRangeValue {
  if (value === 'all' || value == null || value === '' || value === 0) return 'all'
  const num = Number(value)
  if (!Number.isFinite(num) || num <= 0) return 'all'
  return num <= 10 ? 10 : 60
}

export function resolveRangeIndices(dates: string[], value: unknown): RangeIndices | null {
  if (!Array.isArray(dates) || !dates.length) return null
  const normalized = normalizeRangeValue(value)
  const endIndex = dates.length - 1
  const startIndex = normalized === 'all' ? 0 : Math.max(0, endIndex - normalized + 1)
  return { startIndex, endIndex }
}

export function usesFixedAxisRange(value: unknown): boolean {
  const normalized = normalizeRangeValue(value)
  return normalized === 10 || normalized === 60
}

export function resolveFixedAxisRange(values: number[], range: unknown): { min: number; max: number } | null {
  if (!values.length || !usesFixedAxisRange(range)) return null
  const indices = resolveRangeIndices(new Array(values.length).fill(''), range)
  if (!indices) return null
  const slice = values
    .slice(indices.startIndex, indices.endIndex + 1)
    .map(Number)
    .filter(Number.isFinite)
  if (!slice.length) return null
  return {
    min: Math.min(...slice) - 0.1,
    max: Math.max(...slice) + 0.1,
  }
}

export function computeSelectionValueRange(
  values: number[],
  startIndex: number,
  endIndex: number,
): { yMin: number; yMax: number } | null {
  const slice = values
    .slice(startIndex, endIndex + 1)
    .map(Number)
    .filter(Number.isFinite)
  if (!slice.length) return null

  let yMin = Math.min(...slice)
  let yMax = Math.max(...slice)
  const spread = yMax - yMin
  const padding = spread > 0 ? spread * 0.08 : Math.max(Math.abs(yMax || 1) * 0.02, 0.01)
  yMin -= padding
  yMax += padding
  return { yMin, yMax }
}

export function normalizeIndexRange(range: RangeIndices | null, length: number): RangeIndices {
  const lastIndex = Math.max(0, length - 1)
  if (!range) return { startIndex: 0, endIndex: lastIndex }
  const startIndex = clamp(Math.round(range.startIndex), 0, lastIndex)
  return { startIndex, endIndex: clamp(Math.round(range.endIndex), startIndex, lastIndex) }
}

function positiveBaseline(value: number | null): number | null {
  return value !== null && Number.isFinite(value) && value > 0 ? value : null
}

/** Each observation advances the peak. Drawdown is expressed as a fraction. */
export function createDrawdownTracker(initialValue: number | null = null) {
  let peak = positiveBaseline(initialValue) ?? Number.NEGATIVE_INFINITY
  return (value: number): number => {
    if (!Number.isFinite(value)) return 0
    peak = Math.max(peak, value)
    return peak > 0 ? Math.min(0, value / peak - 1) : 0
  }
}

function measureSlice(values: number[], startIndex: number, endIndex: number, initialValue: number | null) {
  const initial = startIndex === 0 ? positiveBaseline(initialValue) : null
  const drawdown = createDrawdownTracker(initial)
  let baseline = initial
  let last = 0
  let count = 0
  let maxDrawdown = 0
  for (const rawValue of values.slice(startIndex, endIndex + 1)) {
    const value = Number(rawValue)
    if (!Number.isFinite(value)) continue
    baseline ??= value
    last = value
    count += 1
    maxDrawdown = Math.min(maxDrawdown, drawdown(value))
  }
  if (!count || baseline === null) return null
  return { baseline, count, returnRate: baseline === 0 ? null : last / baseline - 1, maxDrawdown }
}

export function computeSliceMetrics(
  values: number[],
  startIndex: number,
  endIndex: number,
  initialValue: number | null = null,
): { returnRate: number; maxDrawdown: number } | null {
  const metrics = measureSlice(values, startIndex, endIndex, initialValue)
  if (!metrics || metrics.count < 2 || metrics.returnRate === null) return null
  return { returnRate: metrics.returnRate, maxDrawdown: metrics.maxDrawdown }
}

export function buildRangeSummary(
  dates: string[],
  values: number[],
  range: RangeIndices | null,
  initialValue: number | null = null,
) {
  if (!range || !dates.length || values.length !== dates.length) return null
  const { startIndex, endIndex } = normalizeIndexRange(range, dates.length)
  const startDate = dates[startIndex],
    endDate = dates[endIndex]
  if (!startDate || !endDate) return null
  const latest = Number(values[endIndex])
  const metrics = measureSlice(values, startIndex, endIndex, initialValue)
  return {
    startDate,
    endDate,
    pointCount: endIndex - startIndex + 1,
    latestValue: Number.isFinite(latest) ? latest : null,
    returnRate: metrics && metrics.baseline > 0 ? metrics.returnRate : null,
    maxDrawdown: metrics?.maxDrawdown ?? null,
  }
}

export function formatPercent(value: number | null | undefined, digits = 2): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `${(value * 100).toFixed(digits)}%`
}

export function formatDrawdown(value: number | null | undefined): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '-'
  return `-${formatPercent(Math.abs(value))}`
}
