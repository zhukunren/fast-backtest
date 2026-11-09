import { withAccessToken } from './access-auth'

export const CODEX_TOKEN_STORAGE_KEY = 'strategy-production:user-token'

export function readStoredCodexToken(): string {
  try {
    return window.sessionStorage.getItem(CODEX_TOKEN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function storeCodexToken(value: string): void {
  try {
    if (value) window.sessionStorage.setItem(CODEX_TOKEN_STORAGE_KEY, value)
    else window.sessionStorage.removeItem(CODEX_TOKEN_STORAGE_KEY)
  } catch {
    // The current browser session may prohibit persistent storage.
  }
}

export function withCodexToken(headers: Record<string, string>): Record<string, string> {
  const token = readStoredCodexToken()
  return token ? { ...headers, Authorization: `Bearer ${token}` } : withAccessToken(headers)
}
