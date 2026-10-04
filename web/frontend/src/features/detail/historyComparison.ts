import type { GenerationDetail } from '../../api/research'
import { computeSliceMetrics } from '../../utils/chart'

export function compareHistory(left: GenerationDetail, right: GenerationDetail) {
  const points = (item: GenerationDetail) =>
    new Map((item.curve?.dates || []).map((date, i) => [date.replaceAll('-', ''), Number(item.curve?.net_value?.[i])]))
  const a = points(left),
    b = points(right)
  const dates = [...a.keys()].filter((date) => b.has(date)).sort()
  if (dates.length < 2) return null
  const series = [a, b].map((map) => {
    const values = dates.map((date) => map.get(date)!)
    if (values.some((v) => !Number.isFinite(v) || v <= 0)) return null
    const normalized = values.map((v) => v / values[0]!)
    const slice = computeSliceMetrics(normalized, 0, normalized.length - 1)!
    const returns = normalized.slice(1).map((v, i) => v / normalized[i]! - 1)
    const mean = returns.reduce((sum, v) => sum + v, 0) / returns.length
    const variance =
      returns.length > 1 ? returns.reduce((sum, v) => sum + (v - mean) ** 2, 0) / (returns.length - 1) : 0
    return {
      values: normalized,
      returnRate: slice.returnRate,
      maxDrawdown: slice.maxDrawdown,
      sharpe: variance > 1e-24 ? (mean / Math.sqrt(variance)) * Math.sqrt(252) : null,
    }
  })
  const first = series[0],
    second = series[1]
  if (!first || !second) return null
  const keys = [...new Set([...Object.keys(left.parameters), ...Object.keys(right.parameters)])].sort()
  const differences = keys
    .filter((key) => JSON.stringify(left.parameters[key]) !== JSON.stringify(right.parameters[key]))
    .map((key) => ({ key, left: left.parameters[key], right: right.parameters[key] }))
  const warnings: string[] = []
  if (left.start !== right.start || left.end !== right.end) warnings.push('回测区间不同，图表与指标仅使用共同日期。')
  if (a.size !== dates.length || b.size !== dates.length) {
    warnings.push('日期序列不完全一致；跨缺口收益不能视为单日收益，Sharpe 暂不比较。')
    first.sharpe = null
    second.sharpe = null
  }
  if (!left.data_hash || !right.data_hash) warnings.push('历史数据版本未完整记录，无法确认两次行情输入相同。')
  else if (left.data_hash !== right.data_hash) warnings.push('行情数据版本不同，收益变化可能包含数据更新影响。')
  if (!left.source_hash || !right.source_hash) warnings.push('源码版本信息不完整。')
  else if (left.source_hash !== right.source_hash) warnings.push('策略源码发生变化。')
  if (left.engine !== right.engine) warnings.push('组合引擎不同，不宜将指标变化直接归因于调参。')
  return {
    dates: dates.map((d) => `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6)}`),
    left: first,
    right: second,
    differences,
    warnings,
  }
}
