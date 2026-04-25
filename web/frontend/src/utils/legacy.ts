const DEFAULT_FLASK_ORIGIN = 'http://127.0.0.1:5000'

function trimTrailingSlash(value: string): string {
  return value.replace(/\/+$/, '')
}

export function resolveLegacyOrigin(): string {
  const envTarget = String(import.meta.env.VITE_DEV_PROXY_TARGET || '').trim()
  if (envTarget) return trimTrailingSlash(envTarget)
  if (window.location.port === '5173') return DEFAULT_FLASK_ORIGIN
  return trimTrailingSlash(window.location.origin)
}

export function hasSeparateLegacyOrigin(): boolean {
  return resolveLegacyOrigin() !== trimTrailingSlash(window.location.origin)
}

export function buildLegacyCompareUrl(names: string[]): string {
  const params = new URLSearchParams()
  params.set('names', names.join(','))
  params.set('legacy', '1')
  return `${resolveLegacyOrigin()}/compare?${params.toString()}`
}

export function buildLegacyDetailUrl(name: string): string {
  const params = new URLSearchParams()
  params.set('legacy', '1')
  return `${resolveLegacyOrigin()}/strategy/${encodeURIComponent(name)}?${params.toString()}`
}
