import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import PortfolioRulesDemo from './PortfolioRulesDemo.vue'
import { applyTheme } from '../../stores/themeStore'

afterEach(() => {
  applyTheme('light')
  document.body.style.overflow = ''
  window.history.replaceState(null, '', '/codex')
})

async function openDemo(engine = 'slot_broker') {
  const wrapper = mount(PortfolioRulesDemo, { props: { engine }, attachTo: document.body })
  await wrapper.get('button').trigger('click')
  await flushPromises()
  const iframe = document.querySelector<HTMLIFrameElement>('.portfolio-demo-dialog iframe')!
  // Disabled iframe loading in happy-dom 21 leaves contentWindow null.
  // Supply an independent browsing-context identity while testing the real message listener.
  const source = { postMessage: vi.fn() } as unknown as Window
  Object.defineProperty(iframe, 'contentWindow', { value: source, configurable: true })
  const post = vi.spyOn(source, 'postMessage').mockImplementation(() => {})
  const message = (data: unknown, sender: Window = source) =>
    window.dispatchEvent(new MessageEvent('message', { data, source: sender }))
  return { wrapper, iframe, post, message }
}

describe('Portfolio rules demonstration', () => {
  it('isolates display selection from the production engine and ignores messages from other frames', async () => {
    const { wrapper, iframe, post, message } = await openDemo('fixed_rebalance')
    expect(iframe.getAttribute('sandbox')).toBe('allow-scripts')
    expect(iframe.getAttribute('src')).toBe('/portfolio-rules/index.html')
    message({ type: 'portfolio-rules:resize', height: 1500 }, window)
    message({ type: 'portfolio-rules:ready' }, window)
    expect(post).not.toHaveBeenCalled()
    expect(iframe.style.height).toBe('')
    message({ type: 'portfolio-rules:ready' })
    expect(post).toHaveBeenLastCalledWith(expect.objectContaining({ engine: 'fixed_rebalance', theme: 'light' }), '*')
    message({ type: 'portfolio-rules:selection', engine: 'target_weight' })
    expect(wrapper.props('engine')).toBe('fixed_rebalance')
    expect(wrapper.emitted()).not.toHaveProperty('update:engine')
    applyTheme('dark')
    await flushPromises()
    expect(post).toHaveBeenLastCalledWith(expect.objectContaining({ engine: 'target_weight', theme: 'dark' }), '*')
    message({ type: 'portfolio-rules:resize', height: Infinity })
    message({ type: 'portfolio-rules:resize', height: 1234.1 })
    await flushPromises()
    // The viewport owns the iframe size; a content message cannot enlarge the modal.
    expect(iframe.style.height).toBe('')
    wrapper.unmount()
  })

  it('restores page scrolling and trigger focus on close and removes the viewer on unmount', async () => {
    document.body.style.overflow = 'clip'
    const { wrapper } = await openDemo()
    expect(document.body.style.overflow).toBe('hidden')
    document.querySelector<HTMLButtonElement>('[aria-label="关闭持仓规则演示"]')!.click()
    await flushPromises()
    expect(document.querySelector('.portfolio-demo-dialog')).toBeNull()
    expect(document.body.style.overflow).toBe('clip')
    expect(document.activeElement).toBe(wrapper.get('button').element)
    await wrapper.get('button').trigger('click')
    await flushPromises()
    wrapper.unmount()
    expect(document.body.style.overflow).toBe('clip')
    expect(document.querySelector('.portfolio-demo-dialog')).toBeNull()
  })

  it('opens a supported demonstration from the page link without changing form configuration', async () => {
    window.history.replaceState(null, '', '/codex?portfolio_demo=target_weight')
    const wrapper = mount(PortfolioRulesDemo, { props: { engine: 'slot_broker' }, attachTo: document.body })
    await flushPromises()
    const iframe = document.querySelector<HTMLIFrameElement>('.portfolio-demo-dialog iframe')!
    Object.defineProperty(iframe, 'contentWindow', { value: { postMessage: vi.fn() }, configurable: true })
    const post = vi.spyOn(iframe.contentWindow!, 'postMessage').mockImplementation(() => {})
    window.dispatchEvent(
      new MessageEvent('message', {
        source: iframe.contentWindow,
        data: { type: 'portfolio-rules:ready' },
      }),
    )
    expect(post).toHaveBeenLastCalledWith(expect.objectContaining({ engine: 'target_weight' }), '*')
    expect(wrapper.props('engine')).toBe('slot_broker')
    wrapper.unmount()
  })

  it('closes when Escape is forwarded by the sandbox frame and ignores other senders', async () => {
    const { wrapper, message } = await openDemo()
    message({ type: 'portfolio-rules:close' }, window)
    await flushPromises()
    expect(document.querySelector('.portfolio-demo-dialog')).not.toBeNull()
    message({ type: 'portfolio-rules:close' })
    await flushPromises()
    expect(document.querySelector('.portfolio-demo-dialog')).toBeNull()
    expect(document.body.style.overflow).toBe('')
    expect(document.activeElement).toBe(wrapper.get('button').element)
    wrapper.unmount()
  })
})
