import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const factorApi = vi.hoisted(() => ({ fetchFactorCompare: vi.fn() }))
vi.mock('../../api/factors', () => factorApi)

import FactorComparePage from './FactorComparePage.vue'

const item = (name: string) => ({
  name, title: name.toUpperCase(), family: 'quality', hypothesis: 'test', source_version: 'v1', generation: 'g1',
  status: 'ready', classification: 'Passed', evidence_tier: 'static_universe', static_universe_limitation: 'static',
  objective_horizon: 5, mean_ic: 0.1, mean_rank_ic: 0.12, ic_ir: 0.8, rank_ic_ir: 1.1,
  mean_long_short: 0.03, valid_dates: 120, coverage: 0.9, neutralization_state: 'not_requested',
  evaluation_window: {}, last_run_time: '', comparability_digest: 'same', diagnostics: [],
})

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/factors/compare?names=a,b')
})

describe('FactorComparePage', () => {
  it('renders metrics and series only when contracts are comparable', async () => {
    factorApi.fetchFactorCompare.mockResolvedValue({
      schema_version: 'factor-compare-v1', names: ['a', 'b'], comparable: true, diagnostics: [], items: [item('a'), item('b')],
      horizon_decay: { a: { schema_version: 'factor-horizon-decay-v1', metrics: [] }, b: { schema_version: 'factor-horizon-decay-v1', metrics: [] } },
      daily_ic: {
        a: { schema_version: 'factor-daily-ic-v1', records: [{ trade_date: '2024-01-01', horizon: 5, rank_ic: 0.1 }] },
        b: { schema_version: 'factor-daily-ic-v1', records: [{ trade_date: '2024-01-01', horizon: 5, rank_ic: 0.2 }] },
      },
    })
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    await flushPromises()
    expect(wrapper.findAll('.factor-series-chart')).toHaveLength(2)
    expect(wrapper.text()).toContain('A')
    expect(factorApi.fetchFactorCompare).toHaveBeenCalledWith(['a', 'b'])
  })

  it('shows structured mismatch fields and suppresses charts', async () => {
    factorApi.fetchFactorCompare.mockResolvedValue({
      schema_version: 'factor-compare-v1', names: ['a', 'b'], comparable: false,
      diagnostics: [{ code: 'contract_mismatch', fields: ['dataset_id', 'horizons'] }],
      items: [item('a'), item('b')], horizon_decay: {},
    })
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('dataset_id、horizons')
    expect(wrapper.find('.factor-series-chart').exists()).toBe(false)
  })

  it('rejects fewer than two names before requesting the API', async () => {
    const wrapper = mount(FactorComparePage, { props: { names: ['a'] } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('2 至 4')
    expect(factorApi.fetchFactorCompare).not.toHaveBeenCalled()
  })
})
