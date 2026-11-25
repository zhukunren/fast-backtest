import { computeSliceMetrics, type RangeIndices } from './chart'

export interface NavSelectionStats extends RangeIndices {
  startDate: string
  endDate: string
  startValue: number
  endValue: number
  returnRate: number
  maxDrawdown: number
  high: number
  low: number
  amplitude: number
  tradingDays: number
  upDays: number
  downDays: number
  flatDays: number
}

export function buildNavSelectionStats(
  dates: string[],
  values: number[],
  range: RangeIndices | null,
  initialValue: number | null = null,
): NavSelectionStats | null {
  if (!range || dates.length !== values.length) return null
  const startIndex = Math.min(range.startIndex, range.endIndex)
  const endIndex = Math.max(range.startIndex, range.endIndex)
  if (
    !Number.isInteger(startIndex) ||
    !Number.isInteger(endIndex) ||
    startIndex < 0 ||
    endIndex >= values.length ||
    endIndex <= startIndex
  )
    return null
  const selected = values.slice(startIndex, endIndex + 1)
  if (selected.some((value) => !Number.isFinite(value) || value <= 0)) return null
  const metrics = computeSliceMetrics(values, startIndex, endIndex, initialValue)
  if (!metrics) return null
  let upDays = 0,
    downDays = 0,
    flatDays = 0
  for (let index = 1; index < selected.length; index += 1) {
    if (selected[index]! > selected[index - 1]!) upDays += 1
    else if (selected[index]! < selected[index - 1]!) downDays += 1
    else flatDays += 1
  }
  const high = Math.max(...selected),
    low = Math.min(...selected)
  return {
    startIndex,
    endIndex,
    startDate: dates[startIndex]!,
    endDate: dates[endIndex]!,
    startValue: selected[0]!,
    endValue: selected[selected.length - 1]!,
    ...metrics,
    high,
    low,
    amplitude: high / low - 1,
    tradingDays: selected.length,
    upDays,
    downDays,
    flatDays,
  }
}
