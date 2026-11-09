import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import StrategyAssistantPanel from './StrategyAssistantPanel.vue'
import type { AssistantConversation } from '../../../api/strategyAssistant'

const api = vi.hoisted(() => ({
  assistantConversation: vi.fn(),
  assistantConversations: vi.fn(),
  assistantFiles: vi.fn(),
  assistantStatus: vi.fn(),
  cancelAssistant: vi.fn(),
  createAssistantConversation: vi.fn(),
  downloadAssistantFile: vi.fn(),
  sendAssistantMessage: vi.fn(),
}))
vi.mock('../../../api/strategyAssistant', () => api)
let wrapper: ReturnType<typeof mount> | undefined

function chat(active = false, generation = 'original'): AssistantConversation {
  return {
    id: 'chat',
    title: '为什么没有成交',
    active_job: active ? 'job' : undefined,
    scope: {
      strategy: 'alpha',
      generation_id: generation,
      start: '2024-01-02',
      end: '2024-01-31',
      definition_only: false,
      source_matches_run: true,
      can_backtest: true,
      evidence_limits: [],
    },
    messages: [
      { id: 'question', role: 'user', text: '为什么没有成交', status: 'complete' },
      {
        id: 'answer',
        role: 'assistant',
        text: active ? '正在核对订单' : '<script>不能运行</script>订单显示资金不足',
        status: active ? 'streaming' : 'complete',
      },
    ],
  }
}
function open(realTeleport = false) {
  wrapper = mount(StrategyAssistantPanel, {
    props: { name: 'alpha', title: '动量策略', generation: 'original' },
    global: { stubs: { Teleport: !realTeleport } },
    attachTo: document.body,
  })
  return wrapper
}
beforeEach(() => {
  vi.useFakeTimers()
  vi.resetAllMocks()
  api.assistantConversations.mockResolvedValue({ conversations: [] })
  api.assistantStatus.mockResolvedValue({
    authenticated: true,
    models: [{ id: 'model', name: '分析模型', default: true }],
  })
  api.assistantConversation.mockResolvedValue({ conversation: chat() })
  api.assistantFiles.mockResolvedValue({ files: [] })
  api.createAssistantConversation.mockResolvedValue({ ...chat(), messages: [] })
  api.sendAssistantMessage.mockResolvedValue(chat(true))
  api.cancelAssistant.mockResolvedValue(chat())
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  vi.useRealTimers()
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('strategy analysis panel', () => {
  it('leaves the composer usable if creating a request ID fails', async () => {
    const randomUUID = vi.spyOn(crypto, 'randomUUID').mockImplementationOnce(() => {
      throw new Error('浏览器暂时无法创建请求，请重试')
    })
    const view = open()
    await flushPromises()
    await view.get('textarea').setValue('请分析回撤')
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    expect(api.sendAssistantMessage).not.toHaveBeenCalled()
    expect(view.text()).toContain('浏览器暂时无法创建请求，请重试')
    expect((view.get('textarea').element as HTMLTextAreaElement).value).toBe('请分析回撤')
    randomUUID.mockRestore()
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    expect(api.sendAssistantMessage).toHaveBeenCalledTimes(1)
    expect(view.text()).toContain('停止分析')
  })

  it('sends over HTTP without randomUUID and keeps the same request ID when retrying', async () => {
    vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) })
    api.sendAssistantMessage.mockRejectedValueOnce(new Error('连接中断'))
    const view = open()
    await flushPromises()
    await view.get('textarea').setValue('请分析回撤')
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    expect(api.sendAssistantMessage).toHaveBeenCalledTimes(1)
    const requestId = api.sendAssistantMessage.mock.calls[0]![3]
    expect(requestId).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    expect(api.sendAssistantMessage).toHaveBeenCalledTimes(2)
    expect(api.sendAssistantMessage.mock.calls[1]![3]).toBe(requestId)
    expect(view.text()).toContain('停止分析')
  })

  it('shows the host diagnostic summary and exposes its result downloads', async () => {
    const path = `runs/${'a'.repeat(32)}/summary.json`
    api.assistantConversations.mockResolvedValue({ conversations: [chat()] })
    api.assistantFiles.mockResolvedValue({
      files: [
        { path, size: 256 },
        { path: `runs/${'a'.repeat(32)}/net_value.json`, size: 512 },
      ],
    })
    api.downloadAssistantFile.mockResolvedValue(
      new Blob([
        JSON.stringify({
          kind: 'diagnostic_backtest',
          status: 'completed',
          result: { status: 'available', start: '2024-01-02', end: '2024-01-31' },
        }),
      ]),
    )
    const view = open()
    await flushPromises()
    const details = view.get('.assistant-diagnostics details')
    ;(details.element as HTMLDetailsElement).open = true
    await details.trigger('toggle')
    await flushPromises()
    expect(api.downloadAssistantFile).toHaveBeenCalledWith('alpha', 'chat', path)
    expect(details.text()).toContain('执行完成')
    expect(details.text()).toContain('2024-01-02 至 2024-01-31')
    expect(view.get('.assistant-files').text()).toContain('net_value.json')
  })

  it('keeps historical conversation evidence separate from the current chart and context', async () => {
    const old = chat(false, 'previous-generation')
    old.messages[1]!.text = '2025-01-02 的 300001.SZ 交易需要复核'
    api.assistantConversations.mockResolvedValue({ conversations: [old] })
    api.assistantConversation.mockResolvedValue({ conversation: old })
    const view = open()
    await view.setProps({ context: '当前净值区间', conversationId: 'chat' })
    await flushPromises()
    expect(view.text()).toContain('此前的回测版本')
    expect(view.find('.research-evidence-link').exists()).toBe(false)
    expect(view.find('.assistant-context').exists()).toBe(false)
  })

  it('recognizes an accepted request after reconnecting instead of restoring it as an unsent question', async () => {
    api.sendAssistantMessage.mockRejectedValueOnce(new Error('回复连接中断'))
    const view = open()
    await flushPromises()
    await view.get('textarea').setValue('已经提交的问题')
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    const requestId = api.sendAssistantMessage.mock.calls[0]![3]
    view.unmount()
    wrapper = undefined
    const accepted = chat()
    accepted.messages[0] = { ...accepted.messages[0]!, text: '已经提交的问题', request_id: requestId }
    api.assistantConversations.mockResolvedValue({ conversations: [accepted] })
    api.assistantConversation.mockResolvedValue({ conversation: accepted })
    const reopened = open()
    await flushPromises()
    expect((reopened.get('textarea').element as HTMLTextAreaElement).value).toBe('')
    expect(api.sendAssistantMessage).toHaveBeenCalledTimes(1)
  })

  it('restores an unsent question after closing and isolates another strategy', async () => {
    let view = open()
    await flushPromises()
    await view.get('textarea').setValue('请核对这笔交易的手续费')
    view.unmount()
    wrapper = undefined
    view = open()
    await flushPromises()
    expect((view.get('textarea').element as HTMLTextAreaElement).value).toBe('请核对这笔交易的手续费')
    expect(view.text()).toContain('已恢复未发送的问题')
    view.unmount()
    wrapper = undefined
    wrapper = mount(StrategyAssistantPanel, {
      props: { name: 'beta', title: '反转', generation: 'original' },
      global: { stubs: { Teleport: true } },
    })
    await flushPromises()
    expect((wrapper.get('textarea').element as HTMLTextAreaElement).value).toBe('')
  })
  it('keeps the reading position during streaming and jumps only when requested', async () => {
    api.assistantConversations.mockResolvedValue({ conversations: [chat(true)] })
    api.assistantConversation.mockResolvedValue({ conversation: chat(true) })
    open(true)
    const view = new DOMWrapper(document.body)
    await flushPromises()
    const transcript = view.get('.assistant-transcript').element as HTMLElement
    Object.defineProperties(transcript, {
      scrollHeight: { configurable: true, value: 1200 },
      clientHeight: { configurable: true, value: 300 },
    })
    transcript.scrollTop = 200
    await view.get('.assistant-transcript').trigger('scroll')
    const next = chat(true)
    next.messages[1]!.text = '新增分析内容'
    api.assistantConversation.mockResolvedValue({ conversation: next })
    await vi.advanceTimersByTimeAsync(1200)
    await flushPromises()
    expect(transcript.scrollTop).toBe(200)
    await view.get('.assistant-new-content').trigger('click')
    await flushPromises()
    expect(transcript.scrollTop).toBe(1200)
    expect(view.find('.assistant-new-content').exists()).toBe(false)
  })
  it('allows desktop chart interaction and attaches visible evidence without sending automatically', async () => {
    const media = window.matchMedia('(min-width: 1100px)')
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({ ...media, matches: true })),
    )
    const view = open()
    await view.setProps({ context: '净值区间 2026-09-01 至 2026-09-30' })
    await flushPromises()
    expect(view.get('[role="dialog"]').attributes('aria-modal')).toBe('false')
    expect(document.body.style.overflow).not.toBe('hidden')
    await view.get('.assistant-context').trigger('click')
    expect((view.get('textarea').element as HTMLTextAreaElement).value).toContain('2026-09-30')
    expect(api.sendAssistantMessage).not.toHaveBeenCalled()
  })

  it('creates a pinned conversation only when sending and restores streaming progress until completion', async () => {
    const view = open()
    await flushPromises()
    expect(api.createAssistantConversation).not.toHaveBeenCalled()
    await view.get('textarea').setValue('为什么没有成交')
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    expect(api.createAssistantConversation).toHaveBeenCalledWith('alpha', 'original')
    expect(api.sendAssistantMessage.mock.calls[0]?.slice(0, 3)).toEqual(['alpha', 'chat', '为什么没有成交'])
    expect(view.text()).toContain('停止分析')
    await vi.advanceTimersByTimeAsync(1200)
    await flushPromises()
    expect(view.text()).toContain('订单显示资金不足')
    expect(view.find('script').exists()).toBe(false)
    expect(view.text()).not.toContain('停止分析')
    expect(api.assistantFiles).toHaveBeenCalled()
  })
  it('restores an active conversation, cancels it, and cleans up polling and focus on close', async () => {
    api.assistantConversations.mockResolvedValue({ conversations: [chat(true)] })
    api.assistantConversation.mockResolvedValue({ conversation: chat(true) })
    const opener = document.createElement('button')
    document.body.append(opener)
    opener.focus()
    const view = open()
    await flushPromises()
    expect(document.body.style.overflow).toBe('hidden')
    const stop = view.findAll('button').find((button) => button.text().includes('停止分析'))!
    await stop.trigger('click')
    await flushPromises()
    expect(api.cancelAssistant).toHaveBeenCalledWith('alpha', 'chat')
    await view.get('[role="dialog"]').trigger('keydown', { key: 'Escape' })
    expect(view.emitted('close')).toHaveLength(1)
    view.unmount()
    wrapper = undefined
    expect(document.activeElement).toBe(opener)
    expect(document.body.style.overflow).toBe('')
    const before = api.assistantConversation.mock.calls.length
    await vi.advanceTimersByTimeAsync(5000)
    expect(api.assistantConversation.mock.calls.length).toBe(before)
  })
  it('retains a failed question and request ID for retry and ignores late poll replies after a new conversation', async () => {
    api.sendAssistantMessage.mockRejectedValueOnce(new Error('网络中断'))
    const view = open()
    await flushPromises()
    await view.get('textarea').setValue('为什么没有成交')
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    const firstId = api.sendAssistantMessage.mock.calls[0]![3]
    expect((view.get('textarea').element as HTMLTextAreaElement).value).toBe('为什么没有成交')
    await view.get('.assistant-composer').trigger('submit')
    await flushPromises()
    expect(api.sendAssistantMessage.mock.calls[1]![3]).toBe(firstId)
    let resolve: (value: unknown) => void = () => {}
    api.assistantConversation.mockReturnValueOnce(
      new Promise((value) => {
        resolve = value
      }),
    )
    await vi.advanceTimersByTimeAsync(1200)
    await view
      .findAll('button')
      .find((button) => button.text() === '新分析')!
      .trigger('click')
    resolve({ conversation: chat() })
    await flushPromises()
    expect(view.text()).toContain('从一个具体问题开始')
    expect(view.text()).not.toContain('订单显示资金不足')
  })
})
