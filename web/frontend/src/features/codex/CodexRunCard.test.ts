import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import CodexRunCard from './CodexRunCard.vue'
import type { Result, Run } from './codexTypes'
import capabilityFixture from './codexCapabilities.fixture.json'
import { policyForRequest, type Capabilities } from './codexPolicies'

function result(iteration: number, overrides: Partial<Result> = {}): Result {
  return {
    iteration,
    valid: true,
    qualified: false,
    metrics: { cum_return: 0.8, max_drawdown: -0.32, actual_segment_win_rate: 0.55 },
    ...overrides,
  }
}
function run(overrides: Partial<Run> = {}): Run {
  return {
    task_id: 'production',
    status: 'unmet',
    running: false,
    iteration: 1,
    total: 5,
    current: '',
    elapsed_sec: 4,
    results: [result(1)],
    request: {
      requirement: '趋势策略',
      start_date: '20240101',
      end_date: '20251231',
      run_mode: 'curve',
      portfolio_engine: 'slot_broker',
      min_return: 1,
      max_drawdown: 0.3,
      min_win_rate: 0.6,
    },
    ...overrides,
  }
}
let wrapper: ReturnType<typeof mount<typeof CodexRunCard>> | undefined
function render(task = run(), overrides = {}) {
  wrapper = mount(CodexRunCard, {
    attachTo: document.body,
    props: {
      run: task,
      inputPolicy: policyForRequest(task.request, capabilityFixture.extended as Capabilities),
      busy: false,
      active: false,
      config: '',
      showConfig: false,
      modeLabel: '组合回测',
      engineLabel: '独立槽位',
      ...overrides,
    },
  })
  return wrapper
}
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

