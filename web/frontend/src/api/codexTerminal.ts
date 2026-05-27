import { getJson, postJson } from './http'

export interface CodexTerminalStatus {
  ok: boolean
  bridge: {
    enabled: boolean
    mode: string
    description: string
  }
  codex: {
    available: boolean
    path: string
    version: string
    error: string
  }
  transport: {
    available: boolean
    kind: string
    reason: string
    websocket_url?: string
    health_url?: string
  }
  workspace: {
    default_cwd: string
    workspace_root: string
    strategy: string
    isolation: string
  }
  policy: {
    default_sandbox: string
    default_approval: string
    allowed_sandboxes: string[]
    allowed_approvals: string[]
    danger_full_access_allowed: boolean
    approval_never_allowed: boolean
  }
  sessions: {
    active_count: number
    known_count: number
  }
}

export interface CodexLaunchRequest {
  prompt?: string
  model?: string
  profile?: string
  profile_v2?: string
  sandbox?: string
  approval?: string
  no_alt_screen?: boolean
}

export interface CodexLaunchPlan {
  session_id: string
  cwd: string
  argv: string[]
  prompt: string
  sandbox: string
  approval: string
  model: string
  profile: string
  profile_v2: string
  no_alt_screen: boolean
  env_policy: {
    inherit_host_env: boolean
    passthrough: string[]
    notes: string
  }
  workspace?: {
    mode?: string
    path?: string
    created?: boolean
    isolation?: string
    branch?: string
  }
}

export interface CodexTerminalSession {
  session_id: string
  user_id?: string
  status: string
  created_at: string
  updated_at: string
  reason: string
  workspace_path?: string
  token_expires_at?: string
  launch_plan: CodexLaunchPlan
  terminal_token?: string
}

export interface CodexLaunchPlanResponse {
  ok: boolean
  launch_plan: CodexLaunchPlan
}

export interface CodexSessionListResponse {
  sessions: CodexTerminalSession[]
}

export interface CodexCreateSessionResponse {
  ok?: boolean
  session?: CodexTerminalSession
  error?: string
  message?: string
  detail?: {
    transport?: CodexTerminalStatus['transport']
    launch_plan?: CodexLaunchPlan
  }
}

export interface CodexTranscriptResponse {
  session_id: string
  path: string
  entries: Array<Record<string, unknown>>
}

export interface CodexCleanupResponse {
  ok: boolean
  apply: boolean
  candidates: Array<Record<string, unknown>>
  cleaned: Array<Record<string, unknown>>
  blocked: Array<Record<string, unknown>>
}

export interface CodexStrategySessionResponse extends CodexCreateSessionResponse {
  strategy?: string
  context_path?: string
}

export interface CodexLibraryImportRequest {
  name: string
  source_dir: string
  overwrite?: boolean
}

export interface CodexLibraryImportResponse {
  ok: boolean
  name: string
  strategy_dir: string
  copied: string[]
  cache_cleared: boolean
  error?: string
}

export function fetchCodexTerminalStatus() {
  return getJson<CodexTerminalStatus>('/api/codex-terminal/status')
}

export function fetchCodexTerminalSessions() {
  return getJson<CodexSessionListResponse>('/api/codex-terminal/sessions')
}

export function previewCodexLaunchPlan(payload: CodexLaunchRequest) {
  return postJson<CodexLaunchPlanResponse>('/api/codex-terminal/launch-plan', payload)
}

export function createCodexTerminalSession(payload: CodexLaunchRequest) {
  return postJson<CodexCreateSessionResponse>('/api/codex-terminal/sessions', payload)
}

export function createCodexStrategySession(name: string, payload: CodexLaunchRequest = {}) {
  return postJson<CodexStrategySessionResponse>(`/api/library/${encodeURIComponent(name)}/codex-session`, payload)
}

export function markCodexTerminalRunning(sessionId: string, pid: number | null) {
  return postJson<{ ok: boolean }>(`/api/codex-terminal/sessions/${encodeURIComponent(sessionId)}/running`, { pid })
}

export function markCodexTerminalExit(sessionId: string, exitCode: number | null, signal: string | number | null) {
  return postJson<{ ok: boolean }>(`/api/codex-terminal/sessions/${encodeURIComponent(sessionId)}/exit`, {
    exit_code: exitCode,
    signal,
  })
}

export function requestCodexTerminalKill(sessionId: string) {
  return postJson<{ ok: boolean }>(`/api/codex-terminal/sessions/${encodeURIComponent(sessionId)}/kill`, {})
}

export function issueCodexTerminalAttachToken(sessionId: string) {
  return postJson<CodexCreateSessionResponse>(`/api/codex-terminal/sessions/${encodeURIComponent(sessionId)}/attach-token`, {})
}

export function fetchCodexTerminalTranscript(sessionId: string, lines = 200) {
  return getJson<CodexTranscriptResponse>(
    `/api/codex-terminal/sessions/${encodeURIComponent(sessionId)}/transcript?lines=${encodeURIComponent(String(lines))}`,
  )
}

export function reconcileCodexTerminalSessions() {
  return postJson<{ ok: boolean; changed: CodexTerminalSession[]; active_sidecar_sessions: string[] }>(
    '/api/codex-terminal/reconcile',
    {},
  )
}

export function cleanupCodexTerminalSessions(apply = false) {
  return postJson<CodexCleanupResponse>('/api/codex-terminal/cleanup', { apply })
}

export function importCodexSessionStrategy(sessionId: string, payload: CodexLibraryImportRequest) {
  return postJson<CodexLibraryImportResponse>(
    `/api/codex-terminal/sessions/${encodeURIComponent(sessionId)}/library-import`,
    payload,
  )
}
