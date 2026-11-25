import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import CodexPage from './CodexPage.vue'
import capabilityFixture from './codexCapabilities.fixture.json'
import { cacheExportTasks, stopCacheExportTracking } from '../../stores/cacheExportStore'
import { clearFinishedTask, currentBacktestTask, registerTaskCompleted } from '../../stores/taskStore'
import { refreshWorkspaceTasks, taskNotices, trackProduction, workspaceTasks } from '../../stores/workspaceTasks'

const ready = {
  available: true,
  authenticated: true,
  models: [
    { id: 'gpt-6-luna', name: 'GPT-6 Luna', default: true },
    { id: 'gpt-5.6-sol', name: 'GPT-5.6-Sol', default: false },
    { id: 'gpt-6-astra', name: 'GPT-6-Astra', default: false },
    { id: 'model', name: 'Test Model', default: false },
  ],
}
const choices = capabilityFixture.builtin
let capabilityResponse = choices
let authenticated = true
let history: any[] = []
let wrapper: ReturnType<typeof mount> | undefined

function productionRecord(taskId: string, requirement: string, running = false) {
  return {
    task_id: taskId,
    status: running ? 'generating' : 'qualified',
    running,
    iteration: 1,
    total: 3,
    results: [],
    elapsed_sec: 10,
    current: '',
    request: { requirement, start_date: '20240101', end_date: '20250101' },
  }
}
function deleteDialogButton(selector: string): HTMLButtonElement {
  return document.querySelector<HTMLButtonElement>(`.codex-delete-dialog ${selector}`)!
}

