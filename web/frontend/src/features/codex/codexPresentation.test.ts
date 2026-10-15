import { describe, expect, it } from 'vitest'
import {
  formatRecordTime,
  groupRunRecords,
  portfolioRuleLabel,
  runRecordTime,
  serviceMessage,
} from './codexPresentation'
import type { Run } from './codexTypes'

function record(taskId: string, times: Partial<Run> = {}): Run {
  return {
    task_id: taskId,
    status: 'qualified',
    running: false,
    iteration: 1,
    total: 1,
    current: '',
    results: [],
    elapsed_sec: 1,
    request: { requirement: taskId, start_date: '20240101', end_date: '20250101' },
    ...times,
  }
}

describe('strategy service presentation', () => {
  it('uses the same Chinese portfolio names and keeps historical semantics distinct', () => {
    expect(['slot_broker', 'fixed_rebalance', 'target_weight'].map(portfolioRuleLabel)).toEqual([
      '独立槽位',
      '固定权重再平衡',
      '动态目标权重',
    ])
    expect(portfolioRuleLabel('broker')).toBe('共享资金（历史规则）')
    expect(portfolioRuleLabel('legacy')).toBe('旧版组合（历史规则）')
    expect(portfolioRuleLabel('unrecognized')).toBe('历史组合规则')
    expect(portfolioRuleLabel(null)).toBe('单股，无组合方式')
  })

  it('translates driver diagnostics while preserving failure and financial facts', () => {
    expect(serviceMessage('Codex CLI exited: gpt-6-luna request failed, 25.50 万')).toBe(
      '策略服务 exited: gpt-6-luna request failed, 25.50 万',
    )
    expect(serviceMessage('Codex 正在修复内存占用')).toBe('策略服务正在修复内存占用')
    expect(serviceMessage('OpenAI / openai-codex SDK unavailable')).toBe('策略服务 / 策略服务 unavailable')
    expect(serviceMessage('回测峰值 1734 MiB，超出上限 1664 MiB')).toBe('回测峰值 1734 MiB，超出上限 1664 MiB')
    expect(serviceMessage('target_weight 目标仓位 60%，本轮无法成交')).toBe('动态目标权重 目标仓位 60%，本轮无法成交')
  })
})

describe('production record dates', () => {
  it('uses the latest genuine activity, completion or start timestamp', () => {
    const run = record('a', {
      start_time: 1000,
      finished_at: 3000,
      activity_updated_at: new Date(2000 * 1000).toISOString(),
    })
    expect(runRecordTime(run)?.label).toBe('完成于')
    expect(runRecordTime(run)?.date.getTime()).toBe(3000 * 1000)
    expect(runRecordTime({ ...run, start_time: 4000, finished_at: null })?.label).toBe('开始于')
  })

  it('does not turn missing or invalid timestamps into a false date', () => {
    expect(
      runRecordTime(record('a', { start_time: 0, finished_at: Number.NaN, activity_updated_at: 'invalid' })),
    ).toBeNull()
    expect(formatRecordTime(record('b'))).toBe('时间未记录')
  })

  it('groups longer histories by local date without dropping records or changing order inside a group', () => {
    const now = new Date(2026, 9, 14, 12)
    const at = (day: number) => new Date(2026, 9, day, 10).getTime() / 1000
    const runs = Array.from({ length: 8 }, (_, index) =>
      record(String(index), index === 7 ? {} : { start_time: at(index < 3 ? 14 : index < 5 ? 13 : 12) }),
    )
    const groups = groupRunRecords(runs, now)
    expect(groups.map((group) => group.label)).toEqual(['今天', '昨天', '更早', '时间未记录'])
    expect(groups.flatMap((group) => group.runs).map((run) => run.task_id)).toEqual(runs.map((run) => run.task_id))
    expect(groupRunRecords(runs.slice(0, 2), now)).toEqual([{ label: '', runs: runs.slice(0, 2) }])
  })
})
