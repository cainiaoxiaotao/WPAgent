/** WPAgent API 客户端 — 封装与 Python 后端的所有通信。 */

export const API_BASE = `http://${window.location.hostname}:8000`

import type {
  AgentRunEventData,
  AgentRunRecord,
  ArtifactRecord,
  ConversationRecord,
  ProgressData,
  ProjectRecord,
} from '../types'
export type { ProgressData }

export interface SseEvent {
  type: string
  data: any
}


export interface WrfProgressData {
  percent: number
  current_time?: string
  sim_start?: string
  elapsed?: number
  eta?: number
  done?: boolean
  error?: string
}

export function artifactContentUrl(
  projectId: string,
  conversationId: string,
  simulationCaseId: string,
  artifactId: string,
  locationIndex = 0,
  file = '',
): string {
  const base = `${API_BASE}/api/projects/${encodeURIComponent(projectId)}`
    + `/conversations/${encodeURIComponent(conversationId)}`
    + `/simulation-cases/${encodeURIComponent(simulationCaseId)}`
    + `/artifacts/${encodeURIComponent(artifactId)}/content`
  const query = new URLSearchParams({ location_index: String(locationIndex) })
  if (file) query.set('file', file)
  return `${base}?${query.toString()}`
}

export async function fetchArtifact(
  projectId: string,
  conversationId: string,
  simulationCaseId: string,
  artifactId: string,
): Promise<ArtifactRecord | null> {
  try {
    const response = await fetch(
      `${API_BASE}/api/projects/${encodeURIComponent(projectId)}`
      + `/conversations/${encodeURIComponent(conversationId)}`
      + `/simulation-cases/${encodeURIComponent(simulationCaseId)}`
      + `/artifacts/${encodeURIComponent(artifactId)}`,
    )
    if (!response.ok) return null
    const body = await response.json()
    return body.artifact || null
  } catch {
    return null
  }
}

export async function fetchProjects(): Promise<ProjectRecord[]> {
  try {
    const response = await fetch(`${API_BASE}/api/projects`)
    if (!response.ok) return []
    const body = await response.json()
    return body.projects || []
  } catch {
    return []
  }
}

export async function createProject(project: {
  project_id: string
  name?: string
  description?: string
  metadata?: Record<string, unknown>
}): Promise<ProjectRecord> {
  const response = await fetch(`${API_BASE}/api/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(project),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `服务器错误 (${response.status})`)
  }
  const body = await response.json()
  return body.project
}

export async function updateProject(
  projectId: string,
  updates: Partial<ProjectRecord>,
): Promise<ProjectRecord | null> {
  try {
    const response = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projectId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(updates),
    })
    if (!response.ok) return null
    const body = await response.json()
    return body.project || null
  } catch {
    return null
  }
}

export async function fetchConversations(projectId: string): Promise<ConversationRecord[]> {
  try {
    const response = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations`)
    if (!response.ok) return []
    const body = await response.json()
    return body.conversations || []
  } catch {
    return []
  }
}

export async function createConversation(
  projectId: string,
  conversation: {
    conversation_id: string
    title?: string
    summary?: string
    metadata?: Record<string, unknown>
  },
): Promise<ConversationRecord> {
  const response = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(conversation),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `服务器错误 (${response.status})`)
  }
  const body = await response.json()
  return body.conversation
}

