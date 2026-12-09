import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import AdminPage from './AdminPage.vue'

const adminApi = vi.hoisted(() => {
  class AdminApiError extends Error {
    readonly status: number
    readonly data: Record<string, unknown> | null

    constructor(status: number, message: string, data: Record<string, unknown> | null = null) {
      super(message)
      this.status = status
      this.data = data
    }
  }

  return {
    AdminApiError,
    fetchAdminStatus: vi.fn(),
    fetchDataAnomalies: vi.fn(),
    fetchMaintenanceStatus: vi.fn(),
    startDataUpdate: vi.fn(),
    startVersionUpdate: vi.fn(),
  }
})

const authApi = vi.hoisted(() => ({
  readStoredAdminToken: vi.fn(() => ''),
  storeAdminToken: vi.fn(),
}))

vi.mock('../../api/admin', () => adminApi)
vi.mock('../../api/admin-auth', () => authApi)

const readyStatus = {
  repository: {
    available: true,
    can_update: true,
    branch: 'main',
    revision: '1234567890abcdef',
    subject: 'release candidate',
    remote_url: 'https://github.com/example/project.git',
    target_ref: 'origin/main',
    target_revision: 'fedcba0987654321',
    ahead: 0,
    behind: 2,
    update_available: true,
    diverged: false,
    dirty: false,
    dirty_count: 0,
  },
  maintenance: { running: false, results: [], latest_trade_date: '2026-10-12' },
}

const anomalySummary = {
  report_id: 'prices-run-1',
  count: 1,
  status: 'completed' as const,
  updated_at: '2026-11-10T02:00:00Z',
}
const anomalyRow = {
  stock_code: '000003.SZ',
  trade_date: '1991-11-07',
  open: 15.5,
  high: 18.3,
  low: 17.5,
  close: 17.7,
  volume_lots: 1044,
  issue: '开盘或收盘价超出高低价范围',
}

const StrategyPanelStub = {
  name: 'StrategyManagementPanel',
  props: ['token', 'busy'],
  emits: ['feedback', 'error'],
  template: `
    <div data-strategy-panel :data-token="token" :data-busy="String(busy)">
      <button data-child-feedback @click="$emit('feedback', '策略已安装')">feedback</button>
      <button data-child-error @click="$emit('error', 'cross_site_request_rejected')">error</button>
    </div>
  `,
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
  return mount(AdminPage, {
    attachTo: document.body,
    global: {
      stubs: {
        teleport: true,
        StrategyManagementPanel: StrategyPanelStub,
      },
    },
  })
}

function buttonByText(wrapper: ReturnType<typeof mountPage>, text: string) {
  const button = wrapper.findAll('button').find((candidate) => candidate.text().includes(text))
  if (!button) throw new Error(`button not found: ${text}`)
  return button
}

