import { beforeEach, describe, expect, it } from 'vitest'
import { storeAdminToken } from './admin-auth'
import { readStoredCodexToken, storeCodexToken, withCodexToken } from './codex-auth'

beforeEach(() => window.sessionStorage.clear())

describe('Codex user credentials', () => {
  it('keeps user credentials separate from the maintenance token', () => {
    storeAdminToken('operator-token')
    storeCodexToken('user-token')
    expect(readStoredCodexToken()).toBe('user-token')
    expect(withCodexToken({ Accept: 'application/json' })).toEqual({
      Accept: 'application/json',
      Authorization: 'Bearer user-token',
    })
  })

  it('preserves explicit operator access when no user credential is selected', () => {
    storeAdminToken('operator-token')
    storeCodexToken('')
    expect(withCodexToken({})).toEqual({ 'X-Web-Admin-Token': 'operator-token' })
  })
})