export async function updateConversation(
  projectId: string,
  conversationId: string,
  updates: Partial<ConversationRecord>,
): Promise<ConversationRecord | null> {
  try {
    const response = await fetch(
      `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updates),
      },
    )
    if (!response.ok) return null
    const body = await response.json()
    return body.conversation || null
  } catch {
    return null
  }
}

export async function deleteConversation(
  projectId: string,
  conversationId: string,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}`,
    { method: 'DELETE' },
  )
  if (response.ok || response.status === 404) return
  const body = await response.json().catch(() => null)
  throw new Error(
    typeof body?.detail === 'string'
      ? body.detail
      : `删除 Conversation 失败 (${response.status})`,
  )
}

export async function fetchConversationMessages(
  projectId: string,
  conversationId: string,
): Promise<any[]> {
  try {
    const response = await fetch(
      `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}/messages`,
    )
    if (!response.ok) return []
    const body = await response.json()
    return body.messages || []
  } catch {
    return []
  }
}

export async function createAgentRun(
  message: string,
  projectId: string,
  conversationId: string,
  options: { projectTitle?: string; conversationTitle?: string } = {},
): Promise<AgentRunRecord> {
  const response = await fetch(`${API_BASE}/api/agent-runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      project_id: projectId,
      conversation_id: conversationId,
      project_title: options.projectTitle,
      conversation_title: options.conversationTitle,
    }),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    const messageText = typeof detail === 'string'
      ? detail
      : detail?.message || `服务器错误 (${response.status})`
    throw new Error(messageText)
  }
  const body = await response.json()
  return body.agent_run
}

export async function getAgentRun(agentRunId: string): Promise<AgentRunRecord | null> {
  try {
    const response = await fetch(`${API_BASE}/api/agent-runs/${encodeURIComponent(agentRunId)}`)
    if (!response.ok) return null
    const body = await response.json()
    return body.agent_run || null
  } catch {
    return null
  }
}

export async function cancelAgentRun(agentRunId: string): Promise<boolean> {
  try {
    const response = await fetch(`${API_BASE}/api/agent-runs/${encodeURIComponent(agentRunId)}/cancel`, {
      method: 'POST',
    })
    return response.ok
  } catch {
    return false
  }
}

export async function fetchAgentRunReadableLog(
  agentRunId: string,
  offset = 0,
): Promise<{ content: string; size: number } | null> {
  try {
    const response = await fetch(
      `${API_BASE}/api/agent-runs/${encodeURIComponent(agentRunId)}/readable-log?offset=${Math.max(offset, 0)}`,
    )
    if (!response.ok) return null
    const body = await response.json()
    return {
      content: typeof body.content === 'string' ? body.content : '',
      size: typeof body.size === 'number' ? body.size : offset,
    }
  } catch {
    return null
  }
}

export async function subscribeAgentRun(
  agentRunId: string,
  afterEventId: number,
  onEvent: (eventId: number, type: string, data: AgentRunEventData) => void,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/api/agent-runs/${encodeURIComponent(agentRunId)}/events?after=${afterEventId}`,
  )
  if (!response.ok) {
    throw new Error(`事件流连接失败 (${response.status})`)
  }
  const reader = response.body?.getReader()
  if (!reader) throw new Error('无法读取事件流')

  const decoder = new TextDecoder()
  let buffer = ''
  let eventId = 0
  let eventType = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''
    for (const line of lines) {
      const trimmed = line.trim()
      if (trimmed.startsWith('id: ')) {
        eventId = Number(trimmed.slice(4).trim()) || 0
      } else if (trimmed.startsWith('event: ')) {
        eventType = trimmed.slice(7).trim()
      } else if (trimmed.startsWith('data: ')) {
        try {
          const data = JSON.parse(trimmed.slice(6)) as AgentRunEventData
          onEvent(eventId, eventType, data)
        } catch {
          // Ignore malformed partial events; the server keeps the durable copy.
        }
        eventId = 0
        eventType = ''
      }
    }
  }
}



/** 读取后端配置。 */
export async function getConfig(): Promise<Record<string, any> | null> {
  try {
    const res = await fetch(`${API_BASE}/api/config`)
    if (!res.ok) return null
    const body = await res.json()
    return body.config || null
  } catch {
    return null
  }
}

/** 更新后端配置（合并写入 YAML）。 */
export async function updateConfig(config: Record<string, any>): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/config`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    })
    return res.ok
  } catch {
    return false
  }
}

/** 健康检查。 */
export async function healthCheck(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/health`, { signal: AbortSignal.timeout(3000) })
    if (!res.ok) return false
    const body = await res.json()
    return body.status === 'ok'
  } catch {
    return false
  }
}

/** 检查后端是否在线（快速，用于前端初始化检测）。 */
export async function isBackendAlive(): Promise<boolean> {
  return healthCheck()
}

// ── 用户知识库 API ──────────────────────────────────────────────────────────

export interface KnowledgeItem {
  topic: string
  file: string
  size: number
  category: string
  title: string
  created: string
}

export interface IngestResult {
  status: string
  title?: string
  category?: string
  tags?: string[]
  error?: string
  content?: string
  store_result?: { path?: string; content_length?: number }
  preview?: { content_length?: number; total_chars?: number }
}

