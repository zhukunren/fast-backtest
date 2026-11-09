import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { DailyHoldingsSummaryPayload, StrategyLibraryItem } from '../../../types/library'
import StrategyPreviewDetails from './StrategyPreviewDetails.vue'
const api = vi.hoisted(() => ({
  fetchLibraryMetrics: vi.fn(),
  fetchLibraryHoldingsSummary: vi.fn(),
  fetchLibraryHoldingsHistory: vi.fn(),
  fetchLibraryTradeSummary: vi.fn(),
}))
vi.mock('../../../api/strategies', () => api)
const item: StrategyLibraryItem = { name: 'alpha', status: 'completed', cache_status: 'valid', cum_return: 0.4 }
function snapshot(): DailyHoldingsSummaryPayload {
  return {
    view: 'summary',
    dates: ['2026-10-14'],
    latest_date: '2026-10-14',
    summary_by_date: { '2026-10-14': { asset: 100000, position_value: 35000, holding_count: 2 } },
    latest_holdings_preview: [
      {
        code: '600000.SH',
        name: '浦发银行',
        slot: '1-1',
        holding_value: 10000,
        cost_value: 9000,
        effective_position_ratio: 0.95,
      },
      {
        code: '600000.SH',
        name: '浦发银行',
        slot: '2-1',
        holding_value: 15000,
        cost_value: 15000,
        effective_position_ratio: 0.95,
      },
      { code: '000001.SZ', name: '平安银行', holding_value: 10000, cost_value: 11000 },
    ],
    summary: { date_count: 1, populated_date_count: 1, holding_row_count: 3, latest_holding_count: 3 },
  }
}
function mountPreview(strategy = item) {
  return mount(StrategyPreviewDetails, { props: { item: strategy, detailHref: `/strategies/${strategy.name}` } })
}
beforeEach(() => {
  vi.resetAllMocks()
  api.fetchLibraryMetrics.mockResolvedValue({
    sharpe: 1.23,
    calmar: 2.34,
    win_rate: 0.6,
    profit_factor: 1.8,
    max_drawdown: 0.12,
    avg_holding_days: 5.2,
  })
  api.fetchLibraryHoldingsSummary.mockResolvedValue(snapshot())
  api.fetchLibraryTradeSummary.mockResolvedValue({
    latest_signals: {
      missing_code: false,
      buy: { date: '2026-10-12', items: [{ code: '600000.SH', name: '浦发银行' }] },
      sell: { date: '2026-10-13', items: [{ code: '300189.SZ', name: '神农种业' }] },
    },
  })
})
describe('StrategyPreviewDetails', () => {
  it('shows performance, dated signals and stock weights against total account assets', async () => {
    const wrapper = mountPreview()
    await flushPromises()
    expect(wrapper.findAll('.preview-performance-grid > div')).toHaveLength(12)
    expect(wrapper.get('.preview-performance-grid').text()).toContain('1.23')
    expect(wrapper.get('.preview-performance-grid').text()).toContain('-12.00%')
    expect(wrapper.findAll('.preview-holdings-table tbody tr')).toHaveLength(2)
    expect(wrapper.findAll('.preview-stock-weight').map((row) => row.text())).toEqual(['25.00%', '10.00%'])
    expect(wrapper.get('.preview-holdings').text()).not.toContain('190.00%')
    expect(wrapper.get('.preview-holdings').text()).toContain('2026-10-14')
    expect(wrapper.get('.preview-signal-card.buy').text()).toContain('2026-10-12')
    expect(wrapper.get('.preview-signal-card.buy').text()).toContain('浦发银行')
    expect(wrapper.get('.preview-signal-card.sell').text()).toContain('神农种业')
  })
  it('shows a liquidated latest day instead of the older nonempty snapshot', async () => {
    const payload = snapshot()
    payload.dates.push('2026-10-15')
    payload.summary_by_date['2026-10-15'] = { asset: 110000, position_value: 0, holding_count: 0 }
    api.fetchLibraryHoldingsSummary.mockResolvedValue(payload)
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-10-15T05:00:00Z'))
    const wrapper = mountPreview()
    await flushPromises()
    expect(wrapper.get('.preview-holdings').text()).toContain('今日持仓')
    expect(wrapper.get('.preview-holdings time').text()).toBe('2026-10-15')
    expect(wrapper.get('.preview-holdings').text()).toContain('该交易日空仓')
    expect(wrapper.find('.preview-holdings-table').exists()).toBe(false)
    expect(api.fetchLibraryHoldingsHistory).not.toHaveBeenCalled()
  })
  it('loads complete holdings before combining a truncated preview', async () => {
    const payload = snapshot()
    payload.summary.latest_preview_truncated = true
    payload.latest_holdings_preview = payload.latest_holdings_preview.slice(0, 1)
    api.fetchLibraryHoldingsSummary.mockResolvedValue(payload)
    api.fetchLibraryHoldingsHistory.mockResolvedValue({
      summary_by_date: payload.summary_by_date,
      holdings_by_date: { '2026-10-14': snapshot().latest_holdings_preview },
    })
    const wrapper = mountPreview()
    await flushPromises()
    expect(api.fetchLibraryHoldingsHistory).toHaveBeenCalledWith('alpha', expect.any(AbortSignal))
    expect(wrapper.findAll('.preview-stock-weight').map((row) => row.text())).toEqual(['25.00%', '10.00%'])
  })
  it('shows unknown weights for missing assets or incomplete stock valuations', async () => {
    const payload = snapshot()
    delete payload.summary_by_date['2026-10-14']!.asset
    api.fetchLibraryHoldingsSummary.mockResolvedValue(payload)
    const wrapper = mountPreview()
    await flushPromises()
    expect(wrapper.findAll('.preview-stock-weight').map((row) => row.text())).toEqual(['—', '—'])
    const incomplete = snapshot()
    delete incomplete.latest_holdings_preview[0]!.holding_value
    api.fetchLibraryHoldingsSummary.mockResolvedValue(incomplete)
    await wrapper.setProps({ item: { ...item, cache_generation_id: 'new' } })
    await flushPromises()
    const bank = wrapper.findAll('.preview-holdings-table tbody tr').find((row) => row.text().includes('浦发银行'))!
    expect(bank.get('.preview-stock-weight').text()).toBe('—')
  })
  it('keeps independent sections available and retries only the failed request', async () => {
    api.fetchLibraryHoldingsSummary.mockRejectedValueOnce(new Error('持仓暂不可用'))
    const wrapper = mountPreview()
    await flushPromises()
    expect(wrapper.get('.preview-holdings').text()).toContain('持仓暂不可用')
    expect(wrapper.get('.preview-signal-card.buy').text()).toContain('浦发银行')
    expect(wrapper.get('.preview-performance-grid').text()).toContain('1.23')
    await wrapper.get('.preview-holdings button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.preview-stock-weight')).toHaveLength(2)
    expect(api.fetchLibraryMetrics).toHaveBeenCalledTimes(1)
    expect(api.fetchLibraryTradeSummary).toHaveBeenCalledTimes(1)
  })
  it('aborts previous requests so an old response cannot overwrite the selected strategy', async () => {
    let resolveOld!: (value: unknown) => void
    api.fetchLibraryMetrics.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveOld = resolve
      }),
    )
    const wrapper = mountPreview()
    const oldSignal = api.fetchLibraryMetrics.mock.calls[0]![1] as AbortSignal
    await wrapper.setProps({ item: { ...item, name: 'beta' } })
    await flushPromises()
    expect(oldSignal.aborted).toBe(true)
    resolveOld({ sharpe: 99 })
    await flushPromises()
    expect(wrapper.get('.preview-performance-grid').text()).not.toContain('99.00')
    expect(wrapper.get('.preview-performance-grid').text()).toContain('1.23')
    const lastSignal = api.fetchLibraryMetrics.mock.calls.at(-1)![1] as AbortSignal
    wrapper.unmount()
    expect(lastSignal.aborted).toBe(true)
  })
  it('does not fetch or display results for an unbacktested strategy', async () => {
    const wrapper = mountPreview({ ...item, status: 'waiting', cache_status: '' })
    await flushPromises()
    expect(wrapper.text()).toContain('暂无可用回测结果')
    expect(api.fetchLibraryMetrics).not.toHaveBeenCalled()
    expect(api.fetchLibraryHoldingsSummary).not.toHaveBeenCalled()
    expect(api.fetchLibraryTradeSummary).not.toHaveBeenCalled()
  })
})
