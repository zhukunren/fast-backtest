import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../features/catalog/StrategyLibraryPage.vue', () => ({
  default: { template: '<section data-page="strategy-catalog"><a href="/factors">factors</a></section>' },
}))
vi.mock('../features/detail/StrategyDetailPage.vue', () => ({
  __esModule: true,
  default: { props: ['name'], template: '<section data-page="strategy-detail" :data-name="name" />' },
}))
vi.mock('../features/compare/StrategyComparePage.vue', () => ({
  __esModule: true,
  default: { props: ['names'], template: '<section data-page="strategy-compare" :data-names="names.join(\',\')" />' },
}))
vi.mock('../features/factors/FactorLibraryPage.vue', () => ({
  default: {
    template:
      '<section data-page="factor-catalog"><a href="/strategies">strategies</a><a href="/factors/factor_a?returnTo=%2Ffactors">detail</a></section>',
  },
}))
vi.mock('../features/factors/FactorDetailPage.vue', () => ({
  __esModule: true,
  default: { props: ['name'], template: '<section data-page="factor-detail" :data-name="name" />' },
}))
vi.mock('../features/factors/FactorComparePage.vue', () => ({
  __esModule: true,
  default: { props: ['names'], template: '<section data-page="factor-compare" :data-names="names.join(\',\')" />' },
}))
vi.mock('../features/admin/AdminPage.vue', () => ({
  __esModule: true,
  default: { template: '<section data-page="admin" />' },
}))

import ResearchWorkspaceShell from './ResearchWorkspaceShell.vue'
import { resolveResearchRoute, safeWorkspaceReturnTarget } from './researchRoutes'

async function mountAt(url: string) {
  window.history.replaceState({}, '', url)
  const wrapper = mount(ResearchWorkspaceShell, { attachTo: document.body })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  window.history.replaceState({}, '', '/strategies')
  document.title = ''
})

describe('ResearchWorkspaceShell', () => {
  it('keeps factor and strategy routes in separate workspace navigation', async () => {
    const wrapper = await mountAt('/factors?status=Passed')
    expect(wrapper.find('[data-page="factor-catalog"]').exists()).toBe(true)
    expect(wrapper.get('a[href="/factors"]').attributes('aria-current')).toBe('page')
    expect(document.title).toBe('因子研究 | 东吴证券')

    await wrapper.get('[data-page="factor-catalog"] a[href="/strategies"]').trigger('click', { button: 0 })
    await flushPromises()
    expect(window.location.pathname).toBe('/strategies')
    expect(window.location.search).toBe('')
    expect(wrapper.find('[data-page="strategy-catalog"]').exists()).toBe(true)
  })

  it('routes detail and compare names without document reload', async () => {
    const wrapper = await mountAt('/factors/factor%20a?returnTo=%2Ffactors')
    expect(wrapper.get('[data-page="factor-detail"]').attributes('data-name')).toBe('factor a')
    window.history.pushState({}, '', '/factors/compare?names=a,b&names=b,c')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(wrapper.get('[data-page="factor-compare"]').attributes('data-names')).toBe('a,b,c')
  })

  it('does not intercept modified or cross-origin links', async () => {
    const wrapper = await mountAt('/strategies')
    const pushState = vi.spyOn(window.history, 'pushState')
    await wrapper.get('[data-page="strategy-catalog"] a').trigger('click', { button: 0, ctrlKey: true })
    expect(pushState).not.toHaveBeenCalled()
  })
})

describe('research route contracts', () => {
  it('uses strategy catalog as the candidate fallback', () => {
    expect(resolveResearchRoute('/unknown')).toEqual({ workspace: 'strategies', view: 'catalog' })
  })

  it('accepts return targets only inside the originating workspace', () => {
    expect(safeWorkspaceReturnTarget('/factors/compare?names=a,b', 'factors')).toBe('/factors/compare?names=a,b')
    expect(safeWorkspaceReturnTarget('/strategies/compare?names=a,b', 'factors')).toBeNull()
    expect(safeWorkspaceReturnTarget('https://example.test/factors', 'factors')).toBeNull()
  })
})
