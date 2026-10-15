import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { FactorCatalogItem } from '../../types/factors'

const factorApi = vi.hoisted(() => ({
  fetchFactorCatalog: vi.fn(),
  submitFactorRun: vi.fn(),
  fetchResearchTask: vi.fn(),
}))
vi.mock('../../api/factors', () => factorApi)

import FactorLibraryPage from './FactorLibraryPage.vue'
import { FACTOR_COMPARE_SELECTION_KEY } from './useFactorSelection'

const items: FactorCatalogItem[] = [
  {
    name: 'factor_a',
    title: '质量因子',
    family: 'quality',
    hypothesis: '盈利质量改善',
    source_version: 'v1',
    generation: 'g1',
    status: 'ready',
    classification: 'Passed',
    evidence_tier: 'static_universe',
    static_universe_limitation: 'static only',
    objective_horizon: 5,
    mean_ic: 0.1,
    mean_rank_ic: 0.12,
    ic_ir: 0.8,
    rank_ic_ir: 1.1,
    mean_long_short: 0.03,
    valid_dates: 120,
    coverage: 0.9,
    neutralization_state: 'not_requested',
    evaluation_window: { start_date: '2024-01-01', end_date: '2024-12-31' },
    last_run_time: '2026-08-25',
    comparability_digest: 'a',
    diagnostics: [],
  },
  {
    name: 'factor_b',
    title: '动量因子',
    family: 'momentum',
    hypothesis: '趋势延续',
    source_version: 'v2',
    generation: 'g2',
    status: 'stale',
    classification: 'Unmet',
    evidence_tier: 'static_universe',
    static_universe_limitation: 'static only',
    objective_horizon: 10,
    mean_ic: 0.02,
    mean_rank_ic: 0.03,
    ic_ir: 0.2,
    rank_ic_ir: 0.3,
    mean_long_short: 0.01,
    valid_dates: 100,
    coverage: 0.7,
    neutralization_state: 'applied',
    evaluation_window: { start_date: '2024-01-01', end_date: '2024-12-31' },
    last_run_time: '2026-08-24',
    comparability_digest: 'b',
    diagnostics: ['stale source'],
  },
]

async function mountPage() {
  const wrapper = mount(FactorLibraryPage, { attachTo: document.body })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/factors')
  factorApi.fetchFactorCatalog.mockResolvedValue({
    schema_version: 'factor-catalog-v1',
    count: 2,
    items,
    capabilities: { evaluation: true },
  })
})

describe('FactorLibraryPage', () => {
  it('expands each factor independently while keeping selection and evaluation available', async () => {
    const wrapper = await mountPage()
    const rows = wrapper.findAll('.factor-table tbody tr')
    const toggle = rows[0]!.get('.factor-mobile-toggle-cell button')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    for (const id of toggle.attributes('aria-controls')!.split(' ')) {
      expect(rows[0]!.find(`[id="${id}"]`).exists()).toBe(true)
    }
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(rows[1]!.attributes('data-mobile-metrics-open')).toBe('false')
    expect(rows[0]!.get('.factor-core-metric').text()).toBe('0.120')
    expect(rows[0]!.get('.factor-row-actions button').attributes('disabled')).toBeUndefined()
    expect(factorApi.submitFactorRun).not.toHaveBeenCalled()
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })
  it('filters independently and persists only the factor compare selection', async () => {
    window.sessionStorage.setItem('strategy-library:compare-selection', JSON.stringify(['strategy_a']))
    const wrapper = await mountPage()
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    await wrapper.get('input[aria-label="搜索因子"]').setValue('质量')
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(window.location.search).toContain('q=%E8%B4%A8%E9%87%8F')
    await wrapper.get('input[aria-label="选择 质量因子"]').setValue(true)
    expect(JSON.parse(window.sessionStorage.getItem(FACTOR_COMPARE_SELECTION_KEY) || '[]')).toEqual(['factor_a'])
    expect(JSON.parse(window.sessionStorage.getItem('strategy-library:compare-selection') || '[]')).toEqual([
      'strategy_a',
    ])
  })

  it('shows stale status and submits a typed factor task', async () => {
    factorApi.submitFactorRun.mockResolvedValue({
      ok: true,
      status: 202,
      data: {
        task_id: 'task-1',
        kind: 'factor_evaluation',
        target_names: ['factor_b'],
        run_contract_hash: '',
        resource: 'panel_cpu_memory',
        status: 'pending',
        stage: 'queued',
        progress: 0,
        error: '',
        submitted_at: 1,
        started_at: null,
        finished_at: null,
        cancellation_requested: false,
      },
    })
    factorApi.fetchResearchTask.mockResolvedValue({
      task_id: 'task-1',
      kind: 'factor_evaluation',
      target_names: ['factor_b'],
      status: 'completed',
      stage: 'completed',
      progress: 1,
    })
    const wrapper = await mountPage()
    expect(wrapper.text()).toContain('结果已过期')
    expect(wrapper.get('tbody tr.is-stale .factor-status-cell > small').text()).toContain('源码已变化')
    const row = wrapper.findAll('tbody tr')[1]
    await row.get('.factor-row-actions button').trigger('click')
    await flushPromises()
    expect(factorApi.submitFactorRun).toHaveBeenCalledWith(['factor_b'])
    expect(wrapper.get('.factor-task-strip').text()).toContain('queued')
  })

  it('hides evaluation controls when the Web workspace is read-only', async () => {
    factorApi.fetchFactorCatalog.mockResolvedValueOnce({
      schema_version: 'factor-catalog-v1',
      count: 2,
      items,
      capabilities: { evaluation: false },
    })
    const wrapper = await mountPage()
    expect(wrapper.find('button.factor-command').exists()).toBe(false)
    expect(wrapper.findAll('button.factor-row-command')).toHaveLength(0)
    expect(wrapper.text()).not.toContain('评价选中')
    expect(factorApi.submitFactorRun).not.toHaveBeenCalled()
  })

  it('collapses advanced filters while preserving their query and supports zero metrics', async () => {
    window.history.replaceState({}, '', '/factors?family=quality')
    factorApi.fetchFactorCatalog.mockResolvedValueOnce({ items: [{ ...items[0], mean_rank_ic: 0, coverage: null }] })
    const wrapper = await mountPage()
    expect(wrapper.get('#factor-advanced-filters').isVisible()).toBe(false)
    expect(wrapper.get('select[aria-label="因子家族"]').element).toHaveProperty('value', 'quality')
    expect(wrapper.get('tbody').text()).toContain('0.000')
    expect(wrapper.get('tbody').text()).toContain('未生成')
    await wrapper.get('button[aria-controls="factor-advanced-filters"]').trigger('click')
    expect(wrapper.get('#factor-advanced-filters').isVisible()).toBe(true)
    expect(wrapper.findAll('.factor-overview-strip > div')).toHaveLength(3)
    expect(wrapper.text()).not.toContain('当前可见')
  })

  it('renders error and empty states without stale rows', async () => {
    factorApi.fetchFactorCatalog.mockRejectedValueOnce(new Error('service unavailable'))
    const failed = await mountPage()
    expect(failed.get('[role="alert"]').text()).toContain('service unavailable')
    factorApi.fetchFactorCatalog.mockResolvedValueOnce({ schema_version: 'factor-catalog-v1', count: 0, items: [] })
    const empty = await mountPage()
    expect(empty.text()).toContain('没有符合当前筛选条件的因子')
  })
})
