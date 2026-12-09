import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { BacktestRunResponse, LibraryCatalogResponse } from '../../types/library'
import StrategyLibraryPage from './StrategyLibraryPage.vue'

const libraryApi = vi.hoisted(() => ({
  fetchLibraryCatalog: vi.fn(),
  fetchLibraryNetValue: vi.fn().mockResolvedValue({ dates: [], net_value: [] }),
  fetchLibraryDetail: vi.fn().mockResolvedValue({}),
  fetchLibraryMetrics: vi.fn().mockResolvedValue({}),
  fetchLibraryHoldingsSummary: vi
    .fn()
    .mockResolvedValue({ dates: [], summary_by_date: {}, latest_date: '', latest_holdings_preview: [], summary: {} }),
  fetchLibraryTradeSummary: vi
    .fn()
    .mockResolvedValue({ latest_signals: { buy: { date: '', items: [] }, sell: { date: '', items: [] } } }),
  libraryExportUrl: vi.fn((format: string) => `/api/strategies/export?format=${format}`),
}))

const backtestApi = vi.hoisted(() => ({
  fetchBacktestStatus: vi.fn(),
  loadTrackedStrategyRunId: vi.fn(() => window.sessionStorage.getItem('jshs.strategyRunTaskId') || ''),
  startBacktestRun: vi.fn(),
  storeTrackedStrategyRunId: vi.fn((taskId: string) => {
    if (taskId) window.sessionStorage.setItem('jshs.strategyRunTaskId', taskId)
    else window.sessionStorage.removeItem('jshs.strategyRunTaskId')
  }),
}))

vi.mock('../../api/strategies', () => libraryApi)
vi.mock('../../api/backtest', () => backtestApi)

const catalog: LibraryCatalogResponse = {
  overview: {
    total: 3,
    cached: 2,
    completed: 2,
    waiting: 1,
    positive: 2,
    completion_rate: 2 / 3,
    avg_return: 0.1,
    latest_timestamp: '2025-07-01',
    best: { name: 'beta', title: 'Beta 反转', cum_return: 0.25 },
  },
  filters: {
    families: [
      { label: '全部来源', value: 'all', count: 3 },
      { label: '动量', value: 'momentum', count: 2 },
      { label: '反转', value: 'reversal', count: 1 },
    ],
    statuses: [
      { label: '全部状态', value: 'all', count: 3 },
      { label: '已完成', value: 'completed', count: 2 },
      { label: '待回测', value: 'waiting', count: 1 },
    ],
  },
  items: [
    {
      name: 'alpha',
      title: 'Alpha 动量',
      summary: '稳健趋势策略',
      family: 'momentum',
      family_label: '动量',
      status: 'completed',
      status_label: '已完成',
      start_time: '20240101',
      end_time: '20241231',
      cum_return: 0.1,
      max_drawdown: -0.15,
      win_rate: 0.6,
      trade_count: 10,
      timestamp: '2025-06-30',
    },
    {
      name: 'beta',
      title: 'Beta 反转',
      summary: '超跌反转策略',
      family: 'reversal',
      family_label: '反转',
      status: 'waiting',
      status_label: '待回测',
      cum_return: 0.25,
      max_drawdown: -0.25,
      win_rate: 0.4,
      trade_count: 30,
      timestamp: '2025-07-01',
    },
    {
      name: 'gamma',
      title: 'Gamma 质量',
      summary: '质量动量策略',
      family: 'momentum',
      family_label: '动量',
      status: 'completed',
      status_label: '已完成',
      cum_return: -0.05,
      max_drawdown: -0.05,
      win_rate: 0.8,
      trade_count: 20,
      timestamp: '2025-06-01',
    },
  ],
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise
    reject = rejectPromise
  })
  return { promise, resolve, reject }
}

function mountPage() {
  return mount(StrategyLibraryPage, {
    attachTo: document.body,
    global: {
      stubs: { teleport: true },
    },
  })
}

