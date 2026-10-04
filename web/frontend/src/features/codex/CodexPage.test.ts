import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import CodexPage from './CodexPage.vue'

const ready = { available: true, authenticated: true, models: [{ id: 'model', name: 'Test Model', default: true }] }
const choices = {
  engines: ['slot_broker', 'slot', 'broker', 'legacy', 'fixed_rebalance', 'target_weight'].map((id) => ({
    id,
    label: id,
    description: id,
    modes: id === 'fixed_rebalance' ? ['curve'] : ['curve', 'assess'],
  })),
  modes: ['curve', 'assess', 'single'].map((id) => ({ id, label: id, description: id })),
}
let authenticated = true
let history: unknown[] = []
let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => {
  history = []
  authenticated = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => ({
      ok: true,
      status: 200,
      json: async () =>
        url.endsWith('/status')
          ? { ...ready, authenticated }
          : url.endsWith('/capabilities')
            ? choices
            : url.endsWith('/source')
              ? { source: 'source', config: '[run]\nrun_mode = assess' }
              : { runs: history },
    })),
  )
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  vi.unstubAllGlobals()
})

describe('Codex production panel', () => {
  it('loads the account and submits fixed numeric conditions in decimal units', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('textarea').setValue('daily momentum')
    await wrapper.get('#codex-model').setValue('model')
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({ run: { task_id: 'task' } }),
    } as Response)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')
    expect(call).toBeDefined()
    expect(JSON.parse(call![1]!.body as string)).toMatchObject({
      requirement: 'daily momentum',
      model: 'model',
      min_return: 1,
      max_drawdown: 0.3,
      min_win_rate: null,
      portfolio_num_j: 3,
      portfolio_num_i: 2,
      iterations: 5,
      portfolio_engine: 'slot_broker',
      run_mode: 'curve',
    })
  })

  it('exposes cancellation for active tasks and never installs an unmet result', async () => {
    history = [
      {
        task_id: 'task',
        status: 'generating',
        running: true,
        iteration: 1,
        total: 5,
        current: '',
        results: [],
        elapsed_sec: 1,
        request: { requirement: 'strategy', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.text()).toContain('取消任务')
    expect(wrapper.text()).not.toContain('安装到策略库')
    const submit = wrapper.findAll('button').find((button) => button.text().includes('开始生成'))!
    expect(submit.attributes('disabled')).toBeDefined()
  })

  it('restores an installed strategy from persisted task metadata', async () => {
    history = [
      {
        task_id: 'task',
        status: 'qualified',
        running: false,
        iteration: 1,
        total: 5,
        current: '',
        results: [],
        elapsed_sec: 1,
        installed_strategy: 'codex_task',
        request: { requirement: 'strategy', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.find('a[href="/strategies/codex_task"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('回测并导出缓存')
  })

  it('submits dynamic exposure and position limits without slot fields', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#codex-engine').setValue('target_weight')
    await wrapper.get('#codex-exposure').setValue('60')
    await wrapper.get('#codex-max-positions').setValue('4')
    await wrapper.get('#codex-frequency').setValue('month_end')
    await wrapper.get('textarea').setValue('dynamic allocation')
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({ run: { task_id: 'task' } }),
    } as Response)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')!
    const payload = JSON.parse(call[1]!.body as string)
    expect(payload).toMatchObject({
      portfolio_engine: 'target_weight',
      target_exposure: 0.6,
      max_positions: 4,
      rebalance_frequency: 'month_end',
    })
    expect(payload).not.toHaveProperty('portfolio_num_j')
    expect(wrapper.text()).not.toContain('每组持仓')
  })

  it('lets an unauthenticated user backtest a fixed allocation once', async () => {
    authenticated = false
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#codex-engine').setValue('fixed_rebalance')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('#codex-model').exists()).toBe(false)
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({ run: { task_id: 'task' } }),
    } as Response)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')!
    expect(JSON.parse(call[1]!.body as string)).toMatchObject({
      portfolio_engine: 'fixed_rebalance',
      iterations: 1,
      target_weights: { '300001.SZ': 1 },
      rebalance_frequency: 'month_start',
      min_win_rate: null,
    })
  })

  it('keeps assessment goals separate and disables the unsupported fixed engine', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#codex-mode').setValue('assess')
    await wrapper.get('#codex-win-rate').setValue('55')
    expect(wrapper.get('#codex-engine option[value="fixed_rebalance"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).not.toContain('累计收益下限')
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({ run: { task_id: 'task' } }),
    } as Response)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')!
    expect(JSON.parse(call[1]!.body as string)).toMatchObject({
      run_mode: 'assess',
      min_return: null,
      max_drawdown: null,
      min_win_rate: 0.55,
    })
  })

  it('submits a standalone stock debug request without portfolio goals', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#codex-mode').setValue('single')
    expect(wrapper.find('#codex-engine').exists()).toBe(false)
    await wrapper.get('#codex-single-stock').setValue('600000.SH')
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({ run: { task_id: 'task' } }),
    } as Response)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')!
    const payload = JSON.parse(call[1]!.body as string)
    expect(payload).toMatchObject({
      run_mode: 'single',
      portfolio_engine: null,
      single_stock_code: '600000.SH',
      min_return: null,
      max_drawdown: null,
      min_win_rate: null,
    })
    expect(payload).not.toHaveProperty('portfolio_num_j')
  })

  it('offers configuration download and never installs an assessment result', async () => {
    history = [
      {
        task_id: 'task',
        status: 'qualified',
        running: false,
        iteration: 1,
        total: 5,
        current: '',
        results: [],
        elapsed_sec: 1,
        request: {
          requirement: 'strategy',
          start_date: '20240101',
          end_date: '20250101',
          run_mode: 'assess',
          portfolio_engine: 'broker',
        },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.text()).not.toContain('安装到策略库')
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('策略源码'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('run_mode = assess')
    expect(wrapper.text()).toContain('下载运行配置')
  })
})
