import { readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { expect, it } from 'vitest'

const directory = resolve(import.meta.dirname, '../public/portfolio-rules')
const html = readFileSync(join(directory, 'index.html'), 'utf8')

async function openDemo() {
  const template = document.createElement('template')
  template.innerHTML = html
  document.body.append(template.content.querySelector('#capital-comparison'))
  for (const script of template.content.querySelectorAll('script[src]')) {
    await import(/* @vite-ignore */ pathToFileURL(join(directory, script.getAttribute('src'))).href)
  }
}

function element(selector) {
  return document.querySelector(selector)
}

function seek(slider, step) {
  const input = element(slider)
  input.value = String(step)
  input.dispatchEvent(new Event('input'))
}

it('shows the executed holdings and available cash when switching between the three portfolio demos', async () => {
  await openDemo()
  element('[data-capital-mode="slot_broker"]').click()
  const slot = (n) => {
    const group = element(`#capital-svg [data-slot="${n}"]`)
    return {
      cash: group.getAttribute('data-cash'),
      equity: group.getAttribute('data-equity'),
      holding: group.getAttribute('data-holding'),
      pending: group.getAttribute('data-pending'),
    }
  }

  seek('#capital-scrub', 4)
  expect(element('#capital-svg').dataset).toMatchObject({ date: '2025-05-16', time: '15:00' })
  expect(slot(2)).toMatchObject({ pending: '000858.SZ', holding: '', cash: '25' })
  seek('#capital-scrub', 7)
  expect(element('#capital-svg').dataset).toMatchObject({ date: '2025-05-19', time: '09:30' })
  expect(slot(2)).toMatchObject({ pending: '', holding: '000858.SZ', cash: '0' })
  expect(slot(3)).toMatchObject({ holding: '', cash: '25' })
  seek('#capital-scrub', 11)
  expect(slot(3)).toMatchObject({ pending: '601318.SH', holding: '', cash: '25' })
  seek('#capital-scrub', 14)
  expect(element('#capital-svg').dataset).toMatchObject({ date: '2025-05-20', time: '09:30' })
  expect(slot(3)).toMatchObject({ pending: '', holding: '601318.SH', cash: '0' })

  seek('#capital-scrub', 17)
  expect(slot(2)).toMatchObject({ holding: '000858.SZ', equity: '20.25', cash: '0' })
  seek('#capital-scrub', 19)
  expect(slot(2)).toMatchObject({ holding: '', cash: '20.25' })
  seek('#capital-scrub', 22)
  expect(slot(2)).toMatchObject({ holding: '601012.SH', equity: '20.25', cash: '0' })

  element('[data-capital-mode="fixed_rebalance"]').click()
  expect(element('[data-capital-panel="fixed_rebalance"]').hidden).toBe(false)
  seek('#fixed-scrub', 6)
  expect(element('#fixed-svg [data-asset="600519.SH"]').dataset).toMatchObject({ equity: '27.5', target: '25' })
  seek('#fixed-scrub', 12)
  expect(element('#fixed-svg [data-asset="600519.SH"]').dataset).toMatchObject({ equity: '25.5625', weight: '0.25' })

  element('[data-capital-mode="target_weight"]').click()
  expect(element('[data-capital-panel="target_weight"]').hidden).toBe(false)
  seek('#tw-scrub', 10)
  expect(element('#tw-svg [data-asset="600519.SH"]').dataset).toMatchObject({ equity: '40', target: '15' })
  expect(element('#tw-svg [data-asset="cash"]').dataset).toMatchObject({ equity: '5', target: '30' })
})
