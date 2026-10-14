import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import PortfolioExplanationDialog from './PortfolioExplanationDialog.vue'
import { portfolioExplanations } from './portfolioExplanation'

const engines = Object.keys(portfolioExplanations).map((id) => ({
  id,
  label: id,
  modes: id === 'fixed_rebalance' ? ['curve'] : ['curve', 'assess'],
}))
let wrapper: ReturnType<typeof mount> | undefined
function open(selectedEngine = 'slot_broker', runMode = 'curve', selectionLocked = false) {
  wrapper = mount(PortfolioExplanationDialog, {
    attachTo: document.body,
    props: { open: true, selectedEngine, engines, runMode, selectionLocked },
    global: { stubs: { teleport: true } },
  })
  return wrapper
}
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  document.body.style.overflow = ''
})

describe('portfolio explanation animation', () => {
  it('starts at the selected engine and preserves actual holdings when execution is blocked', async () => {
    const dialog = open('target_weight')
    expect(dialog.get('select').element.value).toBe('target_weight')
    expect(dialog.text()).toContain('第 1 日收盘后')
    expect(dialog.text()).toContain('现金 100%')
    const next = dialog.findAll('button').find((button) => button.text().includes('下一步'))!
    for (let i = 0; i < 3; i++) await next.trigger('click')
    expect(dialog.text()).toContain('A 跌停未能减持')
    expect(dialog.get('.portfolio-weight-scene').text()).toContain('A 20%')
    expect(dialog.get('.portfolio-weight-scene').text()).toContain('A 40%')
  })

  it('plays to completion, supports seeking and cancels playback when the preview changes', async () => {
    vi.useFakeTimers()
    const dialog = open('broker')
    const play = () => dialog.get('.portfolio-playback button:first-child')
    await play().trigger('click')
    await vi.advanceTimersByTimeAsync(2400)
    expect(dialog.text()).toContain('第一组入场')
    await dialog.get('select').setValue('fixed_rebalance')
    await vi.advanceTimersByTimeAsync(4800)
    expect(dialog.text()).toContain('配置 · 目标权重固定')
    await play().trigger('click')
    await vi.advanceTimersByTimeAsync(12000)
    expect(dialog.text()).toContain('继续运行 · 目标保持不变')
    expect(play().text()).toContain('重新播放')
    await dialog.get('input[type="range"]').setValue('2')
    expect(dialog.text()).toContain('月中 · 市场价格改变')
    dialog.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('allows reading unsupported engines but only applies an available compatible selection', async () => {
    const dialog = open('slot', 'assess')
    const use = () => dialog.get('.portfolio-help-actions .dialog-primary')
    await dialog.get('select').setValue('fixed_rebalance')
    expect(dialog.text()).toContain('当前运行模式不支持')
    expect(use().attributes('disabled')).toBeDefined()
    await use().trigger('click')
    expect(dialog.emitted('select')).toBeUndefined()
    await dialog.get('select').setValue('broker')
    await use().trigger('click')
    expect(dialog.emitted('select')).toEqual([['broker']])
    await dialog.setProps({ selectionLocked: true })
    expect(use().attributes('disabled')).toBeDefined()
  })

  it('mounts the reviewed TopN animation for independent slots and disposes it when switching or closing', async () => {
    vi.useFakeTimers()
    const dialog = open()
    expect(dialog.get('#capital-svg').attributes('data-step')).toBe('0')
    expect(dialog.text()).toContain('每日 TopN 与槽位资金')
    expect(dialog.text()).toContain('真实代码')
    expect(dialog.find('.portfolio-playback').exists()).toBe(false)
    await dialog.get('#capital-play').trigger('click')
    await dialog.get('select').setValue('fixed_rebalance')
    expect(dialog.find('#capital-svg').exists()).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
    await dialog.get('select').setValue('slot')
    expect(dialog.get('#capital-svg').attributes('data-step')).toBe('0')
    await dialog.get('#capital-play').trigger('click')
    await dialog.setProps({ open: false })
    expect(dialog.find('#capital-svg').exists()).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('traps keyboard focus, closes on Escape and restores focus and page scrolling', async () => {
    const trigger = document.createElement('button')
    document.body.append(trigger)
    trigger.focus()
    document.body.style.overflow = 'auto'
    const dialog = open()
    await flushPromises()
    expect(document.body.style.overflow).toBe('hidden')
    expect(document.activeElement).toBe(dialog.get('select').element)
    const close = dialog.get<HTMLButtonElement>('button[aria-label="关闭组合方式说明"]')
    close.element.focus()
    await close.trigger('keydown', { key: 'Tab', shiftKey: true })
    expect(document.activeElement?.textContent).toContain('使用此组合方式')
    await dialog.get('[role="dialog"]').trigger('keydown', { key: 'Escape' })
    expect(dialog.emitted('close')).toHaveLength(1)
    await dialog.setProps({ open: false })
    expect(document.activeElement).toBe(trigger)
    expect(document.body.style.overflow).toBe('auto')
  })
})
