import { getJson, postJson } from './http'
import type {
  FactorCatalogResponse,
  FactorCompareResponse,
  FactorDailyIcPayload,
  FactorDetailResponse,
  FactorExposurePayload,
  FactorLayersPayload,
  ResearchTask,
} from '../types/factors'

export function fetchFactorCatalog(signal?: AbortSignal): Promise<FactorCatalogResponse> {
  return getJson<FactorCatalogResponse>('/api/factors', signal)
}

export function fetchFactorDetail(name: string): Promise<FactorDetailResponse> {
  return getJson<FactorDetailResponse>(`/api/factors/${encodeURIComponent(name)}`)
}

function generationQuery(generation?: string): string {
  return generation ? `?generation=${encodeURIComponent(generation)}` : ''
}

export function fetchFactorDailyIc(name: string, generation?: string): Promise<FactorDailyIcPayload> {
  return getJson<FactorDailyIcPayload>(`/api/factors/${encodeURIComponent(name)}/ic${generationQuery(generation)}`)
}

export function fetchFactorLayers(name: string, generation?: string): Promise<FactorLayersPayload> {
  return getJson<FactorLayersPayload>(`/api/factors/${encodeURIComponent(name)}/layers${generationQuery(generation)}`)
}

export function fetchFactorExposures(name: string, generation?: string): Promise<FactorExposurePayload> {
  return getJson<FactorExposurePayload>(
    `/api/factors/${encodeURIComponent(name)}/exposures${generationQuery(generation)}`,
  )
}

export function fetchFactorCompare(names: string[]): Promise<FactorCompareResponse> {
  return getJson<FactorCompareResponse>(`/api/factors/compare?names=${encodeURIComponent(names.join(','))}`)
}

export function submitFactorRun(targetNames: string[], runContractHash = '') {
  return postJson<ResearchTask>(
    '/api/factor-runs',
    { target_names: targetNames, run_contract_hash: runContractHash },
    true,
  )
}

export function fetchResearchTask(taskId: string, signal?: AbortSignal): Promise<ResearchTask> {
  return getJson<ResearchTask>(`/api/tasks/${encodeURIComponent(taskId)}`, signal, true)
}

export function cancelResearchTask(taskId: string, reason = 'cancelled') {
  return postJson<ResearchTask>(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, { reason }, true)
}
