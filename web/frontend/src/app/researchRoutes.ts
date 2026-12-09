export type Workspace = 'strategies' | 'factors'
export type ResearchRoute =
  | { workspace: 'strategies'; view: 'overview' }
  | { workspace: 'strategies'; view: 'catalog' }
  | { workspace: 'strategies'; view: 'detail'; name: string; returnTo: string | null }
  | { workspace: 'strategies'; view: 'compare'; names: string[]; returnTo: string | null }
  | { workspace: 'factors'; view: 'catalog' }
  | { workspace: 'factors'; view: 'detail'; name: string; returnTo: string | null }
  | { workspace: 'factors'; view: 'compare'; names: string[]; returnTo: string | null }
  | { workspace: 'strategies'; view: 'admin' }
  | { workspace: 'strategies'; view: 'codex' }

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

export function uniqueNames(search: string): string[] {
  const params = new URLSearchParams(search)
  return params
    .getAll('names')
    .flatMap((value) => value.split(','))
    .map((value) => value.trim())
    .filter((value, index, values) => value && values.indexOf(value) === index)
    .slice(0, 4)
}

export function resolveResearchRoute(pathname: string, search = ''): ResearchRoute {
  if (pathname === '/') {
    const params = new URLSearchParams(search)
    const catalogKeys = [
      'q',
      'family',
      'status',
      'style',
      'portfolio',
      'evaluation_window',
      'sort',
      'page',
      'size',
      'view',
      'favorites',
    ]
    return { workspace: 'strategies', view: catalogKeys.some((key) => params.has(key)) ? 'catalog' : 'overview' }
  }
  if (/^\/(?:strategy-production|codex)\/?$/.test(pathname)) return { workspace: 'strategies', view: 'codex' }
  if (/^\/strategies\/compare\/?$/.test(pathname)) {
    return {
      workspace: 'strategies',
      view: 'compare',
      names: uniqueNames(search),
      returnTo: new URLSearchParams(search).get('returnTo'),
    }
  }
  const strategyMatch = pathname.match(/^\/strategies\/([^/]+)\/?$/)
  if (strategyMatch?.[1])
    return {
      workspace: 'strategies',
      view: 'detail',
      name: safeDecode(strategyMatch[1]),
      returnTo: new URLSearchParams(search).get('returnTo'),
    }
  if (/^\/factors\/compare\/?$/.test(pathname)) {
    return {
      workspace: 'factors',
      view: 'compare',
      names: uniqueNames(search),
      returnTo: new URLSearchParams(search).get('returnTo'),
    }
  }
  const factorMatch = pathname.match(/^\/factors\/([^/]+)\/?$/)
  if (factorMatch?.[1]) {
    return {
      workspace: 'factors',
      view: 'detail',
      name: safeDecode(factorMatch[1]),
      returnTo: new URLSearchParams(search).get('returnTo'),
    }
  }
  if (/^\/factors\/?$/.test(pathname)) return { workspace: 'factors', view: 'catalog' }
  if (/^\/admin\/?$/.test(pathname)) return { workspace: 'strategies', view: 'admin' }
  return { workspace: 'strategies', view: 'catalog' }
}

export function safeWorkspaceReturnTarget(rawTarget: string | null, workspace: Workspace): string | null {
  if (!rawTarget) return null
  try {
    const target = new URL(rawTarget, window.location.origin)
    if (target.origin !== window.location.origin) return null
    const allowed = workspace === 'factors' ? /^\/factors(?:\/compare)?\/?$/ : /^(?:\/|\/strategies(?:\/compare)?\/?)$/
    if (!allowed.test(target.pathname)) return null
    return `${target.pathname}${target.search}${target.hash}`
  } catch {
    return null
  }
}

export function isResearchPath(pathname: string): boolean {
  return (
    pathname === '/' ||
    /^\/(?:strategies|factors)(?:\/|$)/.test(pathname) ||
    /^\/(?:admin|strategy-production|codex)\/?$/.test(pathname)
  )
}