describe('strategy production results', () => {
  it.each(['fixed_rebalance', 'preset_a'])('uses configured-weight stages and metrics for %s', (engine) => {
    const task = run()
    task.request = { ...task.request, portfolio_engine: engine, target_weights: { '300001.SZ': 1 } }
    const view = render(task)
    expect(view.text()).toContain('读取配置')
    expect(view.text()).not.toContain('策略生成')
    expect(view.find('[data-metric="actual_segment_win_rate"]').exists()).toBe(false)
    expect(view.findAll('th').map((node) => node.text())).toEqual(['轮次', '回测', '累计收益', '最大回撤'])
  })

  it.each(['target_weight', 'preset_b'])('keeps strategy generation and win rate for %s', (engine) => {
    const task = run()
    task.request = { ...task.request, portfolio_engine: engine, target_exposure: 0.6, max_positions: 4 }
    const view = render(task)
    expect(view.text()).toContain('策略生成')
    expect(view.find('[data-metric="actual_segment_win_rate"]').exists()).toBe(true)
    expect(view.findAll('th').at(-1)?.text()).toBe('实际胜率')
  })

  it('uses saved weight fields for a retired preset without capabilities', () => {
    const task = run()
    task.request = { ...task.request, portfolio_engine: 'retired', target_weights: { '300001.SZ': 1 } }
    const view = render(task)
    expect(view.text()).toContain('读取配置')
    expect(view.find('[data-metric="actual_segment_win_rate"]').exists()).toBe(false)
  })

  it('shows target gaps in percentage points and compares the magnitude of drawdown', () => {
    const view = render()
    expect(view.get('[data-metric="cum_return"]').text()).toContain('还差 20.00 个百分点')
    expect(view.get('[data-metric="max_drawdown"]').text()).toContain('超出 2.00 个百分点')
    expect(view.get('[data-metric="max_drawdown"]').classes()).toContain('unmet')
    expect(view.get('[data-metric="actual_segment_win_rate"]').text()).toContain('还差 5.00 个百分点')
    expect(view.get('.target-feedback').text()).toContain('3 项待达成')
  })

  it('marks equality as meeting a goal and does not invent an unset goal', () => {
    const task = run()
    task.results = [result(1, { metrics: { cum_return: 1, max_drawdown: -0.3, actual_segment_win_rate: 0.6 } })]
    task.request.min_win_rate = null
    const view = render(task)
    expect(view.get('[data-metric="max_drawdown"]').classes()).toContain('met')
    expect(view.get('[data-metric="actual_segment_win_rate"]').text()).toContain('不参与目标判定')
    expect(view.get('[data-metric="actual_segment_win_rate"]').classes()).not.toContain('met')
    expect(view.get('.target-feedback').text()).toBe('回测有效，全部已设置目标达成。')
  })

  it('treats missing or nonfinite metrics as missing and never marks all targets as achieved', () => {
    const view = render(
      run({ results: [result(1, { metrics: { cum_return: Number.NaN, max_drawdown: Number.POSITIVE_INFINITY } })] }),
    )
    expect(view.findAll('.result-metrics strong').map((node) => node.text())).toEqual(['—', '—', '—'])
    expect(view.findAll('.metric-gap').map((node) => node.text())).toEqual(['缺少指标', '缺少指标', '缺少指标'])
    expect(view.get('.target-feedback').text()).toContain('3 项待达成')
    expect(view.get('.target-feedback').classes()).not.toContain('all-met')
  })

  it('never shows invalid performance or qualification even when success flags are contradictory', () => {
    const view = render(
      run({
        status: 'qualified',
        results: [
          result(1, {
            valid: false,
            qualified: true,
            validated: true,
            stage: 'validation',
            error: '信号归属不正确',
            metrics: { cum_return: 99, max_drawdown: 0, actual_segment_win_rate: 1 },
          }),
        ],
      }),
    )
    expect(view.get('.result-invalid').text()).toContain('绩效不参与目标判定')
    expect(view.find('.result-overview').exists()).toBe(false)
    expect(view.get('.result-state').text()).toBe('待修复')
    expect(view.get('.result-state').classes()).not.toContain('passed')
    expect(view.get('.run-status').text()).toBe('回测无效')
    expect(view.classes()).not.toContain('is-successful')
    expect(view.text()).not.toContain('9900.00%')
    expect(view.find('.install-command').exists()).toBe(false)
    expect(view.get('progress').attributes('value')).toBe('0')
  })

  it('starts at the latest valid result and sorts a copy without altering API data', () => {
    const task = run({ results: [result(3, { valid: false, error: '需修复' }), result(2), result(1)] })
    const view = render(task)
    expect(view.get('.result-caption').text()).toContain('第 2 轮')
    expect(view.findAll('.iteration-number button').map((node) => node.text())).toEqual([
      '第 1 轮',
      '第 2 轮',
      '第 3 轮',
    ])
    expect(task.results.map((item) => item.iteration)).toEqual([3, 2, 1])
    expect(view.get('progress').attributes('value')).toBe('2')
  })

  it('allows invalid history inspection and a return to the latest valid backtest', async () => {
    const view = render(run({ results: [result(1), result(2, { valid: false, error: '不能使用未来数据' })] }))
    await view.get('[aria-label="查看第 2 轮回测"]').trigger('click')
    expect(view.get('.result-invalid').text()).toContain('不能使用未来数据')
    expect(view.find('.result-overview').exists()).toBe(false)
    await view.get('.result-invalid button').trigger('click')
    expect(view.get('.result-caption').text()).toContain('第 1 轮')
    expect(view.get('.result-overview').attributes('aria-label')).toBe('最近有效回测')
  })

  it('retains the selected historical iteration during polling and resets on task switch', async () => {
    const task = run({ results: [result(1), result(2)] })
    const view = render(task)
    await view.get('[aria-label="查看第 1 轮回测"]').trigger('click')
    await view.setProps({ run: { ...task, results: [...task.results, result(3)] } })
    expect(view.get('.result-caption').text()).toContain('第 1 轮')
    await view.setProps({ run: run({ task_id: 'other', results: [result(4)] }) })
    expect(view.get('.result-caption').text()).toContain('第 4 轮')
  })

  it('requires returning to the qualified final iteration before offering installation', async () => {
    const view = render(run({ status: 'qualified', results: [result(1), result(2, { qualified: true })] }))
    expect(view.find('.install-command').exists()).toBe(true)
    await view.get('[aria-label="查看第 1 轮回测"]').trigger('click')
    expect(view.find('.install-command').exists()).toBe(false)
    const restore = view.findAll('.codex-toolbar button').find((button) => button.text() === '查看达标轮次')!
    await restore.trigger('click')
    expect(view.get('.result-caption').text()).toContain('第 2 轮')
    await view.get('.install-command').trigger('click')
    expect(view.emitted('install')).toHaveLength(1)
  })

  it('keeps an unqualified final source from installation even if an earlier iteration qualified', () => {
    const view = render(run({ status: 'qualified', results: [result(1, { qualified: true }), result(2)] }))
    expect(view.find('.install-command').exists()).toBe(false)
  })

  it('shows only win rate for assessment and disables library installation', () => {
    const task = run({ status: 'qualified', results: [result(1, { qualified: true })] })
    task.request.run_mode = 'assess'
    const view = render(task)
    expect(view.findAll('[data-metric]').map((metric) => metric.attributes('data-metric'))).toEqual([
      'actual_segment_win_rate',
    ])
    expect(view.findAll('th').map((node) => node.text())).toEqual(['轮次', '回测', '实际胜率'])
    expect(view.findAll('.run-stages > div')).toHaveLength(3)
    expect(view.find('.install-command').exists()).toBe(false)
  })

  it('shows signal validation for single stock without portfolio targets or installation', () => {
    const task = run({ status: 'validated', results: [result(1, { qualified: true, validated: true })] })
    task.request.run_mode = 'single'
    const view = render(task)
    expect(view.get('.result-single').text()).toContain('单股验证通过')
    expect(view.findAll('[data-metric]')).toHaveLength(0)
    expect(view.findAll('th').map((node) => node.text())).toEqual(['轮次', '回测'])
    expect(view.find('.install-command').exists()).toBe(false)
  })

  it('omits win rate for fixed weight portfolios', () => {
    const task = run()
    task.request.portfolio_engine = 'fixed_rebalance'
    const view = render(task)
    expect(view.findAll('[data-metric]').map((metric) => metric.attributes('data-metric'))).toEqual([
      'cum_return',
      'max_drawdown',
    ])
    expect(view.findAll('th').map((node) => node.text())).toEqual(['轮次', '回测', '累计收益', '最大回撤'])
    expect(view.get('.run-stages').text()).toContain('读取配置')
  })

  it('supports keyboard tabs with correct focus, selection, and configuration loading', async () => {
    const view = render()
    const tabs = view.findAll<HTMLButtonElement>('[role="tab"]')
    await tabs[0]!.trigger('keydown', { key: 'ArrowRight' })
    expect(tabs[1]!.attributes('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(tabs[1]!.element)
    expect(view.get('.result-overview').isVisible()).toBe(false)
    await tabs[1]!.trigger('keydown', { key: 'End' })
    expect(tabs[2]!.attributes('aria-selected')).toBe('true')
    expect(tabs[2]!.attributes('tabindex')).toBe('0')
    expect(view.emitted('config')).toHaveLength(1)
    await tabs[2]!.trigger('keydown', { key: 'Home' })
    expect(tabs[0]!.attributes('aria-selected')).toBe('true')
    await tabs[0]!.trigger('keydown', { key: 'ArrowLeft' })
    expect(document.activeElement).toBe(tabs[2]!.element)
  })

  it('does not request configuration while running and keeps cancellation available across tabs', async () => {
    const view = render(run({ running: true, status: 'backtesting' }))
    await view.findAll('[role="tab"]')[2]!.trigger('click')
    expect(view.emitted('config')).toBeUndefined()
    expect(view.get('.technical-details > button').attributes('disabled')).toBeDefined()
    expect(view.get('.technical-details').text()).toContain('任务结束后可查看')
    await view.get('.codex-toolbar button').trigger('click')
    expect(view.emitted('cancel')).toHaveLength(1)
  })

  it('offers only configuration downloads and escapes configuration text', async () => {
    const view = render(run(), { config: '[run]\nlabel = <script>alert(1)</script>', showConfig: true })
    await flushPromises()
    await view.findAll('[role="tab"]')[2]!.trigger('click')
    expect(view.get('.codex-config pre').text()).toBe('[run]\nlabel = <script>alert(1)</script>')
    expect(view.find('.codex-config script').exists()).toBe(false)
    expect(view.text()).not.toContain('源码')
    expect(view.findAll('.codex-config button')).toHaveLength(1)
    await view.get('.codex-config button').trigger('click')
    expect(view.emitted('downloadConfig')).toHaveLength(1)
  })
})