function strategyTitles(wrapper: ReturnType<typeof mountPage>): string[] {
  const entries = wrapper.findAll('.index-entry-toggle')
  return entries.length
    ? entries.map((button) => button.text())
    : wrapper.findAll('.record-title-line > a').map((link) => link.text())
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/')
  window.sessionStorage.clear()
  document.body.innerHTML = ''
  libraryApi.fetchLibraryCatalog.mockResolvedValue(catalog)
  backtestApi.fetchBacktestStatus.mockResolvedValue({ running: false })
  backtestApi.startBacktestRun.mockResolvedValue({ ok: true, status: 202, data: null })
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('StrategyLibraryPage catalog workflow', () => {
  it('keeps saved filters beside search and restores them without leaving the catalog', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const toolbar = wrapper.get('.catalog-workspace-toolbar')
    expect(toolbar.find('input[type="search"]').exists()).toBe(true)
    expect(toolbar.find('[aria-label="策略排序"]').exists()).toBe(true)
    await wrapper.get('input[type="search"]').setValue('alpha')
    await toolbar.get('.saved-research-toggle').trigger('click')
    await toolbar.get('.saved-research input').setValue('动量观察')
    await toolbar.get('.saved-research form').trigger('submit')
    await wrapper.get('input[type="search"]').setValue('gamma')
    await toolbar.get('.saved-research li button').trigger('click')
    expect(strategyTitles(wrapper)).toEqual(['Alpha 动量'])
    expect(toolbar.find('.saved-research-content').exists()).toBe(false)
    expect(document.activeElement).toBe(toolbar.get('.saved-research-toggle').element)
    wrapper.unmount()
  })

  it('remembers sidebar width and visibility while preserving the selected strategy when collapsed', async () => {
    let wrapper = mountPage()
    await flushPromises()
    await wrapper.get('[aria-label="预览 Alpha 动量"]').trigger('click')
    const separator = wrapper.get('[role="separator"]')
    await separator.trigger('keydown', { key: 'ArrowLeft' })
    expect(separator.attributes('aria-valuenow')).toBe('360')
    await wrapper.get('[aria-label="收起预览侧栏"]').trigger('click')
    expect(wrapper.find('.repository-research-aside').exists()).toBe(false)
    expect(wrapper.get('.repository-index-entry.is-expanded').text()).toContain('Alpha 动量')
    expect(document.activeElement).toBe(wrapper.get('.catalog-preview-toggle').element)
    await wrapper.get('.catalog-preview-toggle').trigger('click')
    expect(wrapper.get('.featured-carousel-title').text()).toContain('Alpha 动量')
    expect(wrapper.get('[role="separator"]').attributes('aria-valuenow')).toBe('360')
    await wrapper.get('.catalog-preview-toggle').trigger('click')
    wrapper.unmount()
    wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find('.repository-research-aside').exists()).toBe(false)
    await wrapper.get('[aria-label="预览 Alpha 动量"]').trigger('click')
    expect(wrapper.get('[role="separator"]').attributes('aria-valuenow')).toBe('360')
    wrapper.unmount()
  })

  it('bounds pointer resizing and releases drag listeners when the sidebar is hidden', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const separator = wrapper.get('[role="separator"]')
    await separator.trigger('pointerdown', { button: 0, pointerId: 4, clientX: 900 })
    window.dispatchEvent(new PointerEvent('pointermove', { pointerId: 4, clientX: 500 }))
    await wrapper.vm.$nextTick()
    expect(separator.attributes('aria-valuenow')).toBe('440')
    await separator.trigger('keydown', { key: 'Home' })
    expect(separator.attributes('aria-valuenow')).toBe('280')
    await wrapper.get('.catalog-preview-toggle').trigger('click')
    expect(document.body.style.cursor).toBe('')
    expect(document.body.style.userSelect).toBe('')
    window.dispatchEvent(new PointerEvent('pointermove', { pointerId: 4, clientX: 600 }))
    await wrapper.get('.catalog-preview-toggle').trigger('click')
    expect(wrapper.get('[role="separator"]').attributes('aria-valuenow')).toBe('280')
    wrapper.unmount()
  })

  it('shows restored filters while collapsed and removes one without clearing the others', async () => {
    window.history.replaceState({}, '', '/strategies?q=动量&family=momentum&status=completed')
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('#repository-more-filters').isVisible()).toBe(false)
    expect(wrapper.get('[aria-label="当前筛选条件"]').text()).toContain('来源：动量')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量', 'Alpha 动量'])
    await wrapper.get('button[aria-label="移除搜索：动量"]').trigger('click')
    expect(window.location.search).not.toContain('q=')
    expect(window.location.search).toContain('family=momentum')
    expect(window.location.search).toContain('status=completed')
    expect(wrapper.get('[aria-label="当前筛选条件"]').findAll('button')).toHaveLength(3)

    await wrapper.get('.catalog-filter-toggle').trigger('click')
    expect(wrapper.get('select[aria-label="结果状态"]').isVisible()).toBe(true)
    await wrapper.get('.catalog-filter-toggle').trigger('click')
    expect(wrapper.get('[aria-label="当前筛选条件"]').isVisible()).toBe(true)
    await wrapper.get('.catalog-active-filters .repository-reset').trigger('click')
    expect(wrapper.find('[aria-label="当前筛选条件"]').exists()).toBe(false)
    expect(strategyTitles(wrapper)).toHaveLength(3)
    wrapper.unmount()
  })

  it('hides compare controls by default and supports compare selection when explicitly enabled', async () => {
    const defaultWrapper = mountPage()
    await flushPromises()
    expect(defaultWrapper.find('.repository-research-aside').exists()).toBe(true)
    expect(defaultWrapper.get('.repository-catalog-layout').classes()).not.toContain('is-focused')
    expect(libraryApi.fetchLibraryNetValue).not.toHaveBeenCalled()
    expect(defaultWrapper.find('input[aria-label="加入对比 Alpha 动量"]').exists()).toBe(false)
    expect(defaultWrapper.find('.compare-toolbar').exists()).toBe(false)
    expect(defaultWrapper.find('.catalog-run-all').exists()).toBe(true)
    defaultWrapper.unmount()

    const compareWrapper = mount(StrategyLibraryPage, {
      attachTo: document.body,
      props: { showCompare: true },
      global: { stubs: { teleport: true } },
    })
    await flushPromises()
    await compareWrapper.get('input[aria-label="加入对比 Alpha 动量"]').setValue(true)
    expect(compareWrapper.get('.compare-toolbar').text()).not.toContain('回测全部')
    expect(compareWrapper.get('.compare-toolbar').text()).not.toContain('回测空闲')
    expect(compareWrapper.get('.compare-toolbar .primary-btn').attributes('disabled')).toBeDefined()
    await compareWrapper.get('input[aria-label="加入对比 Gamma 质量"]').setValue(true)
    expect(compareWrapper.get('.compare-toolbar .primary-btn').attributes('disabled')).toBeUndefined()
    expect(compareWrapper.find('.catalog-run-all').exists()).toBe(true)
    compareWrapper.unmount()
  })

  it('keeps canonical catalog filters and table sorting when opening a strategy', async () => {
    window.history.replaceState({}, '', '/strategies?q=Alpha')
    const wrapper = mountPage()
    await flushPromises()

    await wrapper
      .findAll('button')
      .find((button) => button.text() === '指标表')!
      .trigger('click')
    const sortButton = wrapper.findAll('.strategy-table-head button').find((button) => button.text() === '累计收益')!
    await sortButton.trigger('click')
    expect(window.location.search).toContain('sort=return_desc')
    expect(sortButton.element.parentElement?.getAttribute('aria-sort')).toBe('descending')
    const href = new URL(wrapper.get('.record-title-line > a').attributes('href')!, window.location.origin)
    expect(href.searchParams.get('returnTo')).toBe('/strategies?q=Alpha&view=table&sort=return_desc')

    await wrapper.get('[aria-label="紧凑视图"]').trigger('click')
    expect(wrapper.get('.strategy-index').classes()).toContain('is-compact')
    expect(wrapper.get('[aria-label="紧凑视图"]').attributes('aria-pressed')).toBe('true')
    expect(strategyTitles(wrapper)).toEqual(['Alpha 动量'])
    wrapper.unmount()
  })

  it('keeps the loading state observable, then renders the risk-adjusted catalog', async () => {
    const request = deferred<LibraryCatalogResponse>()
    libraryApi.fetchLibraryCatalog.mockReturnValueOnce(request.promise)
    const wrapper = mountPage()

    expect(wrapper.find('[aria-label="正在加载策略"]').exists()).toBe(true)
    expect(wrapper.get('.catalog-run-all').attributes('disabled')).toBeDefined()

    request.resolve(catalog)
    await flushPromises()

    expect(wrapper.text()).toContain('3 个策略')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量', 'Alpha 动量', 'Beta 反转'])
    wrapper.unmount()
  })

  it('supports search, family/status filters, sorting, and filter reset', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('input[type="search"]').setValue('gamma')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量'])
    expect(window.location.search).toContain('q=gamma')

    await wrapper.get('.catalog-filter-toggle').trigger('click')
    await wrapper.get('select[aria-label="策略来源"]').setValue('reversal')
    expect(wrapper.text()).toContain('没有匹配的策略')

    await wrapper
      .findAll('button')
      .find((button) => button.text() === '清除筛选')!
      .trigger('click')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量', 'Alpha 动量', 'Beta 反转'])

    await wrapper.get('select[aria-label="结果状态"]').setValue('completed')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量', 'Alpha 动量'])

    await wrapper.get('select[aria-label="策略排序"]').setValue('drawdown_asc')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量', 'Alpha 动量'])
    expect(window.location.search).toContain('sort=drawdown_asc')
    wrapper.unmount()
  })

  it('recovers from a catalog request failure through the visible retry command', async () => {
    libraryApi.fetchLibraryCatalog.mockRejectedValueOnce(new Error('目录服务不可用')).mockResolvedValueOnce(catalog)
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('目录服务不可用')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '重新加载')!
      .trigger('click')
    await flushPromises()

    expect(strategyTitles(wrapper)).toHaveLength(3)
    expect(libraryApi.fetchLibraryCatalog).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('disables every run command while a server-side task is active', async () => {
    window.sessionStorage.setItem('jshs.strategyRunTaskId', 'task-active')
    backtestApi.fetchBacktestStatus.mockResolvedValue({
      running: true,
      task_id: 'task-active',
      total: 3,
      completed: 1,
      current: 'alpha',
      elapsed_sec: 5,
    })
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('.catalog-run-all').text()).toContain('回测运行中')
    expect(wrapper.get('.catalog-run-all').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('33')
    expect(wrapper.findAll('.library-run-button').every((button) => button.attributes('disabled') !== undefined)).toBe(
      true,
    )
    expect(wrapper.text()).toContain('1/3 · Alpha 动量 · 5 秒')
    wrapper.unmount()
  })

  it('submits the selected strategy and refreshes the catalog after success', async () => {
    const submitRequest = deferred<{ ok: boolean; status: number; data: BacktestRunResponse | null }>()
    backtestApi.startBacktestRun.mockReturnValueOnce(submitRequest.promise)
    backtestApi.fetchBacktestStatus.mockResolvedValueOnce({
      running: false,
      task_id: 'task-alpha',
      total: 1,
      completed: 1,
      results: [{ name: 'alpha', status: 'completed' }],
    })
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('button[aria-label="回测 Alpha 动量"]').trigger('click')
    expect(wrapper.get('[role="dialog"]').text()).toContain('Alpha 动量')
    expect((wrapper.findAll('input[type="date"]')[0].element as HTMLInputElement).value).toBe('2024-01-01')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '开始回测')!
      .trigger('click')

    expect(
      wrapper
        .findAll('button')
        .find((button) => button.text() === '提交中...')
        ?.attributes('disabled'),
    ).toBeDefined()
    submitRequest.resolve({
      ok: true,
      status: 202,
      data: { progress: { running: true, task_id: 'task-alpha', total: 1, completed: 0, current: 'alpha' } },
    })
    await flushPromises()

    expect(backtestApi.startBacktestRun).toHaveBeenCalledWith({
      names: ['alpha'],
      date_overrides: {
        alpha: { start_time: '20240101', end_time: '20241231' },
      },
    })
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.get('.catalog-run-status').text()).toContain('回测完成，结果已更新。')
    expect(libraryApi.fetchLibraryCatalog).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('uses the configured window when the previous cache was an ad-hoc run', async () => {
    const original = { ...catalog.items[0] }
    Object.assign(catalog.items[0], {
      cache_date_source: 'override',
      cache_actual_start_time: '20240101',
      cache_actual_end_time: '20240630',
    })

    try {
      const wrapper = mountPage()
      await flushPromises()

      await wrapper.get('button[aria-label="回测 Alpha 动量"]').trigger('click')
      const dateInputs = wrapper.findAll('input[type="date"]')
      expect((dateInputs[0].element as HTMLInputElement).value).toBe('2024-01-01')
      expect((dateInputs[1].element as HTMLInputElement).value).toBe('2024-12-31')

      await wrapper
        .findAll('button')
        .find((button) => button.text() === '开始回测')!
        .trigger('click')
      await flushPromises()

      expect(backtestApi.startBacktestRun).toHaveBeenCalledWith({
        names: ['alpha'],
        date_overrides: {
          alpha: { start_time: '20240101', end_time: '20241231' },
        },
      })
      wrapper.unmount()
    } finally {
      Object.assign(catalog.items[0], original)
    }
  })

  it('keeps the dialog actionable after a failed submission and accepts a retry', async () => {
    backtestApi.startBacktestRun
      .mockResolvedValueOnce({ ok: false, status: 422, data: { error: '配置无效' } })
      .mockResolvedValueOnce({
        ok: true,
        status: 202,
        data: { progress: { running: true, task_id: 'task-beta', total: 1, completed: 0, current: 'beta' } },
      })
    backtestApi.fetchBacktestStatus.mockResolvedValueOnce({
      running: false,
      task_id: 'task-beta',
      total: 1,
      completed: 1,
      results: [{ name: 'beta', status: 'completed' }],
    })
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.get('button[aria-label="回测 Beta 反转"]').trigger('click')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '开始回测')!
      .trigger('click')
    await flushPromises()

    expect(wrapper.get('.backtest-dialog-error').text()).toBe('配置无效')
    const retryButton = wrapper.findAll('button').find((button) => button.text() === '开始回测')!
    expect(retryButton.attributes('disabled')).toBeUndefined()

    await retryButton.trigger('click')
    await flushPromises()

    expect(backtestApi.startBacktestRun).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('回测完成，结果已更新。')
    wrapper.unmount()
  })

  it('refreshes the catalog once after a batch settles', async () => {
    vi.useFakeTimers()
    backtestApi.startBacktestRun.mockResolvedValueOnce({
      ok: true,
      status: 202,
      data: {
        progress: { running: true, task_id: 'task-1', total: 3, completed: 0, current: 'alpha' },
      },
    })
    backtestApi.fetchBacktestStatus
      .mockResolvedValueOnce({
        running: true,
        task_id: 'task-1',
        total: 3,
        completed: 1,
        current: 'beta',
        results: [{ name: 'alpha', status: 'completed' }],
      })
      .mockResolvedValueOnce({
        running: true,
        task_id: 'task-1',
        total: 3,
        completed: 2,
        current: 'gamma',
        results: [
          { name: 'alpha', status: 'completed' },
          { name: 'beta', status: 'no_signal' },
        ],
      })
      .mockResolvedValueOnce({
        running: false,
        task_id: 'task-1',
        total: 3,
        completed: 3,
        results: [
          { name: 'alpha', status: 'completed' },
          { name: 'beta', status: 'no_signal' },
          { name: 'gamma', status: 'completed' },
        ],
      })

    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('.catalog-run-all').trigger('click')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '开始回测')!
      .trigger('click')
    await flushPromises()

    expect(libraryApi.fetchLibraryCatalog).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(libraryApi.fetchLibraryCatalog).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(libraryApi.fetchLibraryCatalog).toHaveBeenCalledTimes(2)

    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(libraryApi.fetchLibraryCatalog).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('does not let an older status request stop a newly submitted task', async () => {
    window.sessionStorage.setItem('jshs.strategyRunTaskId', 'task-old')
    const initialStatus = deferred<{ running: boolean }>()
    backtestApi.fetchBacktestStatus.mockReturnValueOnce(initialStatus.promise).mockResolvedValueOnce({
      running: true,
      task_id: 'task-new',
      total: 1,
      completed: 0,
      current: 'alpha',
    })
    backtestApi.startBacktestRun.mockResolvedValueOnce({
      ok: true,
      status: 202,
      data: {
        progress: { running: true, task_id: 'task-new', total: 1, completed: 0, current: 'alpha' },
      },
    })

    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('button[aria-label="回测 Alpha 动量"]').trigger('click')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '开始回测')!
      .trigger('click')
    await flushPromises()

    initialStatus.resolve({ running: false })
    await flushPromises()

    expect(wrapper.get('.catalog-run-all').text()).toContain('回测运行中')
    expect(backtestApi.fetchBacktestStatus).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('previews the selected row, expands its summary and preserves keyboard selection', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const firstEntry = wrapper.findAll('.index-entry-toggle')[0]
    expect(firstEntry.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.strategy-preview-panel').exists()).toBe(false)
    await firstEntry.trigger('click')
    expect(firstEntry.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('.index-expanded-summary').text()).toBe('质量动量策略')
    expect(wrapper.get('.featured-carousel-title').text()).toContain('Gamma 质量')
    expect(wrapper.findAll('.library-result-link')).toHaveLength(3)
    expect(wrapper.find('.repository-featured-open').exists()).toBe(false)
    await flushPromises()
    expect(wrapper.findAll('.preview-performance-grid > div')).toHaveLength(12)
    expect(wrapper.find('.preview-holdings').exists()).toBe(true)
    expect(wrapper.find('.preview-signals').exists()).toBe(true)
    expect(libraryApi.fetchLibraryHoldingsSummary).toHaveBeenCalledWith('gamma', expect.any(AbortSignal))

    // Initially Gamma is first in risk_adjusted sort (lowest drawdown)
    expect(wrapper.find('.repository-index-entry.is-expanded').text()).toContain('Gamma 质量')

    // Press 'j' to navigate to next strategy in sorted list (Alpha 动量)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'j' }))
    await flushPromises()
    expect(wrapper.find('.repository-index-entry.is-expanded').text()).toContain('Alpha 动量')

    // Press 'j' again to navigate to the third strategy (Beta 反转)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'j' }))
    await flushPromises()
    expect(wrapper.find('.repository-index-entry.is-expanded').text()).toContain('Beta 反转')

    // Press 'k' to navigate back to previous strategy (Alpha 动量)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k' }))
    await flushPromises()
    expect(wrapper.find('.repository-index-entry.is-expanded').text()).toContain('Alpha 动量')

    // Space does not open compare toolbar while compare UI is hidden by default
    window.dispatchEvent(new KeyboardEvent('keydown', { key: ' ' }))
    await flushPromises()
    expect(wrapper.find('.compare-toolbar').exists()).toBe(false)

    // Escape collapses the inline summary without changing filters.
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('.index-expanded-summary').exists()).toBe(false)
    expect(wrapper.find('.featured-carousel-title').exists()).toBe(false)
    expect(wrapper.get('.repository-filter-summary').text()).toContain('3 个策略符合条件')

    wrapper.unmount()
  })
  it('offers compact density in index view and resets the preview when filters change', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('[aria-label="紧凑视图"]').trigger('click')
    expect(wrapper.get('.strategy-index').classes()).toContain('is-compact')
    expect(wrapper.get('[aria-label="紧凑视图"]').attributes('aria-pressed')).toBe('true')
    await wrapper.get('button[aria-label="预览 Alpha 动量"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('.featured-carousel-title').text()).toContain('Alpha 动量')
    expect(libraryApi.fetchLibraryNetValue).toHaveBeenCalledWith('alpha', expect.any(AbortSignal))
    await wrapper.get('input[type="search"]').setValue('gamma')
    expect(wrapper.find('.featured-carousel-title').exists()).toBe(false)
    expect(wrapper.find('.index-expanded-summary').exists()).toBe(false)
    expect(wrapper.get('[aria-label="研究聚焦筛选摘要"]').text()).toContain('搜索：gamma')
    expect(strategyTitles(wrapper)).toEqual(['Gamma 质量'])
    wrapper.unmount()
  })
  it('keeps one interactive curve beside the selected summary on mobile and on viewport changes', async () => {
    const media = {
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }
    const mediaSpy = vi.spyOn(window, 'matchMedia').mockReturnValue(media as unknown as MediaQueryList)
    const wrapper = mountPage()
    try {
      await flushPromises()
      expect(wrapper.find('.repository-research-aside').exists()).toBe(false)
      expect(wrapper.find('.focus-nav-chart').exists()).toBe(false)
      expect(libraryApi.fetchLibraryNetValue).not.toHaveBeenCalled()
      await wrapper.get('button[aria-label="预览 Alpha 动量"]').trigger('click')
      await flushPromises()
      expect(wrapper.findAll('.focus-nav-chart')).toHaveLength(1)
      expect(wrapper.get('.index-entry-mobile-chart').text()).toContain('净值预览')
      expect(libraryApi.fetchLibraryNetValue).toHaveBeenCalledWith('alpha', expect.any(AbortSignal))
      const onChange = media.addEventListener.mock.calls[0]![1] as (event: MediaQueryListEvent) => void
      onChange({ matches: false } as MediaQueryListEvent)
      await flushPromises()
      expect(wrapper.find('.index-entry-mobile-chart').exists()).toBe(false)
      expect(wrapper.findAll('.focus-nav-chart')).toHaveLength(1)
      expect(wrapper.get('.featured-carousel-title').text()).toContain('Alpha 动量')
      onChange({ matches: true } as MediaQueryListEvent)
      await flushPromises()
      expect(wrapper.find('.repository-research-aside').exists()).toBe(false)
      expect(wrapper.findAll('.focus-nav-chart')).toHaveLength(1)
      await wrapper.get('button[aria-label="收起预览 Alpha 动量"]').trigger('click')
      expect(wrapper.find('.focus-nav-chart').exists()).toBe(false)
    } finally {
      wrapper.unmount()
      mediaSpy.mockRestore()
    }
  })

  it('focuses the catalog search input when pressing slash outside inputs', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const input = wrapper.get('input[type="search"]').element as HTMLInputElement
    expect(document.activeElement).not.toBe(input)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '/', cancelable: true }))
    expect(document.activeElement).toBe(input)
    wrapper.unmount()
  })

  it('filters strategies directly from the toolbar style pills', async () => {
    libraryApi.fetchLibraryCatalog.mockResolvedValueOnce({
      ...catalog,
      filters: {
        ...catalog.filters,
        styles: [
          { label: '全部风格', value: 'all', count: 3 },
          { label: '动量', value: 'momentum', count: 2 },
          { label: '反转', value: 'reversal', count: 1 },
        ],
      },
      items: catalog.items.map((item) => ({ ...item, style: item.family, style_label: item.family_label })),
    })
    const wrapper = mountPage()
    await flushPromises()
    const pills = wrapper.get('[aria-label="按策略风格筛选"]')
    await pills
      .findAll('button')
      .find((btn) => btn.text().includes('反转'))!
      .trigger('click')
    expect(strategyTitles(wrapper)).toEqual(['Beta 反转'])
    wrapper.unmount()
  })
})
