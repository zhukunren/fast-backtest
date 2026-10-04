import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

export type FactorSortMode = 'rank_ic' | 'rank_ic_ir' | 'long_short' | 'coverage' | 'updated'

const VALID_SORTS = new Set<FactorSortMode>(['rank_ic', 'rank_ic_ir', 'long_short', 'coverage', 'updated'])

function readState() {
  const params = new URLSearchParams(window.location.search)
  const sort = params.get('sort') as FactorSortMode | null
  return {
    query: params.get('q') || '',
    family: params.get('family') || 'all',
    status: params.get('status') || 'all',
    evidence: params.get('evidence') || 'all',
    horizon: params.get('horizon') || 'all',
    neutralization: params.get('neutralization') || 'all',
    sort: sort && VALID_SORTS.has(sort) ? sort : 'rank_ic',
  }
}

function setOptional(params: URLSearchParams, key: string, value: string, fallback = 'all') {
  if (!value || value === fallback) params.delete(key)
  else params.set(key, value)
}

export function useFactorQueryState() {
  const initial = readState()
  const searchQuery = ref(initial.query)
  const family = ref(initial.family)
  const status = ref(initial.status)
  const evidence = ref(initial.evidence)
  const horizon = ref(initial.horizon)
  const neutralization = ref(initial.neutralization)
  const sort = ref<FactorSortMode>(initial.sort)
  let fromHistory = false

  function writeState() {
    if (fromHistory || window.location.pathname !== '/factors') return
    const url = new URL(window.location.href)
    setOptional(url.searchParams, 'q', searchQuery.value.trim(), '')
    setOptional(url.searchParams, 'family', family.value)
    setOptional(url.searchParams, 'status', status.value)
    setOptional(url.searchParams, 'evidence', evidence.value)
    setOptional(url.searchParams, 'horizon', horizon.value)
    setOptional(url.searchParams, 'neutralization', neutralization.value)
    setOptional(url.searchParams, 'sort', sort.value, 'rank_ic')
    window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`)
  }

  function readHistory() {
    if (window.location.pathname !== '/factors') return
    const state = readState()
    fromHistory = true
    searchQuery.value = state.query
    family.value = state.family
    status.value = state.status
    evidence.value = state.evidence
    horizon.value = state.horizon
    neutralization.value = state.neutralization
    sort.value = state.sort
    queueMicrotask(() => {
      fromHistory = false
    })
  }

  function reset() {
    searchQuery.value = ''
    family.value = 'all'
    status.value = 'all'
    evidence.value = 'all'
    horizon.value = 'all'
    neutralization.value = 'all'
  }

  watch([searchQuery, family, status, evidence, horizon, neutralization, sort], writeState)
  onMounted(() => window.addEventListener('popstate', readHistory))
  onBeforeUnmount(() => window.removeEventListener('popstate', readHistory))

  return { searchQuery, family, status, evidence, horizon, neutralization, sort, reset }
}
