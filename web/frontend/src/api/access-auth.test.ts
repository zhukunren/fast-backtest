import { afterEach, describe, expect, it, vi } from 'vitest'
import { readStoredAccessToken, storeAccessToken, withAccessToken } from './access-auth'
import { readStoredAdminToken, storeAdminToken, withAdminToken } from './admin-auth'
import { deleteJson, getJson, postJson } from './http'

afterEach(() => {
  window.sessionStorage.clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('separate access and administration credentials', () => {
  it('keeps access authentication separate from administration', () => {
    storeAdminToken('admin-secret')
    storeAccessToken('access-secret')
    expect(readStoredAdminToken()).toBe('admin-secret')
    expect(readStoredAccessToken()).toBe('access-secret')
    expect(withAccessToken({})).toEqual({ 'X-Web-Access-Token': 'access-secret' })
    expect(withAdminToken({})).toEqual({ 'X-Web-Admin-Token': 'admin-secret' })
    storeAccessToken('')
    expect(readStoredAccessToken()).toBe('')
    expect(readStoredAdminToken()).toBe('admin-secret')
    expect(withAccessToken({})).toEqual({ 'X-Web-Admin-Token': 'admin-secret' })
    storeAdminToken('')
    storeAccessToken('access-secret')
    expect(withAdminToken({})).toEqual({})
  })

  it('authenticates sensitive reads, submissions and deletion with the access token', async () => {
    storeAccessToken('access-secret')
    const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await getJson('/api/codex/runs', undefined, true)
    await postJson('/api/strategy-runs', {}, true)
    await deleteJson('/api/codex/runs/id', true)
    for (const [, options] of vi.mocked(fetch).mock.calls) {
      expect(options?.headers).toHaveProperty('X-Web-Access-Token', 'access-secret')
      expect(options?.headers).not.toHaveProperty('X-Web-Admin-Token')
    }
  })

  it('tolerates unavailable browser storage', () => {
    vi.spyOn(window.sessionStorage, 'getItem').mockImplementation(() => {
      throw new Error('unavailable')
    })
    expect(readStoredAccessToken()).toBe('')
    vi.spyOn(window.sessionStorage, 'setItem').mockImplementation(() => {
      throw new Error('unavailable')
    })
    expect(() => storeAccessToken('access-secret')).not.toThrow()
  })
})
