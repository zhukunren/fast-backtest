import { beforeEach, describe, expect, it, vi } from 'vitest'

const http = vi.hoisted(() => ({ getJson: vi.fn(), postJson: vi.fn() }))
vi.mock('./http', () => http)

import {
  cancelResearchTask,
  fetchFactorCatalog,
  fetchFactorCompare,
  fetchFactorDailyIc,
  fetchFactorDetail,
  fetchFactorExposures,
  fetchFactorLayers,
  fetchResearchTask,
  submitFactorRun,
} from './factors'

beforeEach(() => vi.clearAllMocks())

describe('factor API endpoints', () => {
  it('pins lazy resources to the selected generation', () => {
    fetchFactorDailyIc('alpha', 'generation 1')
    fetchFactorLayers('alpha', 'generation 1')
    fetchFactorExposures('alpha', 'generation 1')
    expect(http.getJson.mock.calls.map((call) => call[0])).toEqual([
      '/api/factors/alpha/ic?generation=generation%201',
      '/api/factors/alpha/layers?generation=generation%201',
      '/api/factors/alpha/exposures?generation=generation%201',
    ])
  })

  it('keeps factor detail resources on separate endpoints', () => {
    fetchFactorCatalog()
    fetchFactorDetail('alpha beta')
    fetchFactorDailyIc('alpha beta')
    fetchFactorLayers('alpha beta')
    fetchFactorExposures('alpha beta')
    expect(http.getJson.mock.calls.map((call) => call[0])).toEqual([
      '/api/factors',
      '/api/factors/alpha%20beta',
      '/api/factors/alpha%20beta/ic',
      '/api/factors/alpha%20beta/layers',
      '/api/factors/alpha%20beta/exposures',
    ])
  })

  it('uses typed run and task URLs', () => {
    submitFactorRun(['a', 'b'], 'hash')
    fetchResearchTask('task/1')
    cancelResearchTask('task/1', 'stop')
    fetchFactorCompare(['a', 'b'])
    expect(http.postJson).toHaveBeenNthCalledWith(
      1,
      '/api/factor-runs',
      { target_names: ['a', 'b'], run_contract_hash: 'hash' },
      true,
    )
    expect(http.getJson).toHaveBeenNthCalledWith(1, '/api/tasks/task%2F1', undefined, true)
    expect(http.postJson).toHaveBeenNthCalledWith(2, '/api/tasks/task%2F1/cancel', { reason: 'stop' }, true)
    expect(http.getJson).toHaveBeenNthCalledWith(2, '/api/factors/compare?names=a%2Cb')
  })
})
