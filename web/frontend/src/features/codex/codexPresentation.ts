import type { Run } from './codexTypes'

export const portfolioRuleLabels = {
  slot_broker: '独立槽位',
  fixed_rebalance: '固定权重再平衡',
  target_weight: '动态目标权重',
} as const

export function isPortfolioRule(id: string): id is keyof typeof portfolioRuleLabels {
  return Object.hasOwn(portfolioRuleLabels, id)
}

export function portfolioRuleLabel(id: string | null | undefined): string {
  if (!id) return '单股，无组合方式'
  if (isPortfolioRule(id)) return portfolioRuleLabels[id]
  const historical: Record<string, string> = {
    slot: '独立槽位（历史规则）',
    broker: '共享资金（历史规则）',
    legacy: '旧版组合（历史规则）',
  }
  return historical[id] || '历史组合规则'
}

// Translate service diagnostics for display; retain request IDs and exported artifacts verbatim.
export function serviceMessage(value: string | null | undefined): string {
  return (value || '')
    .replace(/\b(?:openai[-_])?codex(?:[-_][a-z0-9]+)*(?:\.py)?\b(?:\s+(?:CLI|SDK))?/gi, '策略服务')
    .replace(/\bOpenAI\b/gi, '策略服务')
    .replace(/\b(?:slot_broker|fixed_rebalance|target_weight)\b/g, portfolioRuleLabel)
    .replace(/策略服务\s+(?=[\u3400-\u9fff])/g, '策略服务')
}

function epochDate(value: number | null | undefined): Date | null {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) return null
  const date = new Date(value * 1000)
  return Number.isFinite(date.getTime()) ? date : null
}

export function runRecordTime(run: Run): { date: Date; label: string } | null {
  const activity = run.activity_updated_at ? new Date(run.activity_updated_at) : null
  const candidates = [
    { date: activity, label: '最近活动' },
    { date: epochDate(run.finished_at), label: '完成于' },
    { date: epochDate(run.start_time), label: '开始于' },
  ].filter((item): item is { date: Date; label: string } => !!item.date && Number.isFinite(item.date.getTime()))
  return candidates.sort((left, right) => right.date.getTime() - left.date.getTime())[0] ?? null
}

export function formatRecordTime(run: Run): string {
  const time = runRecordTime(run)
  if (!time) return '时间未记录'
  return `${time.label} ${time.date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })}`
}

export function groupRunRecords(runs: Run[], now = new Date()): { label: string; runs: Run[] }[] {
  if (runs.length < 8) return [{ label: '', runs }]
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  const groups = new Map<string, Run[]>([
    ['今天', []],
    ['昨天', []],
    ['更早', []],
    ['时间未记录', []],
  ])
  for (const run of runs) {
    const date = runRecordTime(run)?.date
    const label = !date
      ? '时间未记录'
      : date.toDateString() === now.toDateString()
        ? '今天'
        : date.toDateString() === yesterday.toDateString()
          ? '昨天'
          : '更早'
    groups.get(label)!.push(run)
  }
  return [...groups].filter(([, items]) => items.length).map(([label, items]) => ({ label, runs: items }))
}
