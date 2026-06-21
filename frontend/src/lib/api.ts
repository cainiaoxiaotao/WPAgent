/** WPAgent API 客户端 — 封装与 Python 后端的所有通信。 */

export const API_BASE = 'http://127.0.0.1:8000'

import type { ProgressData } from '../types'
export type { ProgressData }

export interface SseEvent {
  type: string
  data: any
}

export interface ChatStreamCallbacks {
  onChunk: (text: string) => void
  onReasoning?: (text: string) => void
  onThinking?: (data: { text?: string; tool_call_id?: string; tool?: string; type?: string; level?: string; done?: boolean }) => void
  onResponse?: (text: string) => void
  onToolStart?: (tool: string, input: any, toolCallId?: string) => void
  onToolEnd?: (tool: string, status: string) => void
  onWrfProgress?: (data: WrfProgressData) => void
  /** 通用进度回调，覆盖 wrf/palm/download/upload 等 */
  onProgress?: (data: ProgressData) => void
  onError?: (message: string) => void
  onDone: (finalText?: string) => void
  onPlanUpdate?: (hint: string) => void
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

export type ChatJobStatus =
  | 'queued'
  | 'running'
  | 'cancelling'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'orphaned'

export interface ChatJob {
  job_id: string
  project_id: string
  status: ChatJobStatus
  created_at: string
  started_at?: string | null
  finished_at?: string | null
  last_event_id: number
  error?: string | null
}

export type JobEventData = Record<string, unknown>

export async function createChatJob(message: string, projectId: string | null): Promise<ChatJob> {
  const response = await fetch(`${API_BASE}/api/jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, project_id: projectId }),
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
  return body.job
}

export async function getChatJob(jobId: string): Promise<ChatJob | null> {
  try {
    const response = await fetch(`${API_BASE}/api/jobs/${encodeURIComponent(jobId)}`)
    if (!response.ok) return null
    const body = await response.json()
    return body.job || null
  } catch {
    return null
  }
}

export async function cancelChatJob(jobId: string): Promise<boolean> {
  try {
    const response = await fetch(`${API_BASE}/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    })
    return response.ok
  } catch {
    return false
  }
}