beforeEach(() => {
  capabilityResponse = choices
  history = []
  authenticated = true
  // happy-dom treats multiples of step=0.1 as mismatches; Chromium is checked separately.
  vi.spyOn(HTMLFormElement.prototype, 'reportValidity').mockReturnValue(true)
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, options?: RequestInit) => {
      const body = options?.body ? JSON.parse(options.body as string) : {}
      let data: unknown
      if (url.endsWith('/status')) data = { ...ready, authenticated }
      else if (url.endsWith('/capabilities')) data = capabilityResponse
      else if (url.endsWith('/config')) data = { config: '[run]\nrun_mode = assess' }
      else if (url.endsWith('/runs') && options?.method === 'POST') {
        const run = {
          task_id: 'task',
          request: body,
          running: true,
          status: 'generating',
          iteration: 1,
          total: body.iterations,
          results: [],
          elapsed_sec: 0,
          current: '',
        }
        history = [run]
        data = { run }
      } else if (options?.method === 'DELETE') {
        const taskId = decodeURIComponent(url.split('/').at(-1)!)
        history = history.filter((run) => run.task_id !== taskId)
        data = { deleted: true, task_id: taskId }
      } else data = { runs: history }
      return { ok: true, status: 200, json: async () => structuredClone(data) }
    }),
  )
})
afterEach(() => {
  stopCacheExportTracking()
  for (const task of Object.values(cacheExportTasks.value)) registerTaskCompleted(task.taskId, false, '测试清理')
  for (const id of Object.keys(cacheExportTasks.value)) delete cacheExportTasks.value[id]
  clearFinishedTask()
  wrapper?.unmount()
  wrapper = undefined
  window.sessionStorage.removeItem('strategy-production:user-token')
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('Codex production panel', () => {
  it('keeps the newer completion in the page and task center when an older history response arrives', async () => {
    const previousTasks = workspaceTasks.value
    const previousNotices = taskNotices.value
    workspaceTasks.value = []
    taskNotices.value = []
    const running = productionRecord('late-history', '迟到的历史回包', true)
    const finished = { ...running, running: false, status: 'qualified' }
    const historyResponse = (run: typeof running) => new Response(JSON.stringify({ runs: [run] }))
    const baseFetch = globalThis.fetch
    let reads = 0
    let releasePageHistory!: (response: Response) => void
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, options?: RequestInit) => {
        if (url !== '/api/codex/runs' || options?.method === 'POST') return baseFetch(url, options)
        if (++reads === 1)
          return new Promise<Response>((resolve) => {
            releasePageHistory = resolve
          })
        return historyResponse(finished)
      }),
    )

    try {
      trackProduction(running)
      wrapper = mount(CodexPage)
      await vi.waitFor(() => expect(reads).toBe(1))
      await refreshWorkspaceTasks()
      expect(workspaceTasks.value[0]).toMatchObject({ status: 'qualified', running: false })
      expect(taskNotices.value).toHaveLength(1)

      releasePageHistory(historyResponse(running))
      await flushPromises()
      expect(workspaceTasks.value[0]).toMatchObject({ status: 'qualified', running: false })
      expect(wrapper.get('.history-run-meta').text()).toContain('目标达成')
      expect(taskNotices.value).toHaveLength(1)
    } finally {
      workspaceTasks.value = previousTasks
      taskNotices.value = previousNotices
    }
  })

  it.each(['preset_a', 'preset_b'])('submits a new-name preset from its advertised policy: %s', async (id) => {
    capabilityResponse = capabilityFixture.extended
    authenticated = id !== 'preset_a'
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.find(`#codex-engine option[value="${id}"]`).exists()).toBe(true)
    await wrapper.get('#codex-engine').setValue(id)
    expect(wrapper.find('#codex-model').exists()).toBe(id === 'preset_b')
    if (id === 'preset_b') {
      await wrapper.get('#strategy-requirement').setValue('新预设策略')
      await wrapper.get('#codex-exposure').setValue('60')
      await wrapper.get('#codex-max-positions').setValue('4')
      await wrapper.get('#codex-frequency').setValue('month_end')
    }
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeUndefined()
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')!
    const payload = JSON.parse(call[1]!.body as string)
    expect(payload.portfolio_engine).toBe(id)
    const brief = wrapper.getComponent({ name: 'CodexBriefPanel' })
    expect(brief.text()).not.toContain('组 ×')
    expect(brief.text()).toContain(id === 'preset_a' ? '固定股票权重' : '60% / 4 只')
    expect(brief.text()).toContain(id === 'preset_a' ? '月初' : '月末决策')
    expect(wrapper.getComponent({ name: 'CodexRunCard' }).text()).toContain(id === 'preset_a' ? '读取配置' : '策略生成')
    expect(wrapper.getComponent({ name: 'PortfolioRulesDemo' }).props('demoKind')).toBe(
      id === 'preset_a' ? 'fixed_weights' : 'target_weights',
    )
    expect(payload).not.toHaveProperty('portfolio_num_j')
    expect(payload).not.toHaveProperty('portfolio_num_i')
    if (id === 'preset_a')
      expect(payload).toMatchObject({
        iterations: 1,
        target_weights: { '300001.SZ': 1 },
        rebalance_frequency: 'month_start',
        min_win_rate: null,
      })
    else expect(payload).toMatchObject({ target_exposure: 0.6, max_positions: 4, rebalance_frequency: 'month_end' })
  })

  it('blocks submission when the selected engine has no input protocol', async () => {
    capabilityResponse = structuredClone(choices)
    capabilityResponse.engines[0]!.profiles = {} as (typeof capabilityResponse.engines)[0]['profiles']
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('不能猜测输入协议')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeDefined()
    await wrapper.get('.codex-request').trigger('submit')
    expect(
      vi.mocked(fetch).mock.calls.some(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST'),
    ).toBe(false)
  })
  it('restores a production draft after navigating away and allows editing while another task runs', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('保留这份尚未提交的策略要求')
    const dates = wrapper.findAll('input[type="date"]')
    await dates[0]!.setValue('2025-01-01')
    await dates[1]!.setValue('2025-12-31')
    wrapper.unmount()
    wrapper = undefined
    history = [productionRecord('running-other', '正在执行的策略', true)]
    wrapper = mount(CodexPage)
    await flushPromises()
    const restore = wrapper.findAll('button').find((button) => button.text() === '恢复草稿')!
    await restore.trigger('click')
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe(
      '保留这份尚未提交的策略要求',
    )
    expect((wrapper.findAll('input[type="date"]')[0]!.element as HTMLInputElement).value).toBe('2025-01-01')
    expect(wrapper.get('fieldset').attributes('disabled')).toBeUndefined()
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeDefined()
    await wrapper.get('#strategy-requirement').setValue('可以继续编辑下一份草稿')
    expect(wrapper.text()).toContain('草稿已保存')
  })

  it('guides a first connection without an error banner and clears a rejected token after reconnecting', async () => {
    const readyFetch = globalThis.fetch
    let rejectAuth = true
    vi.stubGlobal(
      'fetch',
      vi.fn(async (...args: Parameters<typeof fetch>) => {
        if (rejectAuth) return { ok: false, status: 401, json: async () => ({ error: 'admin_token_required' }) }
        return readyFetch(...args)
      }),
    )
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.find('.codex-error').exists()).toBe(false)
    expect(wrapper.get('.codex-auth-hint').text()).toContain('访问令牌')
    expect(wrapper.get('.codex-auth button').attributes('disabled')).toBeDefined()
    await wrapper.get('#codex-token').setValue('invalid-visual-test-token')
    await wrapper.get('.codex-auth').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.codex-error').text()).toContain('无效或已过期')
    rejectAuth = false
    await wrapper.get('.codex-auth').trigger('submit')
    await flushPromises()
    expect(wrapper.find('.codex-error').exists()).toBe(false)
    expect(wrapper.find('.codex-auth').exists()).toBe(false)
    expect(wrapper.get('.connection-state').text()).toContain('已连接')
  })
  it.each([false, true])(
    'opens a new strategy even with an existing running=%s record and preserves it on polling',
    async (running) => {
      vi.useFakeTimers()
      const old = productionRecord('previous', '历史策略', running)
      history = [
        {
          ...old,
          request: {
            ...old.request,
            start_date: '20210101',
            portfolio_engine: 'target_weight',
            target_exposure: 0.5,
            model: 'gpt-6-luna',
          },
        },
      ]
      wrapper = mount(CodexPage)
      await flushPromises()
      expect(wrapper.get('.codex-composer h2').text()).toBe('新建策略')
      expect(wrapper.find('.codex-detail').exists()).toBe(false)
      expect(wrapper.find('.history-run-select[aria-current]').exists()).toBe(false)
      expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe('')
      expect((wrapper.get('#codex-engine').element as HTMLSelectElement).value).toBe('slot_broker')
      expect((wrapper.get('#codex-model').element as HTMLSelectElement).value).toBe('gpt-5.6-sol')
      expect((wrapper.get('input[type="date"]').element as HTMLInputElement).value).toBe('2024-01-01')
      await wrapper.get('#strategy-requirement').setValue('新策略草稿')
      await vi.advanceTimersByTimeAsync(3000)
      await flushPromises()
      expect(wrapper.find('.codex-detail').exists()).toBe(false)
      expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe('新策略草稿')
      await wrapper.get('.history-run-select').trigger('click')
      expect(wrapper.get('.codex-detail').text()).toContain('历史策略')
    },
  )

  it('keeps run mode and portfolio rule inside collapsed advanced settings for new strategies', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    const advanced = wrapper.get<HTMLDetailsElement>('.advanced-settings')
    expect(advanced.attributes('open')).toBeUndefined()
    expect(advanced.find('#codex-mode').exists()).toBe(true)
    expect(advanced.find('#codex-engine').exists()).toBe(true)
    expect(wrapper.get('.essential-settings').findAll('select')).toHaveLength(0)
    advanced.element.open = true
    await advanced.trigger('toggle')
    await advanced.get('#codex-engine').setValue('target_weight')
    expect(wrapper.find('#codex-exposure').exists()).toBe(true)
    await advanced.get('#codex-mode').setValue('single')
    expect(wrapper.find('#codex-engine').exists()).toBe(false)
    expect(wrapper.find('#codex-single-stock').exists()).toBe(true)
    await wrapper.get('.new-task').trigger('click')
    expect(advanced.attributes('open')).toBeUndefined()
  })

  it('defaults to twenty valid backtests, allows forty, and resets new tasks to twenty', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    const budget = wrapper.get<HTMLInputElement>('#codex-iterations')
    expect(budget.element.value).toBe('20')
    await budget.setValue(40)
    expect(budget.element.validity.valid).toBe(true)
    await wrapper.get('#strategy-requirement').setValue('最多四十次')
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    const call = vi.mocked(fetch).mock.calls.find(([, options]) => options?.method === 'POST')!
    expect(JSON.parse(call[1]!.body as string).iterations).toBe(40)
    await wrapper.get('.new-task').trigger('click')
    expect(wrapper.get<HTMLInputElement>('#codex-iterations').element.value).toBe('20')
  })

  it('reveals an out-of-range backtest budget and blocks submission', async () => {
    vi.mocked(HTMLFormElement.prototype.reportValidity).mockReturnValue(false)
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('次数限制')
    await wrapper.get('#codex-mode').setValue('single')
    const budget = wrapper.get<HTMLInputElement>('#codex-iterations')
    await budget.setValue(41)
    expect(budget.element.validity.rangeOverflow).toBe(true)
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.advanced-settings').attributes('open')).toBeDefined()
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('offers only the three Chinese portfolio rules even when the server returns historical engines', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(
      wrapper.findAll('#codex-engine option').map((option) => [option.attributes('value'), option.text()]),
    ).toEqual([
      ['slot_broker', '独立槽位'],
      ['fixed_rebalance', '固定权重再平衡'],
      ['target_weight', '动态目标权重'],
    ])
    expect(wrapper.get('.configuration-summary').text()).toContain('独立槽位')
    await wrapper.get('#codex-engine').setValue('target_weight')
    expect(wrapper.get('.configuration-summary').text()).toContain('动态目标权重')
  })

  it('retains historical engine semantics and uses a supported default for a new task', async () => {
    const historical = productionRecord('historical', '已有策略')
    history = [{ ...historical, request: { ...historical.request, portfolio_engine: 'broker' } }]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="生产配置概览"]').text()).toContain('共享资金（历史规则）')
    await wrapper.get('.new-task').trigger('click')
    expect((wrapper.get('#codex-engine').element as HTMLSelectElement).value).toBe('slot_broker')
    expect(wrapper.findAll('#codex-engine option')).toHaveLength(3)
    expect(history[0].request.portfolio_engine).toBe('broker')
  })

  it('keeps service readiness and real login requests without exposing the driver brand', async () => {
    authenticated = false
    const normalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (url === '/api/codex/login')
        return {
          ok: true,
          status: 200,
          json: async () => ({ auth_url: 'https://auth.openai.com/authorize?state=test' }),
        } as Response
      return normalFetch(url, options)
    })
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.text()).toContain('策略服务未连接')
    expect(wrapper.get('.submission-hint').text()).toBe('请先连接策略服务。')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeDefined()
    await wrapper
      .findAll('.codex-account button')
      .find((button) => button.text().includes('连接策略服务'))!
      .trigger('click')
    await flushPromises()
    expect(vi.mocked(fetch).mock.calls.some(([url]) => url === '/api/codex/login')).toBe(true)
    expect(wrapper.get('a[href^="https://auth.openai.com/"]').text()).toBe('完成账号登录')
    expect(wrapper.text()).not.toContain('Codex')
  })

  it('preserves real model names in service diagnostics and activity', async () => {
    const normalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (url === '/api/codex/status')
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...ready, error: 'Codex SDK: gpt-6-luna request failed' }),
        } as Response
      return normalFetch(url, options)
    })
    history = [
      {
        ...productionRecord('active', '趋势策略', true),
        current: 'Codex 正在生成策略',
        error: 'Codex CLI temporarily unavailable',
        activities: [
          {
            id: 1,
            iteration: 1,
            kind: 'message',
            at: '2026-10-13T00:00:01Z',
            text: 'Codex 使用 GPT-6 Luna 分析买入信号',
          },
        ],
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('策略服务: gpt-6-luna request failed')
    expect(wrapper.text()).toContain('策略服务正在生成策略')
    expect(wrapper.get('.codex-activity-list').text()).toContain('任务消息')
    expect(wrapper.get('.codex-activity-list').text()).toContain('GPT-6 Luna 分析买入信号')
    expect(wrapper.text()).not.toContain('Codex')
  })

  it('confirms the exact record before deletion and restores focus on cancellation', async () => {
    history = [productionRecord('first', '趋势动量')]
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    const trigger = wrapper.get<HTMLButtonElement>('.workbench-delete')
    await trigger.trigger('click')
    await flushPromises()
    const dialog = document.querySelector('.codex-delete-dialog')!
    expect(dialog.textContent).toContain('趋势动量')
    expect(dialog.textContent).toContain('first')
    expect(dialog.textContent).toContain('已安装策略和导出缓存会保留')
    expect(document.activeElement).toBe(deleteDialogButton('[data-delete-cancel]'))
    expect(document.body.style.overflow).toBe('hidden')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    await flushPromises()
    expect(document.querySelector('.codex-delete-dialog')).toBeNull()
    expect(document.activeElement).toBe(trigger.element)
    expect(document.body.style.overflow).not.toBe('hidden')
    expect(wrapper.get('.codex-detail').text()).toContain('趋势动量')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'DELETE')).toBe(false)
  })

  it('deletes the selected record and selects the next visible result', async () => {
    history = [productionRecord('first', '趋势动量'), productionRecord('second', '低波策略')]
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(wrapper.get('[aria-label="生产任务"]').text()).not.toContain('趋势动量')
    expect(wrapper.get('.codex-detail').text()).toContain('低波策略')
    expect(wrapper.get('.sidebar-section-heading').text()).toContain('1')
    expect(wrapper.get('.codex-delete-feedback').text()).toBe('生产记录已删除。')
    expect(document.querySelector('.codex-delete-dialog')).toBeNull()
    expect(document.activeElement?.textContent).toBe('任务详情')
    expect(vi.mocked(fetch).mock.calls.filter(([, options]) => options?.method === 'DELETE')).toHaveLength(1)
    expect(
      vi
        .mocked(fetch)
        .mock.calls.some(([url, options]) => url === '/api/codex/runs/first' && options?.method === 'DELETE'),
    ).toBe(true)
  })

  it('deletes an unselected record without changing the current result', async () => {
    history = [productionRecord('first', '趋势动量'), productionRecord('second', '低波策略')]
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('[aria-label="删除生产记录：低波策略"]').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(wrapper.get('.codex-detail').text()).toContain('趋势动量')
    expect(wrapper.get('.history-run-select[aria-current]').text()).toContain('趋势动量')
    expect(wrapper.get('[aria-label="生产任务"]').text()).not.toContain('低波策略')
  })

  it('returns to the new strategy form after deleting the last record', async () => {
    history = [productionRecord('only', '趋势动量')]
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(wrapper.find('.codex-detail').exists()).toBe(false)
    expect(wrapper.get('.codex-composer').text()).toContain('新建策略')
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('暂无记录')
  })

  it('continues tracking an independent cache export after deleting its production record', async () => {
    history = [{ ...productionRecord('producer', '趋势动量'), installed_strategy: 'demo' }]
    const originalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (url === '/api/strategy-runs' && options?.method === 'POST')
        return new Response(
          JSON.stringify({
            progress: {
              task_id: 'independent-export',
              running: true,
              status: 'queued',
              total: 1,
              completed: 0,
              results: [],
            },
          }),
        )
      return originalFetch(url, options)
    })
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper
      .findAll('.run-card button')
      .find((button) => button.text() === '回测并导出缓存')!
      .trigger('click')
    await flushPromises()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(wrapper.find('.codex-detail').exists()).toBe(false)
    expect(cacheExportTasks.value.producer?.taskId).toBe('independent-export')
    expect(currentBacktestTask.value?.id).toBe('independent-export')
    expect(currentBacktestTask.value?.status).toBe('running')
  })

  it('disables deletion for running records and respects a server-side running conflict', async () => {
    history = [productionRecord('first', '趋势动量'), productionRecord('active', '运行策略', true)]
    const originalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (options?.method === 'DELETE') {
        history[0] = productionRecord('first', '趋势动量', true)
        return new Response(JSON.stringify({ error: '任务正在运行，请先取消并等待结束' }), { status: 409 })
      }
      return originalFetch(url, options)
    })
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="删除生产记录：运行策略"]').attributes('disabled')).toBeDefined()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(document.querySelector('.codex-delete-dialog')?.textContent).toContain('任务正在运行')
    expect(deleteDialogButton('.is-danger').disabled).toBe(true)
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('趋势动量')
    expect(wrapper.get('.workbench-delete').attributes('disabled')).toBeDefined()
  })

  it.each([401, 500])('keeps the record and confirmation open after a %s deletion failure', async (status) => {
    history = [productionRecord('first', '趋势动量')]
    const originalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (options?.method === 'DELETE') return new Response(JSON.stringify({ error: '删除失败，请重试' }), { status })
      return originalFetch(url, options)
    })
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(document.querySelector('.codex-delete-error')?.textContent).toContain(
      status === 401 ? '访问令牌' : '删除失败',
    )
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('趋势动量')
    expect(deleteDialogButton('.is-danger').disabled).toBe(false)
  })

  it('removes a record that another session already deleted', async () => {
    history = [productionRecord('first', '趋势动量')]
    const originalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (options?.method === 'DELETE') return new Response(JSON.stringify({ error: '任务不存在' }), { status: 404 })
      return originalFetch(url, options)
    })
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(wrapper.get('.codex-delete-feedback').text()).toContain('已不存在')
    expect(wrapper.find('.codex-detail').exists()).toBe(false)
  })

  it('prevents duplicate deletes and prevents an older history response from restoring a deleted record', async () => {
    vi.useFakeTimers()
    history = [productionRecord('first', '趋势动量')]
    const oldHistory = structuredClone(history)
    const originalFetch = vi.mocked(fetch).getMockImplementation()!
    let resolveHistory!: (value: Response) => void
    let resolveDelete!: (value: Response) => void
    let blockHistory = false
    vi.mocked(fetch).mockImplementation((url, options) => {
      if (options?.method === 'DELETE')
        return new Promise((resolve) => {
          resolveDelete = resolve
        })
      if (url === '/api/codex/runs' && blockHistory)
        return new Promise((resolve) => {
          resolveHistory = resolve
        })
      return originalFetch(url, options)
    })
    wrapper = mount(CodexPage, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    blockHistory = true
    vi.advanceTimersByTime(3000)
    await flushPromises()
    await wrapper.get('.workbench-delete').trigger('click')
    deleteDialogButton('.is-danger').click()
    await flushPromises()
    expect(deleteDialogButton('.is-danger').disabled).toBe(true)
    expect(deleteDialogButton('[data-delete-cancel]').disabled).toBe(true)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    expect(document.querySelector('.codex-delete-dialog')).not.toBeNull()
    deleteDialogButton('.is-danger').click()
    expect(vi.mocked(fetch).mock.calls.filter(([, options]) => options?.method === 'DELETE')).toHaveLength(1)
    resolveDelete(new Response(JSON.stringify({ deleted: true, task_id: 'first' })))
    await flushPromises()
    resolveHistory(new Response(JSON.stringify({ runs: oldHistory })))
    await flushPromises()
    expect(wrapper.find('.codex-detail').exists()).toBe(false)
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('暂无记录')
  })

  it('follows cache export progress, shares task details, and permits another export after completion', async () => {
    vi.useFakeTimers()
    history = [
      {
        task_id: 'producer',
        status: 'qualified',
        running: false,
        iteration: 1,
        total: 1,
        current: '',
        results: [],
        elapsed_sec: 2,
        installed_strategy: 'codex_producer',
        request: { requirement: '趋势动量', start_date: '20240101', end_date: '20250101' },
      },
    ]
    let progress = {
      task_id: 'cache-export',
      running: true,
      status: 'queued',
      total: 1,
      completed: 0,
      current: '',
      elapsed_sec: 0,
      results: [] as Array<{ name: string; status: string; duration_sec: number }>,
    }
    const defaultFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (url === '/api/strategy-runs' || url === '/api/strategy-runs/cache-export') {
        return {
          ok: true,
          status: 200,
          json: async () => structuredClone(options?.method === 'POST' ? { progress } : progress),
        } as Response
      }
      return defaultFetch(url, options)
    })
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '回测并导出缓存')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('排队中')
    expect(
      wrapper
        .findAll('button')
        .find((button) => button.text() === '缓存导出中')!
        .attributes('disabled'),
    ).toBeDefined()
    expect(currentBacktestTask.value?.id).toBe('cache-export')
    expect(wrapper.get('[aria-label="缓存导出任务进度"]').attributes('aria-valuenow')).toBeUndefined()
    progress = { ...progress, status: 'running', current: 'codex_producer', elapsed_sec: 12 }
    await vi.advanceTimersByTimeAsync(1000)
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('耗时 12.0 秒')
    expect(wrapper.get('[aria-label="缓存导出任务"]').text()).toContain('正在回测并导出缓存：codex_producer')
    progress = {
      ...progress,
      running: false,
      status: 'completed',
      completed: 1,
      results: [{ name: 'codex_producer', status: 'completed', duration_sec: 30 }],
    }
    await vi.advanceTimersByTimeAsync(1000)
    expect(wrapper.get('[aria-label="缓存导出任务进度"]').attributes('aria-valuenow')).toBe('100')
    expect(wrapper.get('[aria-label="策略执行结果"]').text()).toContain('耗时 30.0 秒')
    expect(currentBacktestTask.value?.status).toBe('completed')
    const retry = wrapper.findAll('button').find((button) => button.text() === '重新导出缓存')!
    expect(retry.attributes('disabled')).toBeUndefined()
    await retry.trigger('click')
    await flushPromises()
    expect(
      vi
        .mocked(fetch)
        .mock.calls.filter(([url, options]) => url === '/api/strategy-runs' && options?.method === 'POST'),
    ).toHaveLength(2)
    expect(
      JSON.parse(
        vi
          .mocked(fetch)
          .mock.calls.find(([url, options]) => url === '/api/strategy-runs' && options?.method === 'POST')![1]!
          .body as string,
      ),
    ).toEqual({ names: ['codex_producer'] })
  })

  it('renders public activity as text and refreshes active runs without reopening the SDK', async () => {
    vi.useFakeTimers()
    const run = {
      task_id: 'task',
      status: 'generating',
      running: true,
      iteration: 1,
      total: 5,
      current: 'Codex 正在生成策略',
      results: [],
      elapsed_sec: 1,
      activity_updated_at: '2026-10-13T00:00:01Z',
      activities: [
        {
          id: 1,
          iteration: 1,
          kind: 'summary',
          text: '<script>alert(1)</script>分析动量与风险',
          at: '2026-10-13T00:00:01Z',
        },
      ],
      request: { requirement: 'strategy', start_date: '20240101', end_date: '20250101' },
    }
    history = [run]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="策略运行记录"]').attributes('open')).toBeUndefined()
    expect(wrapper.get('[aria-label="策略运行记录"]').text()).toContain('过程摘要')
    expect(wrapper.get('.codex-activity-list').text()).toContain('<script>alert(1)</script>分析动量与风险')
    expect(wrapper.find('.codex-activity-list script').exists()).toBe(false)
    history = [
      {
        ...run,
        status: 'backtesting',
        current: '正在执行真实回测',
        activity_updated_at: '2026-10-13T00:00:02Z',
        activities: [
          ...run.activities,
          { id: 2, iteration: 1, kind: 'stage', text: '正在执行真实回测', at: '2026-10-13T00:00:02Z' },
        ],
      },
    ]
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    expect(wrapper.get('.codex-activity-list').text()).toContain('正在执行真实回测')
    expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/codex/status')).toHaveLength(1)
    wrapper.unmount()
    wrapper = undefined
    const requests = vi.mocked(fetch).mock.calls.length
    await vi.advanceTimersByTimeAsync(5000)
    expect(vi.mocked(fetch).mock.calls).toHaveLength(requests)
  })

  it('separates valid runs from repairs and resumes the saved project session', async () => {
    history = [
      {
        task_id: 'task',
        status: 'cancelled',
        running: false,
        iteration: 2,
        total: 5,
        current: '',
        elapsed_sec: 12,
        execution_mode: 'project_agent',
        can_resume: true,
        thread_id: 'persistent-thread',
        valid_iterations: 1,
        repair_count: 1,
        max_repairs: 8,
        runtime: { version: '0.162.1', model: 'gpt-6-luna', model_provider: 'custom', reasoning_effort: 'xhigh' },
        results: [
          { iteration: 1, valid: false, stage: 'validation', error: 'missing panel keys' },
          { iteration: 2, valid: true },
        ],
        request: { requirement: '策略', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('有效回测 1 / 5 · 修复 1 次')
    expect(wrapper.text()).toContain('1 次有效回测 · 1 次修复反馈')
    expect(wrapper.text()).not.toContain('0.162.1')
    expect(wrapper.text()).not.toContain('xhigh')
    expect(wrapper.text()).not.toContain('persistent-thread')
    expect(wrapper.text()).toContain('待修复')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '恢复任务')!
      .trigger('click')
    await flushPromises()
    expect(
      vi
        .mocked(fetch)
        .mock.calls.some(([url, options]) => url === '/api/codex/runs/task/resume' && options?.method === 'POST'),
    ).toBe(true)
  })

  it('distinguishes a measured memory failure from a skipped duplicate without showing invalid metrics', async () => {
    const memoryFailure = {
      valid: false,
      failure_code: 'backtest_memory_limit',
      error: 'long internal diagnostic at strategy.py:signals:138',
      resource_usage: { peak_rss_bytes: 1734 * 1024 ** 2, limit_bytes: 1664 * 1024 ** 2 },
      metrics: { cum_return: 99 },
    }
    history = [
      {
        task_id: 'task',
        status: 'generating',
        running: true,
        iteration: 2,
        total: 5,
        current: 'Codex 正在修复内存占用',
        elapsed_sec: 12,
        results: [
          { ...memoryFailure, iteration: 1 },
          { ...memoryFailure, iteration: 2, retry_skipped: true, previous_failure_iteration: 1 },
        ],
        request: { requirement: '策略', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.result-state').map((item) => item.text())).toEqual(['内存超限', '重复已跳过'])
    expect(wrapper.findAll('.iteration-error').map((item) => item.text())).toEqual([
      '峰值 1734 MiB / 上限 1664 MiB',
      '沿用第 1 轮诊断，本轮未启动回测，等待修改策略。',
    ])
    expect(wrapper.text()).toContain('策略服务正在修复内存占用')
    expect(wrapper.text()).not.toContain('9900.00%')
    expect(wrapper.text()).not.toContain('strategy.py:signals:138')
  })

  it('shows real model names, defaults to GPT-5.6-Sol and preserves an explicit choice when refreshing', async () => {
    vi.useFakeTimers()
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.find('#codex-model option[value=""]').exists()).toBe(false)
    expect(wrapper.get('#codex-model option[value="gpt-5.6-sol"]').text()).toBe('GPT-5.6-Sol（默认）')
    expect(wrapper.get('#codex-model option[value="gpt-6-luna"]').text()).toBe('GPT-6 Luna')
    expect((wrapper.get('#codex-model').element as HTMLSelectElement).value).toBe('gpt-5.6-sol')
    expect(wrapper.text()).toContain('策略服务已连接')
    expect(wrapper.text()).toContain('GPT-6 Luna')
    expect(wrapper.text()).not.toContain('Codex')
    await wrapper.get('#codex-model').setValue('model')
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect((wrapper.get('#codex-model').element as HTMLSelectElement).value).toBe('model')
  })

  it('submits GPT-5.6-Sol explicitly when no model is manually selected', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('趋势策略')
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    const call = vi
      .mocked(fetch)
      .mock.calls.find(([url, options]) => url === '/api/codex/runs' && options?.method === 'POST')
    expect(call).toBeDefined()
    expect(JSON.parse(call![1]!.body as string).model).toBe('gpt-5.6-sol')
  })

  it('disables Astra and prevents a programmatic selection from being submitted', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    expect(wrapper.get('#codex-model option[value="gpt-6-astra"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('#codex-model option[value="gpt-6-astra"]').text()).toBe('GPT-6-Astra（暂不可选）')
    await wrapper.get('#strategy-requirement').setValue('趋势策略')
    await wrapper.get('#codex-model').setValue('gpt-6-astra')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.submission-hint').text()).toContain('Astra 暂不可选')
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('uses the requested default for a new task and when reusing an Astra task without changing history', async () => {
    const original = productionRecord('astra', '历史策略')
    history = [{ ...original, request: { ...original.request, model: 'gpt-6-astra' } }]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.reuse-conditions').trigger('click')
    expect((wrapper.get('#codex-model').element as HTMLSelectElement).value).toBe('gpt-5.6-sol')
    expect(history[0].request.model).toBe('gpt-6-astra')
    await wrapper.get('#codex-model').setValue('model')
    await wrapper.get('.new-task').trigger('click')
    expect((wrapper.get('#codex-model').element as HTMLSelectElement).value).toBe('gpt-5.6-sol')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('requires an available model if the account does not offer the requested default', async () => {
    const normalFetch = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (url === '/api/codex/status')
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...ready, models: ready.models.filter((item) => item.id !== 'gpt-5.6-sol') }),
        } as Response
      return normalFetch(url, options)
    })
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('趋势策略')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.submission-hint').text()).toContain('所选模型当前不可用')
    await wrapper.get('.codex-request').trigger('submit')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
    await wrapper.get('#codex-model').setValue('gpt-6-luna')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeUndefined()
  })

  it('loads the account and submits fixed numeric conditions in decimal units', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('daily momentum')
    await wrapper.get('#codex-model').setValue('model')
    await wrapper.get('.codex-request').trigger('submit')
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
      iterations: 20,
      portfolio_engine: 'slot_broker',
      run_mode: 'curve',
    })
    expect(JSON.parse(call![1]!.body as string)).not.toHaveProperty('conversation_id')
    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('/conversations'))).toBe(false)
    expect(wrapper.find('.codex-request').exists()).toBe(false)
    expect(wrapper.get('.run-card').isVisible()).toBe(true)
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
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('取消任务')
    expect(wrapper.text()).not.toContain('安装到策略库')
    expect(wrapper.find('.codex-primary').exists()).toBe(false)
    await wrapper.get('.new-task').trigger('click')
    expect(wrapper.get('.codex-primary').attributes('disabled')).toBeDefined()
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
    await wrapper.get('.history-run-select').trigger('click')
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
    await wrapper.get('#strategy-requirement').setValue('dynamic allocation')
    await wrapper.get('.codex-request').trigger('submit')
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
    await wrapper.get('.codex-request').trigger('submit')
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
    await wrapper.get('#strategy-requirement').setValue('assessment strategy')
    expect(wrapper.get('#codex-engine option[value="fixed_rebalance"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).not.toContain('累计收益下限')
    await wrapper.get('.codex-request').trigger('submit')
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
    await wrapper.get('#strategy-requirement').setValue('single stock strategy')
    await wrapper.get('.codex-request').trigger('submit')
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
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('安装到策略库')
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('查看运行配置'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('run_mode = assess')
    expect(wrapper.text()).toContain('下载运行配置')
    expect(wrapper.text()).not.toContain('源码')
    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith('/source'))).toBe(false)
  })

  it('keeps the visible configuration and strategy draft when parameter validation fails', async () => {
    vi.mocked(HTMLFormElement.prototype.reportValidity).mockReturnValue(false)
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('生成策略')
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.codex-request').isVisible()).toBe(true)
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe('生成策略')
  })

  it('searches production tasks without discarding the strategy draft', async () => {
    history = [
      {
        task_id: 'legacy',
        status: 'unmet',
        running: false,
        iteration: 2,
        total: 5,
        results: [],
        elapsed_sec: 4,
        current: '',
        request: { requirement: '动量历史任务', start_date: '20240101', end_date: '20250101' },
      },
      {
        task_id: 'low-risk',
        status: 'unmet',
        running: false,
        iteration: 1,
        total: 5,
        results: [],
        elapsed_sec: 4,
        current: '',
        request: { requirement: '低波风险任务', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.new-task').trigger('click')
    await wrapper.get('#strategy-requirement').setValue('尚未发送的策略想法')
    await wrapper.get('[aria-label="搜索生产任务"]').setValue('动量')
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('动量历史任务')
    expect(wrapper.get('[aria-label="生产任务"]').text()).not.toContain('低波风险任务')
    await wrapper.get('[aria-label="搜索生产任务"]').setValue('没有这条研究')
    expect(wrapper.get('[aria-label="生产任务"]').text()).not.toContain('动量历史任务')
    expect(wrapper.get('[aria-label="生产任务"]').find('button').exists()).toBe(false)
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe('尚未发送的策略想法')
    await wrapper.get('[aria-label="搜索生产任务"]').setValue('')
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('低波风险任务')
  })

  it('shows immutable historical conditions and restores them through the new task entry', async () => {
    history = [
      {
        task_id: 'legacy',
        status: 'unmet',
        running: false,
        iteration: 2,
        total: 4,
        results: [],
        elapsed_sec: 4,
        current: '',
        request: {
          requirement: '原始策略',
          start_date: '20230101',
          end_date: '20251231',
          run_mode: 'curve',
          portfolio_engine: 'target_weight',
          target_exposure: 0.6,
          max_positions: 4,
          min_return: 1.2,
          max_drawdown: 0.2,
          iterations: 4,
        },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.find('.codex-request').exists()).toBe(false)
    expect(wrapper.get('[aria-label="生产配置概览"]').text()).toContain('120%')
    expect(wrapper.get('[aria-label="生产配置概览"]').text()).toContain('2023.01.01')
    expect(wrapper.get('[aria-label="生产配置概览"]').text()).toContain('动态目标权重')
    await wrapper.get('.new-task').trigger('click')
    expect((wrapper.get('#codex-engine').element as HTMLSelectElement).value).toBe('target_weight')
    expect((wrapper.get('#codex-exposure').element as HTMLInputElement).value).toBe('60')
    await wrapper.get('#codex-mode').setValue('single')
    expect(wrapper.find('[aria-label="生产配置概览"]').exists()).toBe(false)
    expect(history[0].request.portfolio_engine).toBe('target_weight')
    expect(wrapper.get('.configuration-summary').text()).toContain('单股调试')
    expect(wrapper.get('.codex-request').text()).toContain('调试条件')
    expect((wrapper.get('#codex-mode').element as HTMLSelectElement).value).toBe('single')
  })

  it('shows collapsed fixed conditions in the main workspace with three detail tabs', async () => {
    history = [
      {
        task_id: 'task',
        status: 'unmet',
        running: false,
        iteration: 1,
        total: 5,
        results: [],
        elapsed_sec: 4,
        current: '',
        request: { requirement: '历史策略', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.find('form.codex-request').exists()).toBe(false)
    expect(wrapper.find('.codex-composer').exists()).toBe(false)
    expect(wrapper.get('.run-card').isVisible()).toBe(true)
    expect(wrapper.get('[aria-label="生产配置概览"] > summary').text()).toContain('当前任务条件')
    const brief = wrapper.get<HTMLDetailsElement>('[aria-label="生产配置概览"]')
    expect(brief.attributes('open')).toBeUndefined()
    expect(wrapper.find('.codex-results [aria-label="生产配置概览"]').exists()).toBe(true)
    expect(wrapper.find('.codex-configuration').exists()).toBe(false)
    brief.element.open = true
    await brief.trigger('toggle')
    expect(brief.get('.brief-requirement').text()).toContain('历史策略')
    expect(brief.findAll('input, select, textarea')).toHaveLength(0)
    expect(wrapper.findAll('[role="tab"]').map((tab) => tab.text())).toEqual(['回测与迭代', '生产日志', '运行配置'])
    expect(wrapper.get('[role="tablist"]').attributes('aria-label')).toBe('任务详情')
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.get<HTMLElement>('.codex-activity').element.style.display).toBe('none')
    expect(wrapper.find('.codex-discussion').exists()).toBe(false)
    expect(wrapper.find('.new-discussion').exists()).toBe(false)
    expect(wrapper.find('.configure-button').exists()).toBe(false)
    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('/conversations'))).toBe(false)
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('preserves a new empty task and edited parameters while history continues polling', async () => {
    vi.useFakeTimers()
    history = [
      {
        task_id: 'old',
        status: 'unmet',
        running: false,
        iteration: 1,
        total: 5,
        results: [],
        elapsed_sec: 4,
        current: '',
        request: { requirement: '旧策略', start_date: '20240101', end_date: '20250101' },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    expect(wrapper.find('.run-card').exists()).toBe(true)
    await wrapper.get('.new-task').trigger('click')
    await wrapper.get('#codex-mode').setValue('single')
    await wrapper.get('#codex-single-stock').setValue('600000.SH')
    await wrapper.get('#strategy-requirement').setValue('新策略草稿')
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(wrapper.find('.run-card').exists()).toBe(false)
    expect(wrapper.get('[aria-label="生产任务"]').find('[aria-current]').exists()).toBe(false)
    expect((wrapper.get('#codex-mode').element as HTMLSelectElement).value).toBe('single')
    expect((wrapper.get('#codex-single-stock').element as HTMLInputElement).value).toBe('600000.SH')
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe('新策略草稿')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('summarizes the last valid backtest and never presents invalid metrics as results', async () => {
    history = [
      {
        task_id: 'legacy',
        status: 'unmet',
        running: false,
        iteration: 3,
        total: 3,
        elapsed_sec: 4,
        current: '',
        request: {
          requirement: '策略',
          start_date: '20240101',
          end_date: '20250101',
          min_return: 1,
          max_drawdown: 0.3,
        },
        results: [
          { iteration: 1, valid: true, metrics: { cum_return: 0.5, max_drawdown: 0.4, actual_segment_win_rate: 0.45 } },
          { iteration: 2, valid: true, metrics: { cum_return: 0.8, max_drawdown: 0.2, actual_segment_win_rate: 0.55 } },
          { iteration: 3, valid: false, metrics: { cum_return: 9 }, error: '无效结果' },
        ],
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    const overview = wrapper.get('[aria-label="最近有效回测"]')
    expect(overview.text()).toContain('第 2 轮')
    expect(overview.text()).toContain('80.00%')
    expect(overview.text()).not.toContain('900.00%')
    expect(overview.get('.unmet strong').text()).toBe('80.00%')
    expect(overview.get('.unmet strong').classes()).toContain('market-up')
    expect(overview.get('.unmet .metric-target-state').text()).toBe('未达标')
    expect(overview.get('.met strong').text()).toBe('20.00%')
    expect(overview.get('.met .metric-target-state').text()).toBe('达标')
    expect(wrapper.get('tbody').text()).not.toContain('900.00%')
    expect(wrapper.text()).not.toContain('安装到策略库')
  })

  it('fills a research direction without changing conditions or starting a task', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#codex-engine').setValue('target_weight')
    await wrapper.get('#codex-exposure').setValue('60')
    await wrapper.get('#codex-max-positions').setValue('4')
    await wrapper
      .findAll('.starter-prompts button')
      .find((button) => button.text().includes('趋势动量'))!
      .trigger('click')
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toContain('趋势动量')
    expect((wrapper.get('#codex-exposure').element as HTMLInputElement).value).toBe('60')
    expect((wrapper.get('#codex-max-positions').element as HTMLInputElement).value).toBe('4')
    expect(wrapper.get('.configuration-summary').text()).toContain('60%')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('filters history by status while preserving the current task', async () => {
    history = ['unmet', 'qualified', 'generating'].map((status) => ({
      task_id: status,
      status,
      running: status === 'generating',
      iteration: 1,
      total: 5,
      results: [],
      elapsed_sec: 4,
      current: '',
      request: { requirement: `${status}策略`, start_date: '20240101', end_date: '20250101' },
    }))
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    const filters = wrapper.get('[aria-label="筛选生产任务"]').findAll('button')
    await filters.find((button) => button.text() === '已达标')!.trigger('click')
    expect(wrapper.get('[aria-label="生产任务"]').findAll('.history-run-select')).toHaveLength(1)
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('qualified策略')
    expect(wrapper.get('.codex-detail').text()).toContain('unmet策略')
    await filters.find((button) => button.text().startsWith('进行中'))!.trigger('click')
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('generating策略')
    await wrapper.get('[aria-label="搜索生产任务"]').setValue('没有记录')
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('没有符合条件的任务')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('reuses historical conditions as a live new draft without submitting or changing the old task', async () => {
    history = [
      {
        task_id: 'old',
        status: 'qualified',
        running: false,
        iteration: 1,
        total: 4,
        results: [],
        elapsed_sec: 4,
        current: '',
        request: {
          requirement: '历史策略',
          start_date: '20230101',
          end_date: '20251231',
          run_mode: 'curve',
          portfolio_engine: 'target_weight',
          target_exposure: 0.6,
          max_positions: 4,
          rebalance_frequency: 'month_end',
          min_return: 1.2,
          max_drawdown: 0.2,
          iterations: 4,
        },
      },
    ]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.new-task').trigger('click')
    expect(wrapper.find('.run-card').exists()).toBe(false)
    expect(wrapper.get('form.codex-request').isVisible()).toBe(true)
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe('')
    expect((wrapper.get('#codex-engine').element as HTMLSelectElement).value).toBe('target_weight')
    expect((wrapper.get('#codex-frequency').element as HTMLSelectElement).value).toBe('month_end')
    expect(wrapper.find('[aria-label="生产配置概览"]').exists()).toBe(false)
    expect((wrapper.get('#codex-min-return').element as HTMLInputElement).value).toBe('120')
    await wrapper.get('#codex-exposure').setValue('50')
    expect(wrapper.get('.configuration-summary').text()).toContain('50%')
    expect(history[0].request.target_exposure).toBe(0.6)
    expect(wrapper.get('[aria-label="生产任务"]').text()).toContain('历史策略')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('reveals invalid consolidated settings before reporting validity and never submits them', async () => {
    vi.mocked(HTMLFormElement.prototype.reportValidity).mockReturnValue(false)
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('检查单股信号')
    await wrapper.get('#codex-mode').setValue('single')
    await wrapper.get('#codex-single-stock').setValue('')
    const conditions = wrapper.get<HTMLDetailsElement>('.production-settings')
    conditions.element.open = false
    await conditions.trigger('toggle')
    expect(conditions.attributes('open')).toBeUndefined()
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    expect(conditions.attributes('open')).toBeDefined()
    expect(wrapper.get('#codex-single-stock').isVisible()).toBe(true)
    expect(HTMLFormElement.prototype.reportValidity).toHaveBeenCalledOnce()
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('opens advanced settings when the effective backtest limit is invalid', async () => {
    vi.mocked(HTMLFormElement.prototype.reportValidity).mockReturnValue(false)
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('检查单股信号')
    await wrapper.get('#codex-mode').setValue('single')
    await wrapper.get('.advanced-settings input[type="number"]').setValue('0')
    const conditions = wrapper.get<HTMLDetailsElement>('.production-settings')
    conditions.element.open = false
    await conditions.trigger('toggle')
    expect(wrapper.get('.advanced-settings').attributes('open')).toBeUndefined()
    await wrapper.get('.codex-request').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.advanced-settings').attributes('open')).toBeDefined()
    expect(conditions.attributes('open')).toBeDefined()
    expect(HTMLFormElement.prototype.reportValidity).toHaveBeenCalledOnce()
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  })

  it('copies the selected requirement and fixed conditions into a separate editable task', async () => {
    const record = {
      ...productionRecord('original', '低波动趋势策略'),
      request: {
        requirement: '低波动趋势策略',
        start_date: '20230101',
        end_date: '20251231',
        run_mode: 'curve',
        portfolio_engine: 'target_weight',
        target_exposure: 0.6,
        max_positions: 4,
        rebalance_frequency: 'month_end',
        iterations: 7,
        min_return: 1.2,
        max_drawdown: 0.2,
        min_win_rate: null,
      },
    }
    history = [record]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    await flushPromises()
    await wrapper.get('.reuse-conditions').trigger('click')
    expect(wrapper.find('.run-card').exists()).toBe(false)
    expect((wrapper.get('#strategy-requirement').element as HTMLTextAreaElement).value).toBe(record.request.requirement)
    expect((wrapper.get('#codex-exposure').element as HTMLInputElement).value).toBe('60')
    expect((wrapper.get('#codex-frequency').element as HTMLSelectElement).value).toBe('month_end')
    expect((wrapper.get('#codex-min-return').element as HTMLInputElement).value).toBe('120')
    expect((wrapper.get('#codex-win-rate').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('.production-settings').attributes('open')).toBeDefined()
    const form = wrapper.get<HTMLFormElement>('#codex-production-form')
    expect(wrapper.find('.codex-configuration').exists()).toBe(false)
    expect(form.find('.production-settings').exists()).toBe(true)
    expect(wrapper.get('.production-settings').find('#codex-mode').exists()).toBe(true)
    expect(wrapper.get('.production-settings').find('#codex-engine').exists()).toBe(true)
    expect(wrapper.get('.production-settings').find('.advanced-settings').exists()).toBe(true)
    for (const control of wrapper.findAll('.production-settings input, .production-settings select')) {
      expect(control.element.closest('form')?.id).toBe('codex-production-form')
      expect((control.element as HTMLInputElement | HTMLSelectElement).form?.id).toBe('codex-production-form')
    }
    await wrapper.get('#codex-exposure').setValue('50')
    await wrapper.get('#strategy-requirement').setValue('新策略')
    expect(history[0]).toEqual(record)
    expect(history[0].request.target_exposure).toBe(0.6)
    expect(history[0].request.requirement).toBe('低波动趋势策略')
    expect(vi.mocked(fetch).mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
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
    results: [{ iteration: 1, valid: true, qualified: true, metrics: { cum_return: 1.2, max_drawdown: 0.2 } }],
    elapsed_sec: 1,
    request: { requirement: 'Owned strategy', start_date: '20250102', end_date: '20250331', run_mode: 'curve' },
    ...changes,
  }
}

describe('Native research features in the server workbench', () => {
  it('requests a stock projection while retaining the panel portfolio conditions', async () => {
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('#strategy-requirement').setValue('保留完整股票池并查看单股指标')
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
    await wrapper.get('.history-run-select').trigger('click')
    expect(wrapper.get('.codex-panel-debug').text()).toContain('300001.SZ')
    expect(wrapper.get('.codex-panel-debug').text()).toContain('完整股票池')
    expect(wrapper.get('.codex-panel-debug table').text()).toContain('rank')
  })

  it('saves a personal artifact without treating it as a trusted library name', async () => {
    history = [researchRun()]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ strategy: { strategy_id: 'strategy-owned', revision: 'revision-one' } }),
    } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.classes().includes('install-command'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('已保存到个人策略库：strategy-owned')
    expect(wrapper.text()).not.toContain('回测并导出缓存')
    expect(wrapper.find('a[href="/strategies/strategy-owned"]').exists()).toBe(false)
  })

  it('restores an automatic save and replays only its opaque personal reference', async () => {
    history = [researchRun({ saved_strategy: 'strategy-owned', save_status: 'saved', valid_backtests_only: false })]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    expect(wrapper.findAll('button').some((button) => button.text().trim() === '保存策略')).toBe(false)
    expect(wrapper.findAll('.run-stages .done')).toHaveLength(4)
    expect(wrapper.get('.run-stages').text()).toContain('保存个人策略')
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
    await wrapper.get('.history-run-select').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ strategy: { name: 'legacy-owned' } }),
    } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.classes().includes('install-command'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.find('a[href="/strategies/legacy-owned"]').exists()).toBe(true)
  })

  it('shows a save failure and does not fabricate a saved reference', async () => {
    history = [researchRun()]
    wrapper = mount(CodexPage)
    await flushPromises()
    await wrapper.get('.history-run-select').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ strategy: {} }) } as Response)
    await wrapper
      .findAll('button')
      .find((button) => button.classes().includes('install-command'))!
      .trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('保存响应无效')
    expect(wrapper.text()).not.toContain('已保存到个人策略库')
  })

  it('ignores a delayed response from the previous access identity', async () => {
    trackProduction(
      researchRun({
        task_id: 'old-private',
        running: true,
        request: { requirement: 'Old private task', start_date: '20250102', end_date: '20250331' },
      }) as any,
    )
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
    vi.mocked(fetch).mockImplementation((url, init) =>
      String(url).endsWith('/runs') &&
      (init?.headers as Record<string, string>)?.Authorization !== `Bearer ${'b'.repeat(32)}`
        ? pending
        : fallback(url, init),
    )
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
    expect(workspaceTasks.value.some((item) => item.id === 'old-private')).toBe(false)
    expect(wrapper.findAll('.history-run-select')).toHaveLength(0)
  })
})

describe('Research follow-up across server workbench views', () => {
  it.each([false, true])(
    'preserves fixed conditions when continuing or steering a native session (running=%s)',
    async (running) => {
      const original = researchRun({
        status: running ? 'generating' : 'unmet',
        running,
        can_continue: !running,
        can_steer: running,
      })
      history = [original]
      wrapper = mount(CodexPage)
      await flushPromises()
      await wrapper.get('.history-run-select').trigger('click')
      await wrapper.get('#codex-follow-up').setValue('保留条件并核对量能过滤')
      const next = researchRun({ task_id: 'continued', status: 'generating', running: true, can_steer: true })
      const fallback = vi.mocked(fetch).getMockImplementation()!
      vi.mocked(fetch).mockImplementation(async (url, init) => {
        if (init?.method === 'POST') {
          if (!running) history = [next, original]
          return { ok: true, status: 202, json: async () => (running ? { accepted: true } : { run: next }) } as Response
        }
        return fallback(url, init)
      })
      await wrapper.get('.codex-follow-up').trigger('submit')
      await flushPromises()
      const call = vi
        .mocked(fetch)
        .mock.calls.find(
          ([url, init]) =>
            url === `/api/codex/runs/owned-task/${running ? 'message' : 'continue'}` && init?.method === 'POST',
        )!
      expect(JSON.parse(String(call[1]?.body))).toEqual({ message: '保留条件并核对量能过滤' })
      expect((wrapper.get('#codex-follow-up').element as HTMLTextAreaElement).value).toBe('')
      expect(original.request.start_date).toBe('20250102')
      expect(original.request.end_date).toBe('20250331')
      expect(wrapper.text()).toContain(running ? '补充要求已提交' : '已继续研究')
    },
  )
})