/** 摄取知识（URL 或纯文本）。 */
export async function ingestKnowledge(
  sourceType: string,
  sourceValue: string,
  title = '',
  category = '',
  preview = false,
): Promise<IngestResult> {
  try {
    const res = await fetch(`${API_BASE}/api/knowledge/ingest`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_type: sourceType, source_value: sourceValue, title, category, preview }),
    })
    if (!res.ok) {
      const body = await res.json().catch(() => null)
      return { status: 'failed', error: body?.detail || `服务器错误 (${res.status})` }
    }
    return await res.json()
  } catch (err: any) {
    return { status: 'failed', error: err.message || '网络错误' }
  }
}

/** 上传文件摄取知识。 */
export async function uploadKnowledge(
  file: File,
  title = '',
  category = '',
  tags = '',
): Promise<IngestResult> {
  const form = new FormData()
  form.append('file', file)
  if (title) form.append('title', title)
  if (category) form.append('category', category)
  if (tags) form.append('tags', tags)

  try {
    const res = await fetch(`${API_BASE}/api/knowledge/upload`, {
      method: 'POST',
      body: form,
    })
    if (!res.ok) {
      const body = await res.json().catch(() => null)
      return { status: 'failed', error: body?.detail || `服务器错误 (${res.status})` }
    }
    return await res.json()
  } catch (err: any) {
    return { status: 'failed', error: err.message || '网络错误' }
  }
}

/** 列出用户知识。 */
export async function fetchUserKnowledge(category = ''): Promise<KnowledgeItem[]> {
  try {
    const query = category ? `?category=${encodeURIComponent(category)}` : ''
    const res = await fetch(`${API_BASE}/api/knowledge/user${query}`)
    if (!res.ok) return []
    const body = await res.json()
    return body.items || []
  } catch {
    return []
  }
}

/** 删除用户知识。 */
export async function deleteUserKnowledge(filename: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/knowledge/user/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
    })
    return res.ok
  } catch {
    return false
  }
}

// ── 文档 API ─────────────────────────────────────────────────────────────

import type { DocCategory } from '../types'
import type { AgentTraceSummary } from '../types'

/** 获取文档目录列表。 */
export async function fetchDocList(): Promise<DocCategory[] | null> {
  try {
    const res = await fetch(`${API_BASE}/api/docs`)
    if (!res.ok) return null
    const body = await res.json()
    return body.categories || null
  } catch {
    return null
  }
}

/** 获取单个文档的 Markdown 内容。 */
export async function fetchDocContent(category: string, filename: string): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE}/api/docs/${category}/${filename}`)
    if (!res.ok) return null
    const body = await res.json()
    return body.content || null
  } catch {
    return null
  }
}

// ── Evolution API ────────────────────────────────────────────────────────

export async function fetchAgentRuns(
  projectId: string,
  conversationId: string,
): Promise<AgentTraceSummary[]> {
  if (!projectId || !conversationId) return []
  try {
    const res = await fetch(
      `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}/agent-runs`,
    )
    if (!res.ok) return []
    const body = await res.json()
    return (body.agent_runs || []).map((run: any) => ({
      agent_run_id: run.agent_run_id,
      project_id: run.project_id,
      conversation_id: run.conversation_id,
      status: run.status || run.lifecycle_status || '',
      started_at: run.started_at || run.created_at || '',
      finished_at: run.finished_at || run.completed_at || undefined,
      user_input: run.metadata?.user_input || '',
      tool_call_count: run.metadata?.tool_call_count || 0,
      trace_id: run.trace_id || null,
      result_summary: run.result_summary || '',
      error: run.error || null,
    }))
  } catch {
    return []
  }
}

export async function fetchAgentRunTrace(
  projectId: string,
  conversationId: string,
  agentRunId: string,
): Promise<any | null> {
  try {
    const res = await fetch(
      `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}/agent-runs/${encodeURIComponent(agentRunId)}/trace`,
    )
    if (!res.ok) return null
    return await res.json()
  } catch {
    return null
  }
}

export async function fetchEvolution(type: string = 'candidates'): Promise<any[]> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution?type=${type}`)
    if (!res.ok) return []
    const body = await res.json()
    return type === 'skills' ? (body.skills || []) : (body.candidates || [])
  } catch {
    return []
  }
}

export async function postEvolutionAction(
  resource: string,
  id: string,
  action: string,
  extra?: Record<string, unknown>,
): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ resource, id, action, ...extra }),
    })
    return res.ok
  } catch {
    return false
  }
}
