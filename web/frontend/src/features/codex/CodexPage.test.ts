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
  window.sessionStorage.removeItem('strategy-production:user-token')
  vi.unstubAllGlobals()
})

describe('Codex production panel', () => {
  it('opens the selected portfolio animation and applies a preview only after confirmation', async () => {
    wrapper = mount(CodexPage, { attachTo: document.body, global: { stubs: { teleport: true } } })
    await flushPromises()
    await wrapper.get('#codex-engine').setValue('slot')
    await wrapper.get('.codex-explanation-button').trigger('click')
    await flushPromises()
    await vi.waitFor(() => expect(wrapper!.find('[role="dialog"]').exists()).toBe(true))
    expect((wrapper.get('#portfolio-help-engine').element as HTMLSelectElement).value).toBe('slot')
    await wrapper.get('#portfolio-help-engine').setValue('fixed_rebalance')
    expect((wrapper.get('#codex-engine').element as HTMLSelectElement).value).toBe('slot')
    await wrapper.get('.portfolio-help-actions .dialog-primary').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect((wrapper.get('#codex-engine').element as HTMLSelectElement).value).toBe('fixed_rebalance')
    expect(wrapper.find('#codex-model').exists()).toBe(false)
    await wrapper.get('#codex-mode').setValue('single')
    expect(wrapper.find('.codex-explanation-button').exists()).toBe(false)
  })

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
    expect(wrapper.findAll('button').some((button) => button.text().trim() === '保存策略')).toBe(false)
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

  it('requests a stock projection while retaining the panel portfolio conditions', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#codex-panel-debug-stock').setValue('300001.SZ')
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
      run_mode: 'curve',
      portfolio_engine: 'slot_broker',
      portfolio_num_j: 3,
      portfolio_num_i: 2,
      min_return: 1,
      max_drawdown: 0.3,
      panel_debug_stock: '300001.SZ',
    })
    expect(JSON.parse(call[1]!.body as string)).not.toHaveProperty('single_stock_code')
  })

  it('shows the projected cross-sectional data in the iteration result', async () => {
    history = [
      {
        task_id: 'task',
        status: 'qualified',
        running: false,
        iteration: 1,
        total: 5,
        current: '',
        elapsed_sec: 1,
        request: {
          requirement: 'rules',
          start_date: '20250102',
          end_date: '20250331',
          run_mode: 'curve',
          panel_debug_stock: '300001.SZ',
        },
        results: [
          {
            iteration: 1,
            valid: true,
            qualified: true,
            panel_debug: {
              status: 'available',
              stock_code: '300001.SZ',
              row_count: 1,
              columns: ['trade_date', 'rank'],
              rows: [{ trade_date: '2025-01-02', rank: 2 }],
              preview_truncated: false,
            },
          },
        ],
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.get('.codex-panel-debug').text()).toContain('300001.SZ')
    expect(wrapper.get('.codex-panel-debug').text()).toContain('完整股票池')
    expect(wrapper.get('.codex-panel-debug table').text()).toContain('rank')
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
    expect(wrapper.findAll('button').some((button) => button.text().trim() === '保存策略')).toBe(false)
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('策略源码'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('run_mode = assess')
    expect(wrapper.text()).toContain('下载运行配置')
  })
})

function researchRun(changes: Record<string, unknown> = {}) {
  return {
    task_id: 'owned-task',
    status: 'qualified',
    running: false,
    iteration: 1,
    total: 3,
    current: '',
    results: [],
    elapsed_sec: 1,
    request: { requirement: 'Owned strategy', start_date: '20250102', end_date: '20250331', run_mode: 'curve' },
    ...changes,
  }
}