export async function subscribeChatJob(
  jobId: string,
  afterEventId: number,
  onEvent: (eventId: number, type: string, data: JobEventData) => void,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/api/jobs/${encodeURIComponent(jobId)}/events?after=${afterEventId}`,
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
          const data = JSON.parse(trimmed.slice(6)) as JobEventData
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

/**
 * 发送对话消息并通过 SSE 流式接收回复。
 * 返回 abort 函数用于取消请求。
 */
export async function sendChatMessage(
  message: string,
  projectId: string | null,
  callbacks: ChatStreamCallbacks,
): Promise<() => void> {
  const controller = new AbortController()

  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, project_id: projectId }),
      signal: controller.signal,
    })

    if (!response.ok) {
      const err = await response.text().catch(() => '')
      callbacks.onError?.(`服务器错误 (${response.status}): ${err}`)
      callbacks.onDone()
      return () => {}
    }

    const reader = response.body?.getReader()
    if (!reader) {
      callbacks.onError?.('无法读取响应流')
      callbacks.onDone()
      return () => {}
    }

    const decoder = new TextDecoder()
    let buffer = ''
    let eventType = ''

    // eslint-disable-next-line no-constant-condition
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (trimmed.startsWith('event: ')) {
          eventType = trimmed.slice(7).trim()
        } else if (trimmed.startsWith('data: ')) {
          const raw = trimmed.slice(6)
          if (!raw) continue
          try {
            const data = JSON.parse(raw)
            handleEvent(eventType, data, callbacks)
          } catch {
            // skip malformed JSON
          }
          eventType = ''
        }
        // SSE comments (": keepalive") are ignored
      }
    }
  } catch (err: any) {
    if (err.name === 'AbortError') {
      callbacks.onDone()
      return () => {}
    }
    callbacks.onError?.(err.message || '网络连接失败')
  }

  callbacks.onDone()
  return () => controller.abort()
}

function handleEvent(type: string, data: any, cb: ChatStreamCallbacks) {
  switch (type) {
    case 'thinking':
      cb.onThinking?.(data)
      break
    case 'response':
      cb.onResponse?.(data.text || '')
      break
    case 'llm_chunk':
      cb.onChunk(data.text || '')
      break
    case 'reasoning':
      cb.onReasoning?.(data.text || '')
      break
    case 'tool_start':
      cb.onToolStart?.(data.tool || '', data.input || {}, data.tool_call_id)
      break
    case 'tool_end':
      cb.onToolEnd?.(data.tool || '', data.status || '')
      break
    case 'tool_skip':
    case 'tool_error':
      cb.onToolEnd?.(data.tool || '', type)
      break
    case 'wrf_progress':
      cb.onWrfProgress?.(data)
      cb.onProgress?.({
        label: 'WRF', percent: data.percent,
        currentTime: data.current_time,
        elapsed: data.elapsed, eta: data.eta, error: data.error,
      })
      break
    case 'palm_progress':
      cb.onProgress?.({
        label: 'PALM', percent: data.percent ?? 0,
        elapsed: data.elapsed, eta: data.eta,
        progressLine: data.progress_line,
      })
      break
    case 'palm_phase':
      cb.onProgress?.({
        label: data.phase || 'PALM',
        percent: data.status === 'started' ? 0 : data.status === 'completed' ? 100 : -1,
      })
      break
    case 'download_progress':
      cb.onProgress?.({
        label: '下载', percent: data.percent ?? 0,
        transferred: data.transferred, total: data.total,
      })
      break
    case 'upload_progress':
      cb.onProgress?.({
        label: '上传', percent: data.percent ?? 0,
        transferred: data.transferred, total: data.total,
        currentFile: data.current_file,
      })
      break
    case 'plan_update':
      cb.onPlanUpdate?.(data.hint || '')
      break
    case 'error':
      cb.onError?.(data.message || '未知错误')
      break
    case 'final':
      cb.onDone(data.text)
      break
    case 'interrupted':
      cb.onChunk('\n\n*（已取消）*')
      break
  }
}

/** 取消当前对话。 */
export async function cancelChat(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/cancel`, { method: 'POST' })
    return res.ok
  } catch {
    return false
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

// ── 会话持久化 API ──────────────────────────────────────────────────────

export interface SessionData {
  id: string
  title: string
  createdAt: number
  messages: any[]
  caseId: string
  trialCounter: number
  planId: string | null
  status: string
  activeJobId?: string | null
  activeMessageId?: string | null
  lastEventId?: number
}

/** 从后端获取所有会话。 */
export async function fetchSessions(): Promise<SessionData[] | null> {
  try {
    const res = await fetch(`${API_BASE}/api/sessions`)
    if (!res.ok) return null
    const body = await res.json()
    return body.sessions || null
  } catch {
    return null
  }
}

/** 在后端创建新会话。 */
export async function createSession(session: SessionData): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/sessions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(session),
    })
    return res.ok
  } catch {
    return false
  }
}

/** 在后端更新会话。 */
export async function updateSession(id: string, data: Partial<SessionData>): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/sessions/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    return res.ok
  } catch {
    return false
  }
}

/** 在后端删除会话。 */
export async function deleteSessionApi(id: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/sessions/${id}`, {
      method: 'DELETE',
    })
    return res.ok
  } catch {
    return false
  }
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
import type {
  AgentTraceSummary,
  EvolutionCandidate,
  EvolutionSkill,
} from '../types'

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

export async function fetchTraces(projectId = ''): Promise<AgentTraceSummary[]> {
  try {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    const res = await fetch(`${API_BASE}/api/traces${query}`)
    if (!res.ok) return []
    const body = await res.json()
    return body.traces || []
  } catch {
    return []
  }
}

export async function fetchEvolutionCandidates(): Promise<EvolutionCandidate[]> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/candidates`)
    if (!res.ok) return []
    const body = await res.json()
    return body.candidates || []
  } catch {
    return []
  }
}

export async function fetchEvolutionSkills(): Promise<EvolutionSkill[]> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/skills`)
    if (!res.ok) return []
    const body = await res.json()
    return body.skills || []
  } catch {
    return []
  }
}

export async function evaluateEvolutionCandidate(candidateId: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/candidates/${candidateId}/evaluate`, {
      method: 'POST',
    })
    return res.ok
  } catch {
    return false
  }
}

export async function publishEvolutionCandidate(candidateId: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/candidates/${candidateId}/publish`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: true }),
    })
    return res.ok
  } catch {
    return false
  }
}

export async function rejectEvolutionCandidate(candidateId: string, reason: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/candidates/${candidateId}/reject`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason }),
    })
    return res.ok
  } catch {
    return false
  }
}

export async function rollbackEvolutionSkill(skillId: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/evolution/skills/${skillId}/rollback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: true }),
    })
    return res.ok
  } catch {
    return false
  }
}
