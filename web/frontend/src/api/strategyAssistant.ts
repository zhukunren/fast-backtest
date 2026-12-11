import { withAdminToken } from './admin-auth'
import { getJson, HttpError, postJson } from './http'

export interface AssistantScope {
  strategy: string
  generation_id: string
  start: string
  end: string
  definition_only: boolean
  source_matches_run: boolean
  can_backtest: boolean
  evidence_limits: string[]
}
export interface AssistantMessage {
  id: string
  request_id?: string
  role: 'user' | 'assistant'
  text: string
  status: 'streaming' | 'complete' | 'error' | 'cancelled'
  activity?: string
  error?: string
  artifacts?: { status: string; request_id: string; error?: string }[]
}
export interface AssistantConversation {
  id: string
  title: string
  scope: AssistantScope
  active_job?: string
  messages: AssistantMessage[]
}
export interface AssistantStatus {
  authenticated: boolean
  models: { id: string; name: string; default: boolean }[]
}
export interface AssistantFile {
  path: string
  size: number
}

function base(name: string): string {
  return `/api/strategies/${encodeURIComponent(name)}/assistant`
}
function conversationPath(name: string, cid: string): string {
  return `${base(name)}/conversations/${encodeURIComponent(cid)}`
}
export function assistantStatus(name: string, signal?: AbortSignal) {
  return getJson<AssistantStatus>(`${base(name)}/status`, signal, 'admin')
}
export function assistantConversations(name: string, signal?: AbortSignal) {
  return getJson<{ conversations: AssistantConversation[] }>(`${base(name)}/conversations`, signal, 'admin')
}
export function assistantConversation(name: string, cid: string, signal?: AbortSignal) {
  return getJson<{ conversation: AssistantConversation }>(conversationPath(name, cid), signal, 'admin')
}
async function postConversation(url: string, payload: unknown): Promise<AssistantConversation> {
  const result = await postJson<{ conversation: AssistantConversation; error?: string }>(url, payload, 'admin')
  if (!result.ok || !result.data?.conversation) {
    throw new HttpError(result.status, result.data?.error || '策略分析请求失败，请稍后重试')
  }
  return result.data.conversation
}
export function createAssistantConversation(name: string, generation: string) {
  return postConversation(`${base(name)}/conversations`, { generation_id: generation })
}
export function sendAssistantMessage(name: string, cid: string, text: string, requestId: string, model: string) {
  return postConversation(`${conversationPath(name, cid)}/messages`, { text, request_id: requestId, model })
}
export function cancelAssistant(name: string, cid: string) {
  return postConversation(`${conversationPath(name, cid)}/cancel`, {})
}
export function assistantFiles(name: string, cid: string, signal?: AbortSignal) {
  return getJson<{ files: AssistantFile[] }>(`${conversationPath(name, cid)}/files`, signal, 'admin')
}
export async function downloadAssistantFile(name: string, cid: string, path: string): Promise<Blob> {
  const encoded = path.split('/').map(encodeURIComponent).join('/')
  const response = await fetch(`${conversationPath(name, cid)}/files/${encoded}`, {
    headers: withAdminToken({}),
    cache: 'no-store',
  })
  if (!response.ok) throw new HttpError(response.status, '分析文件下载失败，请结束分析后重试')
  return response.blob()
}
