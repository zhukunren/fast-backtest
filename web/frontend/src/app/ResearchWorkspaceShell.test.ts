import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../features/overview/ResearchOverviewPage.vue', () => ({
  __esModule: true,
  default: { template: '<section data-page="research-overview" />' },
}))
vi.mock('../features/catalog/StrategyLibraryPage.vue', () => ({
  default: { template: '<section data-page="strategy-catalog"><a href="/factors">factors</a></section>' },
}))
vi.mock('../features/detail/StrategyDetailPage.vue', () => ({
  __esModule: true,
  default: {
    name: 'StrategyDetailStub',
    props: ['name'],
    template: '<section data-page="strategy-detail" :data-name="name" />',
  },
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
  default: {
    name: 'FactorDetailStub',
    props: ['name'],
    template: '<section data-page="factor-detail" :data-name="name" />',
  },
}))
vi.mock('../features/factors/FactorComparePage.vue', () => ({
  __esModule: true,
  default: { props: ['names'], template: '<section data-page="factor-compare" :data-names="names.join(\',\')" />' },
}))
vi.mock('../features/admin/AdminPage.vue', () => ({
  __esModule: true,
  default: { template: '<section data-page="admin" />' },
}))
vi.mock('../features/codex/CodexPage.vue', () => ({
  __esModule: true,
  default: { template: '<section data-page="strategy-production" />' },
}))

import ResearchWorkspaceShell from './ResearchWorkspaceShell.vue'
import { isResearchPath, resolveResearchRoute, safeWorkspaceReturnTarget } from './researchRoutes'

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
  it('navigates between the overview and catalog and restores legacy catalog bookmarks', async () => {
    const wrapper = await mountAt('/')
    expect(wrapper.find('[data-page="research-overview"]').exists()).toBe(true)
    expect(wrapper.get('.research-workspace-switch a[href="/"]').attributes('aria-current')).toBe('page')
    await wrapper.get('.research-workspace-switch a[href="/strategies"]').trigger('click', { button: 0 })
    await flushPromises()
    expect(wrapper.find('[data-page="strategy-catalog"]').exists()).toBe(true)
    window.history.pushState({}, '', '/?q=trend&view=table')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(window.location.pathname + window.location.search).toBe('/strategies?q=trend&view=table')
    expect(wrapper.find('[data-page="strategy-catalog"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('opens strategy production at its neutral address and preserves legacy deep-link state', async () => {
    const wrapper = await mountAt('/codex/?portfolio_demo=fixed_rebalance#rules')
    expect(wrapper.find('[data-page="strategy-production"]').exists()).toBe(true)
    expect(window.location.pathname).toBe('/strategy-production')
    expect(window.location.search).toBe('?portfolio_demo=fixed_rebalance')
    expect(window.location.hash).toBe('#rules')
    expect(document.title).toBe('策略生产 | 东吴证券')
    expect(wrapper.get('a[href="/strategy-production"]').attributes('aria-current')).toBe('page')
    expect(isResearchPath('/strategy-production')).toBe(true)
    expect(resolveResearchRoute('/strategy-production/')).toEqual({ workspace: 'strategies', view: 'codex' })
    wrapper.unmount()
  })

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

  it('shows the loaded detail title, preserves catalog filters and rejects a late title from another strategy', async () => {
    const wrapper = await mountAt('/strategies/alpha?returnTo=%2Fstrategies%3Fq%3Dtrend')
    const detail = wrapper.getComponent({ name: 'StrategyDetailStub' })
    detail.vm.$emit('page-title', { name: 'alpha', title: '趋势策略' })
    await flushPromises()
    expect(wrapper.get('.repository-breadcrumb [aria-current="page"]').text()).toBe('趋势策略')
    expect(wrapper.get('.repository-breadcrumb a').attributes('href')).toBe('/strategies?q=trend')
    expect(document.title).toBe('趋势策略 | 东吴证券')

    window.history.pushState({}, '', '/strategies/beta')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    detail.vm.$emit('page-title', { name: 'alpha', title: '过期标题' })
    await flushPromises()
    expect(wrapper.get('.repository-breadcrumb [aria-current="page"]').text()).toBe('策略详情')
    expect(document.title).toBe('策略回测结果 | 东吴证券')
    wrapper.unmount()
  })

  it('identifies comparison and factor detail routes in breadcrumbs', async () => {
    const wrapper = await mountAt('/factors/compare?names=a,b')
    expect(wrapper.get('.repository-breadcrumb [aria-current="page"]').text()).toBe('因子对比')
    window.history.pushState({}, '', '/factors/a?returnTo=%2Fstrategies')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    wrapper.getComponent({ name: 'FactorDetailStub' }).vm.$emit('page-title', { name: 'a', title: 'M5' })
    await flushPromises()
    expect(wrapper.get('.repository-breadcrumb [aria-current="page"]').text()).toBe('M5')
    expect(wrapper.get('.repository-breadcrumb a').attributes('href')).toBe('/factors')
    wrapper.unmount()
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
