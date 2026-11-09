import { withAdminToken } from './admin-auth'

export const ACCESS_TOKEN_STORAGE_KEY = 'strategy-library:access-token'

export function readStoredAccessToken(): string {
  try {
    return window.sessionStorage.getItem(ACCESS_TOKEN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function storeAccessToken(value: string): void {
  try {
    if (value) window.sessionStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, value)
    else window.sessionStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY)
  } catch {
    // Session persistence is optional in restricted browser contexts.
  }
}

export function withAccessToken(headers: Record<string, string>): Record<string, string> {
  const token = readStoredAccessToken()
  return token ? { ...headers, 'X-Web-Access-Token': token } : withAdminToken(headers)
}
