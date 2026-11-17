import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import CodexBriefPanel from './CodexBriefPanel.vue'
import capabilityFixture from './codexCapabilities.fixture.json'
import { policyForRequest, type Capabilities } from './codexPolicies'
import type { Run } from './codexTypes'

const base = { requirement: '测试条件', start_date: '20240101', end_date: '20250101', run_mode: 'curve', iterations: 1 }

describe('production conditions', () => {
  it.each(['fixed_rebalance', 'preset_a'])('renders configured weights for %s', (portfolio_engine) => {
    const request: Run['request'] = {
      ...base,
      portfolio_engine,
      target_weights: { '300001.SZ': 0.6, '600001.SH': 0.4 },
      rebalance_frequency: 'month_start',
      min_win_rate: 0.5,
    }
    const view = mount(CodexBriefPanel, {
      props: {
        request,
        modeLabel: '组合回测',
        engineLabel: '配置权重',
        inputPolicy: policyForRequest(request, capabilityFixture.extended as Capabilities),
      },
    })
    expect(view.text()).toContain('固定股票权重')
    expect(view.text()).toContain('300001.SZ · 60%')
    expect(view.text()).toContain('600001.SH · 40%')
    expect(view.text()).toContain('月初')
    expect(view.text()).not.toContain('组合 / 每组持仓')
    expect(view.text()).not.toContain('实际交易胜率下限')
    view.unmount()
  })

  it.each(['target_weight', 'preset_b'])('renders strategy weight conditions for %s', (portfolio_engine) => {
    const request: Run['request'] = {
      ...base,
      portfolio_engine,
      target_exposure: 0.6,
      max_positions: 4,
      rebalance_frequency: 'month_end',
      min_win_rate: 0.5,
    }
    const view = mount(CodexBriefPanel, {
      props: {
        request,
        modeLabel: '组合回测',
        engineLabel: '策略权重',
        inputPolicy: policyForRequest(request, capabilityFixture.extended as Capabilities),
      },
    })
    expect(view.text()).toContain('60% / 4 只')
    expect(view.text()).toContain('月末决策')
    expect(view.text()).toContain('实际交易胜率下限')
    expect(view.text()).not.toContain('组合 / 每组持仓')
    view.unmount()
  })

  it.each([
    [{ target_weights: { '300001.SZ': 1 }, rebalance_frequency: 'daily' }, '固定股票权重'],
    [{ target_exposure: 0.7, max_positions: 3, rebalance_frequency: 'week_end' }, '70% / 3 只'],
    [{ portfolio_num_j: 3, portfolio_num_i: 2 }, '3 组 × 2 只'],
  ])('uses saved conditions when a historical preset is no longer advertised', (fields, text) => {
    const view = mount(CodexBriefPanel, {
      props: {
        request: { ...base, portfolio_engine: 'retired_preset', ...fields },
        modeLabel: '组合回测',
        engineLabel: '历史规则',
      },
    })
    expect(view.text()).toContain(text)
    view.unmount()
  })

  it('does not invent slot counts for an unknown incomplete request', () => {
    const view = mount(CodexBriefPanel, {
      props: { request: { ...base, portfolio_engine: 'unknown' }, modeLabel: '组合回测', engineLabel: '未知规则' },
    })
    expect(view.text()).toContain('历史记录未披露')
    expect(view.text()).not.toContain('组 ×')
    view.unmount()
  })
})
