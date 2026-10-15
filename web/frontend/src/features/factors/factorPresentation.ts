import type { FactorCatalogItem, FactorClassification, FactorStatus } from '../../types/factors'

const classifications: Record<FactorClassification, string> = {
  Passed: '达到研究目标',
  Unmet: '未达研究目标',
  Diagnostic: '诊断结果',
  Invalid: '结果无效',
}

export function factorStatusLabel(classification: FactorClassification, status?: FactorStatus): string {
  if (status === 'stale') return '结果已过期'
  if (status === 'unpublished') return '尚未生成结果'
  if (status === 'invalid') return '结果无效'
  return classifications[classification] || '待检查'
}

export function factorDiagnosticSummary(diagnostics: string[]): string {
  const reasons = new Set<string>()
  for (const diagnostic of diagnostics) {
    if (/factor_sha256|stale source/i.test(diagnostic)) reasons.add('因子源码已变化')
    else if (/description_sha256/i.test(diagnostic)) reasons.add('因子说明已变化')
    else if (/config|canonical_hash/i.test(diagnostic)) reasons.add('评价配置已变化或不一致')
    else if (/contract|dataset|universe/i.test(diagnostic)) reasons.add('研究合同或数据范围不一致')
    else if (/generation|current|missing|not found/i.test(diagnostic)) reasons.add('研究产物缺失或无法读取')
    else reasons.add('研究结果检查未通过')
  }
  return [...reasons].join('、')
}

export function factorAvailability(item: FactorCatalogItem): { title: string; reason: string; next: string } {
  if (item.status === 'stale')
    return {
      title: '结果已过期',
      reason: factorDiagnosticSummary(item.diagnostics) || '当前因子定义与已生成的研究结果不一致',
      next: '请按当前源码与配置重新评价，再使用结果做研究判断。下方数值为已有产物，不代表当前定义的有效结果。',
    }
  if (item.status === 'unpublished')
    return {
      title: '尚未生成研究结果',
      reason: factorDiagnosticSummary(item.diagnostics) || '当前因子还没有可读取的评价产物',
      next: '请先完成因子评价，再查看 IC、衰减、分层与暴露。',
    }
  if (item.status === 'invalid' || item.classification === 'Invalid')
    return {
      title: '研究结果无效',
      reason: factorDiagnosticSummary(item.diagnostics) || '结果未通过有效性检查',
      next: '请查看研究记录中的诊断，修复后重新评价。',
    }
  return {
    title: '研究结果可阅读',
    reason: factorStatusLabel(item.classification),
    next: '请结合 IC、衰减、分层与暴露分析，结果仅适用于所列静态股票池和研究窗口。',
  }
}

export function factorMetric(value: number | null | undefined, percent = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '未生成'
  return percent ? `${(value * 100).toFixed(2)}%` : value.toFixed(3)
}

export function neutralizationLabel(value: string): string {
  const labels: Record<string, string> = {
    not_requested: '未启用中性化',
    applied: '已应用中性化',
    partial: '部分样本已中性化',
    failed: '中性化失败',
    unavailable: '中性化结果不可用',
    not_available: '中性化结果不可用',
    missing: '拟合数据缺失',
    insufficient_samples: '拟合样本不足',
    rank_deficiency: '拟合矩阵秩不足',
    rank_deficiency_allowed: '矩阵秩不足，已按配置继续拟合',
    zero_rank_deficiency: '矩阵秩不足，已按配置置零',
    skipped: '已跳过中性化',
    ok: '拟合完成',
  }
  return labels[value] || '中性化状态待检查'
}

export function decayTrendLabel(value: string | undefined): string {
  const labels: Record<string, string> = {
    decaying: '随周期衰减',
    increasing: '随周期增强',
    improving: '随周期增强',
    unavailable: '数据不足，未生成趋势',
    flat: '变化平稳',
    mixed: '非单调变化',
    insufficient_data: '数据不足',
  }
  return value ? labels[value] || '趋势待检查' : '未生成'
}

export const FACTOR_SERIES_COLORS = ['#1769db', '#18837a', '#ad6b18', '#9655b2']
