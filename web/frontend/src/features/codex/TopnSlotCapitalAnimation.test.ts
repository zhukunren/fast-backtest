import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import TopnSlotCapitalAnimation from './TopnSlotCapitalAnimation.vue'

describe('reviewed TopN slot capital animation', () => {
  it('keeps the close plan as cash, then buys it at the next trading open with fresh unranked candidates', async () => {
    const animation = mount(TopnSlotCapitalAnimation)
    await animation.get('#capital-scrub').setValue('6')
    expect(animation.get('#capital-date').text()).toBe('2025-05-16 周五')
    expect(animation.get('[data-slot="1"]').attributes()).toMatchObject({
      'data-holding': '',
      'data-pending': '600519.SH',
      'data-cash': '25',
    })
    await animation.get('#capital-scrub').setValue('7')
    expect(animation.get('#capital-date').text()).toBe('2025-05-19 周一')
    expect(animation.get('#capital-time').text()).toContain('09:30')
    expect(animation.get('[data-slot="1"]').attributes()).toMatchObject({
      'data-holding': '600519.SH',
      'data-pending': '',
      'data-cash': '0',
    })
    expect(animation.find('[data-candidate="601318.SH"]').exists()).toBe(true)
    expect(animation.find('[data-candidate="600519.SH"]').exists()).toBe(false)
    expect(animation.findAll('.capital-score').every((score) => score.text() === '—')).toBe(true)
    expect(animation.text()).toContain('05-16')
  })

  it('retains a limit-down holding, moves a successful sale out, and reuses that slot cash without equalizing', async () => {
    vi.useFakeTimers()
    const animation = mount(TopnSlotCapitalAnimation)
    await animation.get('#capital-scrub').setValue('11')
    expect(animation.text()).toContain('跌停，无法卖出')
    expect(animation.get('[data-slot="2"]').attributes()).toMatchObject({
      'data-holding': '000858.SZ',
      'data-equity': '20.25',
      'data-cash': '0',
    })
    expect(animation.find('[data-moving-stock]').exists()).toBe(false)
    await animation.get('#capital-scrub').setValue('12')
    const areaBefore = animation.get('[data-slot="2"] [data-asset-rect]').attributes('data-asset-area')
    await animation.get('#capital-next').trigger('click')
    expect(animation.get('[data-moving-stock="000858.SZ"]').attributes('data-motion')).toBe('exit')
    expect(animation.get('[data-slot="2"]').attributes('data-cash')).toBe('0')
    await vi.advanceTimersByTimeAsync(1600)
    expect(animation.get('#capital-time').text()).toContain('15:00')
    expect(animation.get('[data-slot="2"]').attributes()).toMatchObject({
      'data-holding': '',
      'data-equity': '20.25',
      'data-cash': '20.25',
    })
    expect(animation.get('[data-slot="2"] [data-asset-rect]').attributes('data-asset-area')).toBe(areaBefore)
    expect(animation.find('[data-moving-stock]').exists()).toBe(false)
    await animation.get('#capital-scrub').setValue('14')
    expect(animation.get('[data-slot="2"]').attributes()).toMatchObject({
      'data-holding': '',
      'data-pending': '601012.SH',
      'data-cash': '20.25',
    })
    await animation.get('#capital-scrub').setValue('15')
    expect(animation.get('#capital-date').text()).toContain('2025-05-22')
    expect(animation.get('[data-slot="2"]').attributes()).toMatchObject({
      'data-holding': '601012.SH',
      'data-equity': '20.25',
      'data-cash': '0',
    })
    expect(Number(animation.get('#capital-svg').attributes('data-average'))).toBeCloseTo(26.5625)
    const areaPerUnit = animation
      .findAll('[data-slot]')
      .map(
        (slot) =>
          Number(slot.get('[data-asset-rect]').attributes('data-asset-area')) / Number(slot.attributes('data-equity')),
      )
    areaPerUnit.forEach((area) => expect(area).toBeCloseTo(areaPerUnit[0]!))
  })

  it('pauses the current motion and removes all playback callbacks on unmount', async () => {
    vi.useFakeTimers()
    const animation = mount(TopnSlotCapitalAnimation)
    await animation.get('#capital-scrub').setValue('2')
    await animation.get('#capital-play').trigger('click')
    await vi.advanceTimersByTimeAsync(400)
    await animation.get('#capital-play').trigger('click')
    const position = animation.get('[data-moving-stock]').attributes('transform')
    await vi.advanceTimersByTimeAsync(3000)
    expect(animation.get('[data-moving-stock]').attributes('transform')).toBe(position)
    await animation.get('#capital-play').trigger('click')
    await vi.advanceTimersByTimeAsync(1200)
    expect(animation.get('[data-slot="1"]').attributes('data-pending')).toBe('600519.SH')
    animation.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
