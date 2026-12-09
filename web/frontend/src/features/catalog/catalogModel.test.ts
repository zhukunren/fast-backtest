import { describe, expect, it } from 'vitest'

import type { StrategyLibraryItem } from '../../types/library'
import {
  analyzeEvaluationComparability,
  catalogItemState,
  hasMeaningfulFilter,
  recentValidBacktests,
  matchesCatalogStatus,
  sortCatalogItems,
} from './catalogModel'

function evaluatedItem(
  name: string,
  id: string,
  contextId: string,
  start = '20240101',
  end = '20241231',
  configHash = 'config-a',
): StrategyLibraryItem {
  return {
    name,
    status: 'completed',
    evaluation_identity: {
      id,
      context_id: contextId,
      effective_window: { start_time: start, end_time: end },
      execution_config_hash: configHash,
    },
  }
}

describe('catalogModel', () => {
  it('selects the newest dated usable result across legacy and ISO timestamps', () => {
    const ready = { name: 'ready', status: 'completed', timestamp: '20261124' }
    const recent = { ...ready, name: 'recent', timestamp: '2026-11-24T16:00:00' }
    const invalid = [
      { ...ready, latest_attempt_status: 'failed', timestamp: '2026-11-26' },
      { ...ready, cache_status: 'invalid', timestamp: '2026-11-27' },
      { ...ready, timestamp: 'unavailable' },
    ]
    expect(recentValidBacktests([recent, ready, ...invalid], 2)).toEqual([recent, ready])
    expect(recentValidBacktests(invalid, 2)).toEqual([])
  })
  it('ranks risk-adjusted metrics ahead of cumulative return by default', () => {
    const items: StrategyLibraryItem[] = [
      { name: 'high-return', cum_return: 0.8, sharpe: 0.4, max_drawdown: -0.5 },
      { name: 'stable', cum_return: 0.2, sharpe: 1.8, max_drawdown: -0.08 },
      { name: 'middle', cum_return: 0.35, sharpe: 1.1, max_drawdown: -0.2 },
    ]

    expect(sortCatalogItems(items, 'risk_adjusted').map((item) => item.name)).toEqual([
      'stable',
      'middle',
      'high-return',
    ])
  })

  it('compares strategies with the same backtest window despite different identities/configs', () => {
    const comparable = analyzeEvaluationComparability([
      evaluatedItem('alpha', 'alpha-run', 'protocol-2024'),
      evaluatedItem('beta', 'beta-run', 'protocol-2025', '20240101', '20241231', 'config-b'),
    ])
    const incompatible = analyzeEvaluationComparability([
      evaluatedItem('alpha', 'alpha-run', 'protocol-2024'),
      evaluatedItem('beta', 'beta-run', 'protocol-2025', '20240201', '20241231', 'config-b'),
    ])

    expect(comparable.status).toBe('comparable')
    expect(incompatible.status).toBe('incompatible')
  })

  it('ignores a legacy summary that reports config incompatibility when windows match', () => {
    const result = analyzeEvaluationComparability(
      [
        evaluatedItem('alpha', 'alpha-run', 'protocol-2024'),
        evaluatedItem('beta', 'beta-run', 'protocol-2025', '20240101', '20241231', 'config-b'),
      ],
      {
        comparable: false,
        status_label: '评估条件不一致',
      },
    )

    expect(result.status).toBe('comparable')
    expect(result.label).toBe('回测区间一致')
  })

  it('hides facets with fewer than two meaningful values', () => {
    expect(
      hasMeaningfulFilter([
        { label: '全部', value: 'all' },
        { label: '策略库', value: 'library' },
      ]),
    ).toBe(false)
    expect(
      hasMeaningfulFilter([
        { label: '全部', value: 'all' },
        { label: '动量', value: 'momentum' },
        { label: '反转', value: 'reversal' },
      ]),
    ).toBe(true)
  })

  it('normalizes invalid cache generations as stale and matches stale facets', () => {
    const stale: StrategyLibraryItem = {
      name: 'stale-result',
      status: 'stale',
      cache_status: 'invalid',
    }
    const ready: StrategyLibraryItem = {
      name: 'ready-result',
      status: 'completed',
      cache_status: 'valid',
    }

    expect(catalogItemState(stale)).toBe('stale')
    expect(matchesCatalogStatus(stale, 'stale')).toBe(true)
    expect(matchesCatalogStatus(stale, 'invalid')).toBe(true)
    expect(catalogItemState(ready)).toBe('ready')
    expect(matchesCatalogStatus(ready, 'completed')).toBe(true)
  })
})