beforeEach(() => {
  vi.clearAllMocks()
  authApi.readStoredAdminToken.mockReturnValue('stored-token')
  adminApi.fetchAdminStatus.mockResolvedValue(readyStatus)
  adminApi.fetchMaintenanceStatus.mockResolvedValue({ running: false, results: [] })
  adminApi.fetchDataAnomalies.mockResolvedValue({ ...anomalySummary, offset: 0, limit: 20, items: [anomalyRow] })
  adminApi.startDataUpdate.mockResolvedValue({
    status: 'accepted',
    progress: { running: true, task_kind: 'data_update', total: 3, completed: 0 },
  })
  adminApi.startVersionUpdate.mockResolvedValue({
    status: 'accepted',
    progress: { running: true, task_kind: 'version_update', total: 1, completed: 0 },
  })
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('AdminPage', () => {
  it('opens a management section from its URL and switches panels without submitting a task', async () => {
    window.history.replaceState({}, '', '/admin#server-strategies')
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('#server-strategies').isVisible()).toBe(true)
    expect(wrapper.get('#maintenance').isVisible()).toBe(false)
    await wrapper.get('[aria-controls="maintenance-record"]').trigger('click')
    expect(window.location.hash).toBe('#maintenance-record')
    expect(wrapper.get('#maintenance-record').isVisible()).toBe(true)
    expect(adminApi.startDataUpdate).not.toHaveBeenCalled()
    expect(adminApi.startVersionUpdate).not.toHaveBeenCalled()
    wrapper.unmount()
    window.history.replaceState({}, '', '/admin')
  })

  it('shows persistent anomaly prices even without an active Web update task', async () => {
    adminApi.fetchAdminStatus.mockResolvedValue({
      ...readyStatus,
      maintenance: { ...readyStatus.maintenance, data_anomalies: anomalySummary },
    })
    const wrapper = mountPage()
    await flushPromises()
    const panel = wrapper.get('[aria-labelledby="data-anomalies-title"]')
    expect(panel.text()).toContain('1 条')
    expect(panel.text()).toContain('供应商原始价格和记录已保留')
    const table = panel.get('table')
    expect(table.text()).toContain('000003.SZ')
    expect(table.text()).toContain('1991-11-07')
    expect(table.text()).toContain('15.50')
    expect(table.text()).toContain('17.50')
    wrapper.unmount()
    const reloaded = mountPage()
    await flushPromises()
    expect(reloaded.get('[aria-label="异常行情明细"]').text()).toContain('000003.SZ')
    expect(adminApi.fetchDataAnomalies).toHaveBeenCalledWith('stored-token', 0, 20)
    reloaded.unmount()
  })

  it('pages through every anomaly record and escapes supplier text', async () => {
    const summary = { ...anomalySummary, count: 21 }
    adminApi.fetchAdminStatus.mockResolvedValue({
      ...readyStatus,
      maintenance: { ...readyStatus.maintenance, data_anomalies: summary },
    })
    adminApi.fetchDataAnomalies.mockImplementation(async (_token, offset) => ({
      ...summary,
      offset,
      limit: 20,
      items:
        offset === 20
          ? [{ ...anomalyRow, stock_code: '000024.SZ', issue: '<script>alert(1)</script>' }]
          : Array.from({ length: 20 }, (_, index) => ({
              ...anomalyRow,
              stock_code: String(index + 3).padStart(6, '0') + '.SZ',
            })),
    }))
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('[aria-label="下一页异常行情"]').trigger('click')
    await flushPromises()
    const panel = wrapper.get('[aria-labelledby="data-anomalies-title"]')
    expect(panel.text()).toContain('第 21–21 条，共 21 条')
    expect(panel.text()).toContain('000024.SZ')
    expect(panel.text()).toContain('<script>alert(1)</script>')
    expect(panel.find('script').exists()).toBe(false)
    await wrapper.get('[aria-label="上一页异常行情"]').trigger('click')
    await flushPromises()
    expect(panel.text()).toContain('第 1–20 条，共 21 条')
    wrapper.unmount()
  })

  it('polls CLI collection reports and loads newly observed anomalies', async () => {
    vi.useFakeTimers()
    const collecting = { ...anomalySummary, count: 0, status: 'running' }
    adminApi.fetchAdminStatus.mockResolvedValue({
      ...readyStatus,
      maintenance: { ...readyStatus.maintenance, data_anomalies: collecting },
    })
    adminApi.fetchMaintenanceStatus.mockResolvedValue({
      ...readyStatus.maintenance,
      data_anomalies: { ...collecting, count: 1 },
    })
    adminApi.fetchDataAnomalies.mockResolvedValue({
      ...collecting,
      count: 1,
      offset: 0,
      limit: 20,
      items: [anomalyRow],
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('.data-anomalies').text()).toContain('暂未发现')
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(wrapper.get('[aria-label="异常行情明细"]').text()).toContain('000003.SZ')
    wrapper.unmount()
  })

  it('ignores an old page response after a new collection report starts', async () => {
    vi.useFakeTimers()
    const pending = deferred<unknown>()
    const oldSummary = { ...anomalySummary, status: 'running' }
    const newSummary = { ...oldSummary, report_id: 'prices-run-2' }
    adminApi.fetchAdminStatus.mockResolvedValue({
      ...readyStatus,
      maintenance: { ...readyStatus.maintenance, data_anomalies: oldSummary },
    })
    adminApi.fetchDataAnomalies
      .mockReturnValueOnce(pending.promise)
      .mockResolvedValue({ ...newSummary, offset: 0, limit: 20, items: [{ ...anomalyRow, stock_code: '000005.SZ' }] })
    adminApi.fetchMaintenanceStatus.mockResolvedValue({ ...readyStatus.maintenance, data_anomalies: newSummary })
    const wrapper = mountPage()
    await flushPromises()
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    pending.resolve({ ...oldSummary, offset: 0, limit: 20, items: [anomalyRow] })
    await flushPromises()
    const table = wrapper.get('[aria-label="异常行情明细"]')
    expect(table.text()).toContain('000005.SZ')
    expect(table.text()).not.toContain('000003.SZ')
    wrapper.unmount()
  })

  it('keeps anomaly read errors visible and retries when refreshed', async () => {
    adminApi.fetchAdminStatus.mockResolvedValue({
      ...readyStatus,
      maintenance: { ...readyStatus.maintenance, data_anomalies: anomalySummary },
    })
    adminApi.fetchDataAnomalies
      .mockRejectedValueOnce(new Error('异常行情明细无法读取'))
      .mockResolvedValue({ ...anomalySummary, offset: 0, limit: 20, items: [anomalyRow] })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('.data-anomalies [role="alert"]').text()).toContain('异常行情明细无法读取')
    await wrapper.get('[aria-label="刷新异常行情"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="异常行情明细"]').text()).toContain('000003.SZ')
    wrapper.unmount()
  })

  it('keeps empty maintenance history compact and expands when task results exist', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find('.maintenance-idle-history').exists()).toBe(true)
    expect(wrapper.find('.maintenance-results').exists()).toBe(false)
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: {
        running: false,
        task_kind: 'data_update',
        results: [{ task: 'update', label: '行情更新', status: 'completed', duration_sec: 1 }],
      },
    })
    await buttonByText(wrapper, '刷新状态').trigger('click')
    await flushPromises()
    expect(wrapper.find('.maintenance-idle-history').exists()).toBe(false)
    expect(wrapper.get('.maintenance-results').text()).toContain('行情更新')
    wrapper.unmount()
  })

  it('waits for a successful status read before enabling maintenance', async () => {
    const pending = deferred<typeof readyStatus>()
    adminApi.fetchAdminStatus.mockReturnValueOnce(pending.promise)
    const wrapper = mountPage()
    expect(wrapper.find('[aria-label="正在读取管理状态"]').exists()).toBe(true)
    expect(wrapper.find('.maintenance-form').exists()).toBe(false)
    pending.reject(new Error('connection_failed'))
    await flushPromises()
    expect(buttonByText(wrapper, '开始更新').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-strategy-panel]').attributes('data-busy')).toBe('true')
    await wrapper.get('.maintenance-form').trigger('submit')
    expect(adminApi.startDataUpdate).not.toHaveBeenCalled()
    await buttonByText(wrapper, '刷新状态').trigger('click')
    await flushPromises()
    expect(buttonByText(wrapper, '开始更新').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('explains rejected token retries inside the authentication screen', async () => {
    adminApi.fetchAdminStatus.mockRejectedValue(new adminApi.AdminApiError(401, 'admin_auth_required'))
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('input[type="password"]').setValue('invalid-token')
    await wrapper.get('.maintenance-auth form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('管理令牌无效或已失效')
    expect(wrapper.find('.maintenance-auth').exists()).toBe(true)
    expect(wrapper.find('.maintenance-form').exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps version confirmation focused and restores its trigger on Escape', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const trigger = buttonByText(wrapper, '检查并更新')
    ;(trigger.element as HTMLButtonElement).focus()
    await trigger.trigger('click')
    await flushPromises()
    const dialog = wrapper.get('[role="dialog"]')
    const buttons = dialog.findAll('button')
    expect(document.activeElement).toBe(buttonByText(wrapper, '取消').element)
    ;(buttons.at(-1)!.element as HTMLButtonElement).focus()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', cancelable: true }))
    expect(document.activeElement).toBe(buttons[0]!.element)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, cancelable: true }))
    expect(document.activeElement).toBe(buttons.at(-1)!.element)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(document.activeElement).toBe(trigger.element)
    wrapper.unmount()
  })

  it('reports cancellation without a success indicator or completed progress', async () => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: { running: false, task_kind: 'data_update', cancelled: true, results: [] },
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('.maintenance-summary').text()).toContain('已取消')
    expect(wrapper.get('.data-update-progress-label').text()).toContain('更新已取消')
    expect(wrapper.find('[aria-label="数据更新进度"]').exists()).toBe(false)
    expect(wrapper.find('.maintenance-feedback.is-success').exists()).toBe(false)
    wrapper.unmount()
  })

  it('requests a token after 401 and reconnects with a trimmed persisted value', async () => {
    adminApi.fetchAdminStatus
      .mockRejectedValueOnce(new adminApi.AdminApiError(401, 'admin_auth_required'))
      .mockResolvedValueOnce(readyStatus)
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('#admin-auth-title').text()).toBe('管理令牌')
    expect(wrapper.find('.maintenance-summary').exists()).toBe(false)
    await wrapper.get('input[type="password"]').setValue('  new-secret  ')
    await wrapper.get('.maintenance-auth form').trigger('submit')
    await flushPromises()

    expect(authApi.storeAdminToken).toHaveBeenCalledWith('new-secret')
    expect(adminApi.fetchAdminStatus).toHaveBeenLastCalledWith('new-secret')
    expect(wrapper.find('.maintenance-auth').exists()).toBe(false)
    expect(wrapper.get('.maintenance-summary').text()).toContain('可更新 2 个提交')
    expect(wrapper.get('[data-strategy-panel]').attributes('data-token')).toBe('new-secret')
    expect(wrapper.find('input[type="password"]').exists()).toBe(false)
  })

  it('renders repository state and relays child feedback and security errors', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(adminApi.fetchAdminStatus).toHaveBeenCalledWith('stored-token')
    expect(wrapper.text()).toContain('1234567890ab')
    expect(wrapper.text()).toContain('origin/main')
    expect(wrapper.text()).toContain('0 / 2')
    expect(wrapper.get('[data-strategy-panel]').attributes('data-busy')).toBe('false')

    await wrapper.get('[data-child-feedback]').trigger('click')
    expect(wrapper.get('.maintenance-feedback.is-success').text()).toContain('策略已安装')
    await wrapper.get('[data-child-error]').trigger('click')
    expect(wrapper.get('[role="alert"]').text()).toContain('请求来源未获授权')
    expect(wrapper.find('.maintenance-feedback.is-success').exists()).toBe(false)
  })

  it('submits the panel-only data-update contract', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.get('.maintenance-form input[type="number"]').setValue('6')
    await wrapper.get('.maintenance-form input[type="checkbox"]').setValue(true)
    await wrapper.get('.maintenance-form').trigger('submit')
    await flushPromises()

    expect(adminApi.startDataUpdate).toHaveBeenCalledWith(
      {
        dry_run: true,
        max_workers: 6,
      },
      'stored-token',
    )
    expect(wrapper.get('.maintenance-feedback.is-success').text()).toContain('数据更新任务已提交')
    expect(wrapper.get('[data-strategy-panel]').attributes('data-busy')).toBe('true')
    expect(wrapper.get('.data-update-date').text()).toContain('2026-10-12')
  })

  it('shows live download progress in the data panel and refreshes the published market date', async () => {
    vi.useFakeTimers()
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: {
        running: true,
        task_kind: 'data_update',
        total: 1,
        completed: 0,
        latest_trade_date: '2026-10-12',
        data_log: {
          stdout: '[11:54:01] 下载全市场行情 · 2026-10-09 · 本日 5,000 条 · 1/4 个交易日 (25.0%)\n',
          stderr: '',
        },
        data_progress: {
          stage: 'downloading',
          completed: 1,
          total: 4,
          unit: 'trade_dates',
          last_trade_date: '20261009',
          downloaded_rows: 5000,
        },
      },
    })
    adminApi.fetchMaintenanceStatus.mockResolvedValueOnce({
      running: true,
      task_kind: 'data_update',
      latest_trade_date: '2026-10-12',
      data_log: {
        stdout: '[11:54:03] 下载全市场行情 · 2026-10-12 · 本日 5,000 条 · 3/4 个交易日 (75.0%)\n',
        stderr: '',
      },
      data_progress: {
        stage: 'downloading',
        completed: 3,
        total: 4,
        unit: 'trade_dates',
        last_trade_date: '20261012',
        downloaded_rows: 15000,
      },
    })
    const wrapper = mountPage()
    await flushPromises()
    const panel = wrapper.get('[aria-labelledby="data-update-title"]')
    expect(panel.text()).toContain('最新行情日期2026-10-12')
    expect(panel.text()).toContain('下载行情 · 1/4 个交易日')
    expect(panel.get('[role="log"]').text()).toContain('2026-10-09 · 本日 5,000 条 · 1/4 个交易日 (25.0%)')
    expect(panel.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('25')
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(panel.text()).toContain('下载行情 · 3/4 个交易日')
    expect(panel.get('[role="log"]').text()).toContain('2026-10-12 · 本日 5,000 条 · 3/4 个交易日 (75.0%)')
    expect(panel.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('75')

    const done = {
      running: false,
      task_kind: 'data_update',
      total: 1,
      completed: 1,
      latest_trade_date: '2026-10-13',
      data_log: { stdout: '[11:54:05] 行情更新完成\n', stderr: '' },
      data_progress: { stage: 'completed', completed: 1, total: 1 },
      results: [{ task: 'rebuild_panel', status: 'completed' }],
    }
    adminApi.fetchMaintenanceStatus.mockResolvedValueOnce(done)
    adminApi.fetchAdminStatus.mockResolvedValueOnce({ ...readyStatus, maintenance: done })
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(panel.text()).toContain('2026-10-13')
    expect(panel.text()).toContain('更新已完成')
    expect(panel.get('[role="log"]').text()).toContain('行情更新完成')
    expect(panel.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('100')
    wrapper.unmount()
  })

  it.each(['merging', 'verifying'])('shows row progress during %s', async (stage) => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: {
        running: true,
        task_kind: 'data_update',
        data_progress: { stage, completed: 65536, total: 131072, unit: 'rows' },
      },
    })
    const wrapper = mountPage()
    await flushPromises()
    const panel = wrapper.get('[aria-labelledby="data-update-title"]')
    expect(panel.text()).toContain('65536/131072 行')
    expect(panel.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('50')
    wrapper.unmount()
  })

  it.each(['preparing', 'loading_history', 'catalog', 'merging', 'writing', 'verifying', 'publishing'])(
    'shows indeterminate progress during %s',
    async (stage) => {
      adminApi.fetchAdminStatus.mockResolvedValueOnce({
        ...readyStatus,
        maintenance: {
          running: true,
          task_kind: 'data_update',
          data_progress: { stage, completed: 0, total: 0 },
        },
      })
      const wrapper = mountPage()
      await flushPromises()
      const progress = wrapper.get('[aria-label="数据更新进度"]')
      expect(progress.classes()).toContain('is-indeterminate')
      expect(progress.attributes('aria-valuenow')).toBeUndefined()
      expect(progress.attributes('aria-valuetext')).not.toBe('')
      if (stage === 'loading_history') {
        expect(progress.attributes('aria-valuetext')).toBe('读取历史行情元数据')
      }
      expect(wrapper.get('.data-update-progress-label').text()).not.toContain('100%')
      wrapper.unmount()
    },
  )

  it('keeps the current date on failure and does not show successful completion', async () => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: {
        running: false,
        task_kind: 'data_update',
        failed: true,
        latest_trade_date: '2026-10-12',
        data_progress: { stage: 'verifying', completed: 0, total: 0 },
        results: [
          {
            task: 'rebuild_panel',
            status: 'failed',
            stdout_tail: '保存行情\n',
            stderr_tail: '错误：<script>alert(1)</script>',
          },
        ],
      },
    })
    const wrapper = mountPage()
    await flushPromises()
    const panel = wrapper.get('[aria-labelledby="data-update-title"]')
    expect(panel.text()).toContain('2026-10-12')
    expect(panel.text()).toContain('更新失败，请查看任务记录')
    expect(panel.find('[role="progressbar"]').exists()).toBe(false)
    expect(panel.get('[role="log"]').text()).toContain('保存行情\n\n错误：<script>alert(1)</script>')
    expect(panel.get('[role="log"]').find('script').exists()).toBe(false)
    wrapper.unmount()
  })

  it('labels dry-run completion and missing local market data', async () => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: {
        running: false,
        task_kind: 'data_update',
        latest_trade_date: null,
        data_progress: { stage: 'completed', completed: 1, total: 1, dry_run: true },
        results: [{ task: 'rebuild_panel', status: 'completed' }],
      },
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('.data-update-date').text()).toContain('暂无可用行情日期')
    expect(wrapper.get('.data-update-progress-label').text()).toContain('试运行已完成')
    wrapper.unmount()
  })

  it('polls one request at a time and refreshes the completed task with result diagnostics', async () => {
    vi.useFakeTimers()
    const pendingPoll = deferred<{
      running: boolean
      task_kind: string
      total: number
      completed: number
      results: Array<Record<string, unknown>>
    }>()
    adminApi.fetchAdminStatus
      .mockResolvedValueOnce({
        ...readyStatus,
        maintenance: {
          running: true,
          task_kind: 'data_update',
          total: 4,
          completed: 1,
          current: '更新股票日线',
          elapsed_sec: 65,
          results: [],
        },
      })
      .mockResolvedValueOnce({
        ...readyStatus,
        maintenance: {
          running: false,
          task_kind: 'data_update',
          total: 4,
          completed: 4,
          results: [
            { task: 'stock', label: '股票', status: 'completed', duration_sec: 12, stdout_tail: 'done' },
            { task: 'index', label: '指数', status: 'skipped', duration_sec: 0 },
            {
              task: 'panel',
              label: 'Panel',
              status: 'failed',
              duration_sec: 2,
              stderr_tail: 'build failed',
              restart_required: true,
            },
          ],
        },
      })
    adminApi.fetchMaintenanceStatus.mockReturnValueOnce(pendingPoll.promise)
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('25')
    expect(wrapper.text()).toContain('更新股票日线 · 1/4 · 1 分 5 秒')
    await vi.advanceTimersByTimeAsync(4000)
    expect(adminApi.fetchMaintenanceStatus).toHaveBeenCalledTimes(1)

    pendingPoll.resolve({
      running: false,
      task_kind: 'data_update',
      total: 4,
      completed: 4,
      results: [{ task: 'panel', status: 'failed' }],
    })
    await flushPromises()

    expect(adminApi.fetchAdminStatus).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.maintenance-feedback.is-danger').text()).toContain('完成，但存在失败项')
    expect(wrapper.find('.maintenance-feedback.is-success').exists()).toBe(false)
    expect(wrapper.findAll('.maintenance-result')).toHaveLength(3)
    expect(wrapper.findAll('.maintenance-result .maintenance-badge').map((item) => item.text())).toEqual([
      '完成',
      '跳过',
      '失败',
    ])
    expect(wrapper.text()).toContain('done')
    expect(wrapper.text()).toContain('build failed')
    expect(wrapper.text()).toContain('新版本已写入，重启 Web 服务后生效')
  })

  it('supports cancel, Escape, successful version update, and mapped failures', async () => {
    vi.useFakeTimers()
    const wrapper = mountPage()
    await flushPromises()

    await buttonByText(wrapper, '检查并更新').trigger('click')
    expect(wrapper.get('[role="dialog"]').text()).toContain('从 GitHub 更新')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)

    await buttonByText(wrapper, '检查并更新').trigger('click')
    await buttonByText(wrapper, '确认更新').trigger('click')
    await flushPromises()
    expect(adminApi.startVersionUpdate).toHaveBeenCalledWith('stored-token')
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.get('.maintenance-feedback.is-success').text()).toContain('GitHub 更新任务已提交')

    adminApi.fetchAdminStatus.mockResolvedValueOnce(readyStatus)
    await buttonByText(wrapper, '刷新状态').trigger('click')
    await flushPromises()
    adminApi.startVersionUpdate.mockRejectedValueOnce(new Error('maintenance_running'))
    await buttonByText(wrapper, '检查并更新').trigger('click')
    await buttonByText(wrapper, '确认更新').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('已有维护任务正在运行')
  })

  it('explains automatic restart and displays a scheduled restart after a successful update', async () => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      repository: { ...readyStatus.repository, automatic_restart: true },
      maintenance: {
        running: false,
        task_kind: 'version_update',
        total: 2,
        completed: 2,
        results: [{ task: 'git_fast_forward', status: 'completed', restart_required: true, restart_scheduled: true }],
      },
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('已安排服务自动重启')
    expect(wrapper.text()).not.toContain('新版本已写入，重启 Web 服务后生效')
    await buttonByText(wrapper, '检查并更新').trigger('click')
    expect(wrapper.get('[role="dialog"]').text()).toContain('完成后服务将自动重启')
    adminApi.startVersionUpdate.mockRejectedValueOnce(new Error('server_restarting'))
    await buttonByText(wrapper, '确认更新').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('服务正在重启，请稍后重试')
  })

  it('recognizes a new server instance running the updated revision', async () => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      repository: { ...readyStatus.repository, instance_id: 'new-process' },
      maintenance: {
        running: false,
        task_kind: 'version_update',
        results: [
          {
            status: 'completed',
            restart_required: true,
            restart_scheduled: true,
            restart_instance_id: 'old-process',
            revision: readyStatus.repository.revision,
          },
        ],
      },
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('服务已自动重启，新版本已生效')
    expect(wrapper.text()).not.toContain('已安排服务自动重启')
    expect(wrapper.text()).not.toContain('新版本已写入，重启 Web 服务后生效')
  })

  it.each(['failed', 'cancelled', 'cancellation_requested', 'running'] as const)(
    'does not announce automatic restart for a %s update',
    async (state) => {
      adminApi.fetchAdminStatus.mockResolvedValueOnce({
        ...readyStatus,
        maintenance: {
          running: state === 'running',
          failed: state === 'failed',
          cancelled: state === 'cancelled',
          cancellation_requested: state === 'cancellation_requested',
          task_kind: 'version_update',
          results: [
            { status: state === 'failed' ? 'failed' : 'completed', restart_required: true, restart_scheduled: true },
          ],
        },
      })
      const wrapper = mountPage()
      await flushPromises()
      expect(wrapper.text()).not.toContain('已安排服务自动重启')
      expect(wrapper.text().includes('新版本已写入，重启 Web 服务后生效')).toBe(state !== 'running')
    },
  )

  it.each([
    [{ available: false, can_update: false }, '不可用', 'is-danger'],
    [{ available: true, can_update: false, dirty: true }, '有本地改动', 'is-warning'],
    [{ available: true, can_update: false, diverged: true }, '历史已分叉', 'is-danger'],
    [{ available: true, can_update: false, ahead: 3 }, '本地领先 3 个提交', 'is-ready'],
    [{ available: true, can_update: false }, '已同步', 'is-ready'],
  ])('labels repository guard states %#', async (repository, label, expectedClass) => {
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      repository,
      maintenance: { running: false, results: [] },
    })
    const wrapper = mountPage()
    await flushPromises()

    const badge = wrapper.findAll('.maintenance-badge').find((item) => item.text() === label)
    expect(badge?.classes()).toContain(expectedClass)
    expect(buttonByText(wrapper, '检查并更新').attributes('disabled')).toBeDefined()
  })

  it('shows non-auth request failures and removes polling and keyboard listeners on unmount', async () => {
    vi.useFakeTimers()
    const clearInterval = vi.spyOn(window, 'clearInterval')
    const removeEventListener = vi.spyOn(window, 'removeEventListener')
    adminApi.fetchAdminStatus.mockResolvedValueOnce({
      ...readyStatus,
      maintenance: { running: true, task_kind: 'version_update', results: [] },
    })
    const wrapper = mountPage()
    await flushPromises()

    adminApi.fetchMaintenanceStatus.mockRejectedValueOnce(new Error('sensitive_local_only'))
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('当前敏感接口仅允许本机访问')

    wrapper.unmount()
    expect(clearInterval).toHaveBeenCalled()
    expect(removeEventListener).toHaveBeenCalledWith('keydown', expect.any(Function))
  })
})
