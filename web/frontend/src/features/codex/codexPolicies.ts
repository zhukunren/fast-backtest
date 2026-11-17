import type { Run } from './codexTypes'

export type InputKind = 'single' | 'slots' | 'fixed_weights' | 'target_weights'
export type DemoKind = 'slots' | 'fixed_weights' | 'target_weights'
export interface InputPolicy {
  input_kind: InputKind
  requires_model: boolean
  panel_debug: boolean
  win_rate_target: boolean
  default_iterations: number
  max_iterations: number
  default_frequency: string | null
  frequencies: { id: string; label: string }[]
  demo_kind: DemoKind | null
}
export interface Capability {
  id: string
  label: string
  description: string
  modes?: string[]
  selectable?: boolean
  profiles?: Record<string, InputPolicy>
  input_policy?: InputPolicy
}
export interface Capabilities {
  engines: Capability[]
  modes: Capability[]
}

export function policyForRequest(request: Run['request'], capabilities: Capabilities): InputPolicy | undefined {
  const mode = request.run_mode || 'curve'
  return mode === 'single'
    ? capabilities.modes.find((item) => item.id === mode)?.input_policy
    : capabilities.engines.find((item) => item.id === (request.portfolio_engine || 'slot_broker'))?.profiles?.[mode]
}

export function runPresentation(request: Run['request'], policy?: InputPolicy) {
  // Historical presets may no longer be advertised. Their saved fields still describe the inputs.
  let kind: InputKind | undefined = policy?.input_kind
  if (request.run_mode === 'single') kind = 'single'
  else if (!kind) {
    if (request.target_weights && Object.keys(request.target_weights).length) kind = 'fixed_weights'
    else if (request.target_exposure != null || request.max_positions != null) kind = 'target_weights'
    else if (request.portfolio_num_j != null || request.portfolio_num_i != null) kind = 'slots'
  }
  return {
    kind,
    requiresModel: policy?.requires_model ?? (kind === 'fixed_weights' ? false : kind ? true : undefined),
    showWinRate: kind !== 'single' && (policy?.win_rate_target ?? (kind === 'slots' || kind === 'target_weights')),
  }
}
