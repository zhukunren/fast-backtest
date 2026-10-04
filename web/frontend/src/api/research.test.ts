import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchGeneration, fetchGenerationHistory, fetchStockHistory } from './research'
afterEach(() => vi.unstubAllGlobals())
describe('research API', () => {
  it('forwards cancellation and keeps version and security requests scoped and read-only', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 200 }))
    vi.stubGlobal('fetch', fetch)
    const signal = new AbortController().signal
    await fetchGenerationHistory('alpha', signal)
    fetch.mockResolvedValueOnce(new Response('{}', { status: 200 }))
    await fetchGeneration('alpha', 'run-1', signal)
    fetch.mockResolvedValueOnce(new Response('{}', { status: 200 }))
    await fetchStockHistory('alpha', 'run-1', '300001.SZ', '2024-01-02', '2024-02-08', signal)
    expect(fetch.mock.calls.map((call) => call[0])).toEqual([
      '/api/strategies/alpha/generations',
      '/api/strategies/alpha/generations/run-1',
      '/api/strategies/alpha/generations/run-1/stocks/300001.SZ?start=2024-01-02&end=2024-02-08',
    ])
    expect(
      fetch.mock.calls.every((call) => call[1].signal === signal && call[1].cache === 'no-store' && !call[1].method),
    ).toBe(true)
  })
  it('preserves server errors instead of substituting the current generation', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: '此回测版本不可用' }), { status: 404 })),
    )
    await expect(fetchGeneration('alpha', 'gone')).rejects.toThrow('此回测版本不可用')
  })
})
