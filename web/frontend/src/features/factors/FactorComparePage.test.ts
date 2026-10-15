import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const factorApi = vi.hoisted(() => ({ fetchFactorCompare: vi.fn(), fetchFactorCatalog: vi.fn() }))
vi.mock('../../api/factors', () => factorApi)

import FactorComparePage from './FactorComparePage.vue'

const item = (name: string) => ({
  name,
  title: name.toUpperCase(),
  family: 'quality',
  hypothesis: 'test',
  source_version: 'v1',
  generation: 'g1',
  status: 'ready',
  classification: 'Passed',
  evidence_tier: 'static_universe',
  static_universe_limitation: 'static',
  objective_horizon: 5,
  mean_ic: 0.1,
  mean_rank_ic: 0.12,
  ic_ir: 0.8,
  rank_ic_ir: 1.1,
  mean_long_short: 0.03,
  valid_dates: 120,
  coverage: 0.9,
  neutralization_state: 'not_requested',
  evaluation_window: {},
  last_run_time: '',
  comparability_digest: 'same',
  diagnostics: [],
})

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/factors/compare?names=a,b')
  factorApi.fetchFactorCatalog.mockResolvedValue({ items: [item('a'), item('b')] })
})

describe('FactorComparePage', () => {
  it('renders metrics and series only when contracts are comparable', async () => {
    factorApi.fetchFactorCompare.mockResolvedValue({
      schema_version: 'factor-compare-v1',
      names: ['a', 'b'],
      comparable: true,
      diagnostics: [],
      items: [item('a'), item('b')],
      horizon_decay: {
        a: { schema_version: 'factor-horizon-decay-v1', metrics: [] },
        b: { schema_version: 'factor-horizon-decay-v1', metrics: [] },
      },
      daily_ic: {
        a: {
          schema_version: 'factor-daily-ic-v1',
          records: [
            { trade_date: '2024-01-01', horizon: 5, rank_ic: 0.1 },
            { trade_date: '2024-01-01', horizon: 1, rank_ic: 0.9 },
          ],
        },
        b: { schema_version: 'factor-daily-ic-v1', records: [{ trade_date: '2024-01-01', horizon: 5, rank_ic: 0.2 }] },
      },
    })
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    await flushPromises()
    expect(wrapper.findAll('.factor-series-chart')).toHaveLength(1)
    expect(wrapper.text()).toContain('A')
    expect(factorApi.fetchFactorCompare).toHaveBeenCalledWith(['a', 'b'])
    expect(wrapper.findAll('[data-horizon]').map((group) => group.attributes('data-horizon'))).toEqual(['5', '5'])
  })

  it('shows structured mismatch fields and suppresses charts', async () => {
    factorApi.fetchFactorCompare.mockResolvedValue({
      schema_version: 'factor-compare-v1',
      names: ['a', 'b'],
      comparable: false,
      diagnostics: [{ code: 'contract_mismatch', fields: ['dataset_id', 'horizons'] }],
      items: [item('a'), item('b')],
      horizon_decay: {},
    })
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('dataset_id、horizons')
    expect(wrapper.find('.factor-series-chart').exists()).toBe(false)
  })

  it('uses enhanced decay rows when they are available', async () => {
    factorApi.fetchFactorCompare.mockResolvedValue({
      schema_version: 'factor-compare-v1',
      names: ['a', 'b'],
      comparable: true,
      diagnostics: [],
      items: [item('a'), item('b')],
      horizon_decay: {
        a: {
          schema_version: 'factor-horizon-decay-v1',
          metrics: [],
          horizons: [
            {
              horizon: 5,
              mean_ic: 0.1,
              mean_rank_ic: 0.12,
              ic_ir: 0.8,
              rank_ic_ir: 1.1,
              mean_long_short: 0.03,
              valid_dates: 10,
              coverage: 1,
              rank_ic_retention: 0.75,
            },
          ],
        },
        b: {
          schema_version: 'factor-horizon-decay-v1',
          metrics: [],
          horizons: [
            {
              horizon: 5,
              mean_ic: 0.1,
              mean_rank_ic: 0.11,
              ic_ir: 0.8,
              rank_ic_ir: 1.1,
              mean_long_short: 0.03,
              valid_dates: 10,
              coverage: 1,
              rank_ic_retention: 0.5,
            },
          ],
        },
      },
      daily_ic: {
        a: { schema_version: 'factor-daily-ic-v1', records: [] },
        b: { schema_version: 'factor-daily-ic-v1', records: [] },
      },
    })
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    await flushPromises()
    expect(wrapper.text()).toContain('保留 75.00%')
    expect(wrapper.text()).toContain('保留 50.00%')
  })

  it('falls back to legacy metrics when an enhanced decay array is empty', async () => {
    factorApi.fetchFactorCompare.mockResolvedValue({
      schema_version: 'factor-compare-v1',
      names: ['a', 'b'],
      comparable: true,
      diagnostics: [],
      items: [item('a'), item('b')],
      horizon_decay: {
        a: {
          schema_version: 'factor-horizon-decay-v1',
          horizons: [],
          metrics: [
            {
              horizon: 5,
              mean_ic: 0.1,
              mean_rank_ic: 0.12,
              ic_ir: 0.8,
              rank_ic_ir: 1.1,
              mean_long_short: 0.03,
              valid_dates: 10,
              coverage: 1,
            },
          ],
        },
        b: {
          schema_version: 'factor-horizon-decay-v1',
          horizons: [],
          metrics: [
            {
              horizon: 5,
              mean_ic: 0.1,
              mean_rank_ic: 0.11,
              ic_ir: 0.8,
              rank_ic_ir: 1.1,
              mean_long_short: 0.03,
              valid_dates: 10,
              coverage: 1,
            },
          ],
        },
      },
      daily_ic: {
        a: { schema_version: 'factor-daily-ic-v1', records: [] },
        b: { schema_version: 'factor-daily-ic-v1', records: [] },
      },
    })
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    await flushPromises()
    expect(wrapper.text()).toContain('0.120')
    expect(wrapper.text()).toContain('0.110')
  })

  it('shows a neutral empty state for fewer than two names before requesting the API', async () => {
    const wrapper = mount(FactorComparePage, { props: { names: ['a'] } })
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('.factor-compare-empty').text()).toContain('2 至 4')
    expect(factorApi.fetchFactorCompare).not.toHaveBeenCalled()
  })

  it('offers an inline selector with count limits and truthful insufficient catalog feedback', async () => {
    factorApi.fetchFactorCatalog.mockResolvedValueOnce({ items: [item('a')] })
    const wrapper = mount(FactorComparePage, { props: { names: [] }, attachTo: document.body })
    await flushPromises()
    await wrapper.get('button[aria-controls="factor-compare-selector"]').trigger('click')
    expect(wrapper.get('#factor-compare-selector').text()).toContain('当前目录仅有 1 个因子')
    expect(wrapper.get('input[aria-label="搜索对比因子"]').element).toBe(document.activeElement)
    await wrapper.get('input[aria-label="对比选择 A"]').setValue(true)
    expect(wrapper.get('.factor-selector-actions a').attributes('aria-disabled')).toBe('true')
    expect(wrapper.get('.factor-selector-actions a').attributes('href')).toBeUndefined()
    expect(factorApi.fetchFactorCompare).not.toHaveBeenCalled()
  })

  it('persists 2 to 4 selected real factors and preserves a safe return target', async () => {
    factorApi.fetchFactorCatalog.mockResolvedValueOnce({ items: ['a', 'b', 'c', 'd', 'e'].map(item) })
    const wrapper = mount(FactorComparePage, { props: { names: [], returnTo: '/factors?family=quality' } })
    await flushPromises()
    await wrapper.get('button[aria-controls="factor-compare-selector"]').trigger('click')
    for (const name of ['A', 'B', 'C', 'D']) await wrapper.get(`input[aria-label="对比选择 ${name}"]`).setValue(true)
    expect(wrapper.get('input[aria-label="对比选择 E"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.factor-selector-actions a').attributes('href')).toBe(
      '/factors/compare?names=a%2Cb%2Cc%2Cd&returnTo=%2Ffactors%3Ffamily%3Dquality',
    )
    await wrapper.get('.factor-selector-actions a').trigger('click')
    expect(JSON.parse(window.sessionStorage.getItem('factor-library:compare-selection') || '[]')).toEqual([
      'a',
      'b',
      'c',
      'd',
    ])
  })

  it('reloads changed names and ignores responses from the previous route', async () => {
    let resolvePrevious!: (value: unknown) => void
    factorApi.fetchFactorCompare.mockReturnValueOnce(
      new Promise((resolve) => {
        resolvePrevious = resolve
      }),
    )
    const wrapper = mount(FactorComparePage, { props: { names: ['a', 'b'] } })
    factorApi.fetchFactorCompare.mockResolvedValueOnce({
      names: ['c', 'd'],
      comparable: false,
      diagnostics: [],
      items: [item('c'), item('d')],
      horizon_decay: {},
    })
    await wrapper.setProps({ names: ['c', 'd'] })
    await flushPromises()
    resolvePrevious({
      names: ['a', 'b'],
      comparable: false,
      diagnostics: [],
      items: [item('a'), item('b')],
      horizon_decay: {},
    })
    await flushPromises()
    expect(wrapper.findAll('tbody .factor-name-cell a').map((link) => link.text())).toEqual(['C', 'D'])
    expect(factorApi.fetchFactorCompare).toHaveBeenLastCalledWith(['c', 'd'])
  })

  it('clears an invalid selection error when the route receives enough names', async () => {
    const wrapper = mount(FactorComparePage, { props: { names: ['a'] } })
    await flushPromises()
    factorApi.fetchFactorCompare.mockResolvedValueOnce({
      names: ['a', 'b'],
      comparable: true,
      diagnostics: [],
      items: [item('a'), item('b')],
      horizon_decay: {},
    })
    await wrapper.setProps({ names: ['a', 'b'] })
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
  })
})
