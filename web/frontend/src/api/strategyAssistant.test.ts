import { afterEach, describe, expect, it, vi } from 'vitest'
import { storeAccessToken } from './access-auth'
import {
  assistantConversation,
  assistantConversations,
  assistantFiles,
  assistantStatus,
  cancelAssistant,
  createAssistantConversation,
  downloadAssistantFile,
  sendAssistantMessage,
} from './strategyAssistant'

afterEach(() => {
  vi.unstubAllGlobals()
  storeAccessToken('')
})

describe('strategy assistant API', () => {
  it('scopes every operation and download to the chosen strategy and conversation with authorization', async () => {
    storeAccessToken('customer-token')
    const conversation = { id: 'chat' }
    const fetch = vi.fn(async () => new Response(JSON.stringify({ conversation }), { status: 200 }))
    vi.stubGlobal('fetch', fetch)
    const signal = new AbortController().signal
    await assistantStatus('alpha name', signal)
    await assistantConversations('alpha name', signal)
    await assistantConversation('alpha name', 'chat/id', signal)
    await createAssistantConversation('alpha name', 'pinned-run')
    await sendAssistantMessage('alpha name', 'chat/id', '为什么没有成交', 'request-001', 'model')
    await cancelAssistant('alpha name', 'chat/id')
    await assistantFiles('alpha name', 'chat/id', signal)
    expect(await downloadAssistantFile('alpha name', 'chat/id', 'reports/a b.csv')).toBeInstanceOf(Blob)
    const calls = fetch.mock.calls as unknown as [string, RequestInit][]
    expect(
      calls.every(
        ([url, options]) =>
          url.startsWith('/api/strategies/alpha%20name/assistant/') &&
          (options.headers as Record<string, string>)['X-Web-Access-Token'] === 'customer-token',
      ),
    ).toBe(true)
    expect(calls[2]![0]).toContain('/conversations/chat%2Fid')
    expect(JSON.parse(calls[3]![1].body as string)).toEqual({ generation_id: 'pinned-run' })
    expect(JSON.parse(calls[4]![1].body as string)).toEqual({
      text: '为什么没有成交',
      request_id: 'request-001',
      model: 'model',
    })
    expect(calls[7]![0]).toContain('/files/reports/a%20b.csv')
    expect(calls[0]![1].signal).toBe(signal)
  })
  it('preserves rejected requests and fails on malformed success responses', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: '任务忙碌' }), { status: 409 }))
    vi.stubGlobal('fetch', fetch)
    await expect(createAssistantConversation('a', 'run')).rejects.toThrow('任务忙碌')
    fetch.mockResolvedValueOnce(new Response('{}', { status: 200 }))
    await expect(cancelAssistant('a', 'chat')).rejects.toThrow('策略分析请求失败')
    fetch.mockResolvedValueOnce(new Response('{}', { status: 404 }))
    await expect(downloadAssistantFile('a', 'chat', 'gone.csv')).rejects.toThrow('分析文件下载失败')
  })
})
