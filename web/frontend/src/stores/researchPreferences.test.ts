import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const KEY = 'jshs.research-preferences.v1'
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

beforeEach(() => {
  vi.resetModules()
  window.localStorage.clear()
})
afterEach(() => vi.unstubAllGlobals())

describe('research preferences', () => {
  it('saves, replaces and removes views when randomUUID is unavailable on HTTP', async () => {
    vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) })
    const { useResearchPreferences } = await import('./researchPreferences')
    const preferences = useResearchPreferences()
    preferences.saveView('filters', ' 趋势观察 ', { query: '趋势' })
    preferences.saveView('comparison', '动量与低波动', { names: 'alpha,beta' })
    const first = preferences.views.value.find((item) => item.kind === 'filters')!
    expect(first.id).toMatch(uuidPattern)
    expect(new Set(preferences.views.value.map((item) => item.id)).size).toBe(2)
    preferences.saveView('filters', '趋势观察', { query: '动量' })
    expect(preferences.views.value).toHaveLength(2)
    expect(preferences.views.value[0]).toEqual({ ...first, values: { query: '动量' } })
    expect(JSON.parse(window.localStorage.getItem(KEY)!).views).toEqual(preferences.views.value)
    preferences.removeView(first.id)
    expect(preferences.views.value.map((item) => item.kind)).toEqual(['comparison'])
  })

  it('retains current favorites and views when another component mounts after storage fills up', async () => {
    window.localStorage.setItem(KEY, JSON.stringify({ favorites: ['old'], views: [] }))
    const { useResearchPreferences } = await import('./researchPreferences')
    const first = useResearchPreferences()
    const storage = window.localStorage
    vi.stubGlobal('localStorage', {
      getItem: storage.getItem.bind(storage),
      clear: storage.clear.bind(storage),
      setItem: () => {
        throw new DOMException('Storage full', 'QuotaExceededError')
      },
    })
    first.toggleFavorite('new')
    first.saveView('filters', '观察', { query: '趋势' })
    const second = useResearchPreferences()
    expect(second.favorites.value).toEqual(['old', 'new'])
    expect(second.views.value[0]?.title).toBe('观察')
    expect(second.feedback.value).toContain('浏览器无法保存偏好')
    second.toggleFavorite('old')
    expect(first.favorites.value).toEqual(['new'])
  })

  it('recovers from malformed saved data and shares new preferences across consumers', async () => {
    window.localStorage.setItem(KEY, '{broken')
    const { useResearchPreferences } = await import('./researchPreferences')
    const first = useResearchPreferences()
    expect(first.favorites.value).toEqual([])
    expect(first.views.value).toEqual([])
    first.toggleFavorite('alpha')
    const second = useResearchPreferences()
    expect(second.favorites.value).toEqual(['alpha'])
  })
})