describe('Personal strategy artifacts and research conversation', () => {
  it('saves a personal artifact without treating it as a trusted library name', async () => {
    history = [researchRun()]
    wrapper = mount(CodexPage)
    await flushPromises()
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ strategy: { strategy_id: 'strategy-owned', revision: 'revision-one' } }),
    } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('保存策略'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('已保存到个人策略库：strategy-owned')
    expect(wrapper.text()).not.toContain('回测并导出缓存')
    expect(wrapper.find('a[href="/strategies/strategy-owned"]').exists()).toBe(false)
  })

  it('restores an automatic save and replays only its opaque personal reference', async () => {
    history = [researchRun({ saved_strategy: 'strategy-owned', save_status: 'saved' })]
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.findAll('button').some((button) => button.text().trim() === '保存策略')).toBe(false)
    const next = researchRun({ task_id: 'replay', running: true, status: 'backtesting' })
    history = [next, ...history]
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, status: 202, json: async () => ({ run: next }) } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('重跑已保存策略'))!
      .trigger('click')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, init]) => url === '/api/codex/strategies/strategy-owned/runs' && init?.method === 'POST')!
    expect(JSON.parse(String(call[1]?.body))).toEqual({})
    expect(wrapper.text()).toContain('回测中')
    expect(vi.mocked(fetch).mock.calls.some(([url]) => url === '/api/strategy-runs')).toBe(false)
  })

  it('retains the response contract of historical trusted installations', async () => {
    history = [researchRun()]
    wrapper = mount(CodexPage)
    await flushPromises()
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ strategy: { name: 'legacy-owned' } }),
    } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('保存策略'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.find('a[href="/strategies/legacy-owned"]').exists()).toBe(true)
  })

  it.each([true, false])(
    'submits only a message while running=%s and retains fixed conditions on the server',
    async (running) => {
      history = [
        researchRun({ running, status: running ? 'generating' : 'unmet', can_steer: running, can_continue: !running }),
      ]
      wrapper = mount(CodexPage)
      await flushPromises()
      await wrapper.get('#codex-follow-up').setValue(' improve momentum ')
      const next = researchRun({ task_id: 'continued-task', running: true, status: 'generating' })
      if (!running) history = [next, ...history]
      vi.mocked(fetch).mockResolvedValueOnce({
        ok: true,
        status: 202,
        json: async () => (running ? { accepted: true, sequence: 1 } : { run: next }),
      } as Response)
      await wrapper.get('.codex-follow-up').trigger('submit')
      await flushPromises()
      const url = `/api/codex/runs/owned-task/${running ? 'message' : 'continue'}`
      const call = vi.mocked(fetch).mock.calls.find(([target, init]) => target === url && init?.method === 'POST')!
      expect(JSON.parse(String(call[1]?.body))).toEqual({ message: 'improve momentum' })
      expect(wrapper.text()).toContain(running ? '等待模型处理' : '原回测条件保持不变')
    },
  )

  it('shows a save failure and does not fabricate a saved reference', async () => {
    history = [researchRun()]
    wrapper = mount(CodexPage)
    await flushPromises()
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ strategy: {} }) } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('保存策略'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('保存响应无效')
    expect(wrapper.text()).not.toContain('已保存到个人策略库')
  })

  it('ignores a delayed response from the previous access identity', async () => {
    const fallback = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: false,
      status: 401,
      json: async () => ({ error: 'auth required' }),
    } as Response)
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.find('#codex-token').exists()).toBe(true)
    let resolveOld!: (value: Response) => void
    const pending = new Promise<Response>((resolve) => {
      resolveOld = resolve
    })
    vi.mocked(fetch).mockImplementation((url, init) => (String(url).endsWith('/runs') ? pending : fallback(url, init)))
    await wrapper.get('button[aria-label="刷新连接状态"]').trigger('click')
    await wrapper.get('#codex-token').setValue('b'.repeat(32))
    await wrapper.get('.codex-auth').trigger('submit')
    resolveOld({
      ok: true,
      status: 200,
      json: async () => ({ runs: [researchRun({ request: { requirement: 'Previous identity private result' } })] }),
    } as Response)
    await flushPromises()
    expect(wrapper.text()).not.toContain('Previous identity private result')
    expect(wrapper.text()).toContain('暂无生产任务')
  })
})
