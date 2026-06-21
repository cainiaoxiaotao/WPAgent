import { create } from 'zustand'
import type { Session, Message, AgentStatus, Theme, UserConfig, ToolCallLog, ProgressData } from '../types'
import { generateId, DEFAULT_USER_CONFIG, DEFAULT_MODEL_CONFIG } from '../lib/utils'
import {
  cancelChatJob,
  createChatJob,
  getChatJob,
  subscribeChatJob,
  updateConfig as apiUpdateConfig,
  isBackendAlive,
  fetchSessions,
  updateSession as apiUpdateSession,
} from '../lib/api'
import type { ChatJobStatus, JobEventData, WrfProgressData, SessionData } from '../lib/api'

interface ChatState {
  sessions: Session[]
  currentSessionId: string | null
  hiddenSessionIds: string[]
  agentStatus: AgentStatus
  wrfProgress: WrfProgressData | null
  /** 通用进度（wrf/palm/download/upload） */
  progress: ProgressData | null
  userConfig: UserConfig
  theme: Theme
  newSession: () => void
  switchSession: (id: string) => void
  deleteSession: (id: string) => void
  renameSession: (id: string, title: string) => void
  getNextTrialIndex: () => number
  sendMessage: (content: string) => Promise<void>
  cancelResponse: () => void
  resumeActiveJobs: () => void
  updateConfig: (partial: Partial<UserConfig>) => void
  getCurrentSession: () => Session | undefined
  setTheme: (theme: Theme) => void
}

// ── Config format conversion ─────────────────────────────────────────────

function mapUserConfigToYaml(config: UserConfig): Record<string, unknown> {
  return {
    ai: {
      provider: config.ai.provider,
      model: config.ai.model,
      api_key: config.ai.apiKey,
      base_url: config.ai.baseUrl,
      temperature: config.ai.temperature,
      max_tokens: config.ai.maxTokens,
    },
    server: {
      ssh_alias: config.server.ssh_alias,
      username: config.server.username,
      host: config.server.host,
      port: config.server.port,
    },
    wrf: {
      home: config.wrf.home,
      wps_dir: config.wrf.wps_dir,
      wrf_exe_dir: config.wrf.wrf_exe_dir,
      wrf_run_dir: config.wrf.wrf_run_dir,
    },
    palm: {
      home: config.palm.home,
      palmpy_dir: config.palm.palmpy_dir,
      wrf4palm_dir: config.palm.wrf4palm_dir,
    },
    local: {
      state_dir: config.local.state_dir,
      data_dir: config.local.data_dir,
      log_dir: config.local.log_dir,
    },
    data: {
      type: config.data.type,
      local_path: config.data.local_path,
      remote_path: config.data.remote_path,
      palmpy_input_dir_remote: config.data.palmpy_input_dir_remote,
      palmpy_input_dir_local: config.data.palmpy_input_dir_local,
    },
  }
}

// ── 存储辅助函数 ──────────────────────────────────────────────────────────

function toSessionData(s: Session): SessionData {
  return {
    id: s.id,
    title: s.title,
    createdAt: s.createdAt,
    messages: s.messages,
    caseId: s.caseId,
    trialCounter: s.trialCounter,
    planId: s.planId,
    status: s.status,
    activeJobId: s.activeJobId ?? null,
    activeMessageId: s.activeMessageId ?? null,
    lastEventId: s.lastEventId ?? 0,
  }
}

// Load from localStorage
function loadSessions(): Session[] {
  try {
    const saved = localStorage.getItem('wpagent_sessions')
    if (saved) {
      const parsed = JSON.parse(saved) as Partial<Session>[]
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed.map((s) => {
          const id = s.id || generateId()
          return {
            ...s,
            id,
            title: s.title || '新对话',
            createdAt: s.createdAt || Date.now(),
            messages: s.messages || [],
            caseId: s.caseId || id,
            trialCounter: s.trialCounter ?? 0,
            planId: s.planId ?? null,
            status: s.status || 'idle',
            activeJobId: s.activeJobId ?? null,
            activeMessageId: s.activeMessageId ?? null,
            lastEventId: s.lastEventId ?? 0,
          }
        }) as Session[]
      }
    }
  } catch {
    return []
  }
  return []
}

/** 后端是主存储，将本地会话 upsert 到后端（fire-and-forget）。
 *  永不清除后端数据——删除只是前端隐藏。 */
function _syncSessionsToBackend(sessions: Session[]) {
  for (const s of sessions) {
    const data = toSessionData(s)
    apiUpdateSession(s.id, data).catch(() => {})
  }
}

/** 从 localStorage 加载已隐藏的 session ID 列表（软删除标记）。 */
function loadHiddenIds(): string[] {
  try {
    const saved = localStorage.getItem('wpagent_hidden_sessions')
    return saved ? JSON.parse(saved) : []
  } catch { return [] }
}

function saveHiddenIds(ids: string[]) {
  localStorage.setItem('wpagent_hidden_sessions', JSON.stringify(ids))
}

function loadConfig(): UserConfig {
  try {
    const saved = localStorage.getItem('wpagent_config')
    if (saved) {
      const parsed = JSON.parse(saved)
      // Migrate from old flat format (had provider at top level, no ai key)
      if (parsed.provider && !parsed.ai) {
        return {
          ai: {
            provider: parsed.provider,
            model: parsed.model || DEFAULT_MODEL_CONFIG.model,
            apiKey: parsed.apiKey || '',
            baseUrl: parsed.baseUrl || '',
            temperature: parsed.temperature ?? DEFAULT_MODEL_CONFIG.temperature,
            maxTokens: parsed.maxTokens ?? DEFAULT_MODEL_CONFIG.maxTokens,
            systemPrompt: parsed.systemPrompt || '',
          },
          server: DEFAULT_USER_CONFIG.server,
          wrf: DEFAULT_USER_CONFIG.wrf,
          palm: DEFAULT_USER_CONFIG.palm,
          local: DEFAULT_USER_CONFIG.local,
          data: DEFAULT_USER_CONFIG.data,
        }
      }
      // New format: merge with defaults for missing sections
      return {
        ...DEFAULT_USER_CONFIG,
        ...parsed,
        ai: { ...DEFAULT_USER_CONFIG.ai, ...(parsed.ai || {}) },
        server: { ...DEFAULT_USER_CONFIG.server, ...(parsed.server || {}) },
        wrf: { ...DEFAULT_USER_CONFIG.wrf, ...(parsed.wrf || {}) },
        palm: { ...DEFAULT_USER_CONFIG.palm, ...(parsed.palm || {}) },
        local: { ...DEFAULT_USER_CONFIG.local, ...(parsed.local || {}) },
        data: { ...DEFAULT_USER_CONFIG.data, ...(parsed.data || {}) },
      }
    }
  } catch {
    return DEFAULT_USER_CONFIG
  }
  return DEFAULT_USER_CONFIG
}

function saveSessions(sessions: Session[]) {
  localStorage.setItem('wpagent_sessions', JSON.stringify(sessions))
  _syncSessionsToBackend(sessions)
}

function saveConfig(config: UserConfig) {
  localStorage.setItem('wpagent_config', JSON.stringify(config))
}

function loadTheme(): Theme {
  try {
    const saved = localStorage.getItem('wpagent_theme') as Theme | null
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    return 'dark'
  }
  return 'dark'
}

const initialTheme = loadTheme()
document.documentElement.classList.toggle('dark', initialTheme === 'dark')
const activeJobSubscriptions = new Set<string>()

export const useChatStore = create<ChatState>((set, get) => {
  // 启动后从后端加载 session，localStorage 只做缓存
  setTimeout(() => {
    const local = loadSessions()
    const hidden = loadHiddenIds()
    fetchSessions().then((remote) => {
      if (remote && remote.length > 0) {
        const localIds = new Set(local.map((s) => s.id))
        // 以后端为准，补充本地没有的 session（排除已隐藏的）
        const merged: Session[] = local.map((s) => {
          const remoteVersion = remote.find((r) => r.id === s.id)
          if (remoteVersion) {
            return {
              ...remoteVersion,
              title: s.title,
              messages: remoteVersion.messages.length > s.messages.length
                ? remoteVersion.messages
                : s.messages,
              caseId: s.caseId || s.id,
              trialCounter: s.trialCounter ?? 0,
              planId: s.planId ?? null,
              status: (remoteVersion.status || s.status || 'idle') as Session['status'],
              activeJobId: remoteVersion.activeJobId ?? s.activeJobId ?? null,
              activeMessageId: remoteVersion.activeMessageId ?? s.activeMessageId ?? null,
              lastEventId: Math.max(remoteVersion.lastEventId ?? 0, s.lastEventId ?? 0),
            } as Session
          }
          return s
        })
        // 后端有但本地没有的 session：如果未被隐藏则加入
        for (const r of remote) {
          if (!localIds.has(r.id) && !hidden.includes(r.id)) {
            merged.push(r as Session)
          }
        }
        const currentId = useChatStore.getState().currentSessionId
        const stillExists = merged.some((m) => m.id === currentId)
        useChatStore.setState({
          sessions: merged,
          currentSessionId: stillExists ? currentId : (merged[0]?.id ?? null),
        })
        saveSessions(merged)
        useChatStore.getState().resumeActiveJobs()
      } else if (local.length > 0) {
        // 后端无数据但本地有：将本地数据推送到后端
        _syncSessionsToBackend(local)
        useChatStore.getState().resumeActiveJobs()
      }
    }).catch(() => {
      // 后端不可用，保持 localStorage 数据不变
      useChatStore.getState().resumeActiveJobs()
    })
  }, 0)

  return {
  sessions: loadSessions(),
  hiddenSessionIds: loadHiddenIds(),
  currentSessionId: (() => {
    const sessions = loadSessions()
    return sessions.length > 0 ? sessions[0].id : null
  })(),
  agentStatus: 'idle',
  wrfProgress: null as WrfProgressData | null,
  progress: null as ProgressData | null,
  userConfig: loadConfig(),
  theme: initialTheme,

  newSession: () => {
    const id = generateId()
    const session: Session = {
      id,
      title: '新对话',
      createdAt: Date.now(),
      messages: [],
      caseId: id,
      trialCounter: 0,
      planId: null,
      status: 'idle',
      activeJobId: null,
      activeMessageId: null,
      lastEventId: 0,
    }
    set((s) => {
      const sessions = [session, ...s.sessions]
      saveSessions(sessions)
      return { sessions, currentSessionId: session.id }
    })
  },

  switchSession: (id) => {
    const target = get().sessions.find((session) => session.id === id)
    set({
      currentSessionId: id,
      agentStatus: target?.activeJobId ? 'thinking' : 'idle',
      wrfProgress: null,
      progress: null,
    })
  },

  deleteSession: (id) => {
    // 软删除：从界面隐藏，后端数据保留
    const hidden = [...get().hiddenSessionIds, id]
    saveHiddenIds(hidden)
    set((s) => {
      const sessions = s.sessions.filter((se) => se.id !== id)
      saveSessions(sessions)
      const currentSessionId = s.currentSessionId === id
        ? (sessions.length > 0 ? sessions[0].id : null)
        : s.currentSessionId
      return { sessions, currentSessionId, hiddenSessionIds: hidden }
    })
  },

  renameSession: (id, title) => {
    set((s) => {
      const sessions = s.sessions.map((se) =>
        se.id === id ? { ...se, title: title.trim() || se.title } : se
      )
      saveSessions(sessions)
      return { sessions }
    })
  },

  getNextTrialIndex: () => {
    let next = 1
    set((s) => {
      const sessions = s.sessions.map((se) => {
        if (se.id !== s.currentSessionId) return se
        next = se.trialCounter + 1
        return { ...se, trialCounter: next }
      })
      saveSessions(sessions)
      return { sessions }
    })
    return next
  },

  sendMessage: async (content) => {
    const session = get().getCurrentSession()
    if (!session) return
    if (session.activeJobId) return

    const userMsg: Message = {
      id: generateId(),
      role: 'user',
      content,
      timestamp: Date.now(),
    }
    const aiMsg: Message = {
      id: generateId(),
      role: 'assistant',
      content: '',
      timestamp: Date.now(),
      isStreaming: true,
    }

    // Add messages to session
    set((s) => {
      const sessions = s.sessions.map((se) => {
        if (se.id !== session.id) return se
        const title = se.messages.length === 0 ? content.slice(0, 30) : se.title
        return {
          ...se,
          title,
          status: 'running' as const,
          messages: [...se.messages, userMsg, aiMsg],
        }
      })
      saveSessions(sessions)
      return { sessions, agentStatus: 'thinking' }
    })

    const alive = await isBackendAlive()
    if (alive) {
      try {
        const job = await createChatJob(content, session.id)
        set((s) => {
          const sessions = s.sessions.map((se) => {
            if (se.id !== session.id) return se
            return {
              ...se,
              activeJobId: job.job_id,
              activeMessageId: aiMsg.id,
              lastEventId: 0,
              status: 'running' as const,
            }
          })
          saveSessions(sessions)
          return { sessions }
        })
        await followJob(session.id, aiMsg.id, job.job_id)
      } catch (error) {
        failPendingMessage(session.id, aiMsg.id, errorMessage(error))
      }
    } else {
      failPendingMessage(session.id, aiMsg.id, '后端服务未连接，无法创建后台任务。')
    }
  },

  cancelResponse: () => {
    const session = get().getCurrentSession()
    if (session?.activeJobId) {
      cancelChatJob(session.activeJobId).catch(() => {})
    }
    set({ wrfProgress: null, progress: null })
  },

  resumeActiveJobs: () => {
    const current = get().getCurrentSession()
    if (current?.activeJobId) {
      set({ agentStatus: 'thinking' })
    }
    for (const session of get().sessions) {
      if (session.activeJobId && session.activeMessageId) {
        void followJob(session.id, session.activeMessageId, session.activeJobId)
      }
    }
  },

  updateConfig: (partial) => {
    set((s) => {
      const config: UserConfig = {
        ...s.userConfig,
        ai: partial.ai ? { ...s.userConfig.ai, ...partial.ai } : s.userConfig.ai,
        server: partial.server ? { ...s.userConfig.server, ...partial.server } : s.userConfig.server,
        wrf: partial.wrf ? { ...s.userConfig.wrf, ...partial.wrf } : s.userConfig.wrf,
        palm: partial.palm ? { ...s.userConfig.palm, ...partial.palm } : s.userConfig.palm,
        local: partial.local ? { ...s.userConfig.local, ...partial.local } : s.userConfig.local,
        data: partial.data ? { ...s.userConfig.data, ...partial.data } : s.userConfig.data,
      }
      saveConfig(config)
      // Sync to backend (fire-and-forget)
      apiUpdateConfig(mapUserConfigToYaml(config)).catch(() => {})
      return { userConfig: config }
    })
  },

  getCurrentSession: () => {
    const { sessions, currentSessionId } = get()
    return sessions.find((s) => s.id === currentSessionId)
  },

  setTheme: (theme) => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    localStorage.setItem('wpagent_theme', theme)
    set({ theme })
  },
}
})

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '连接失败'
}

function stringValue(data: JobEventData, key: string): string {
  const value = data[key]
  return typeof value === 'string' ? value : ''
}

function numberValue(data: JobEventData, key: string, fallback = 0): number {
  const value = data[key]
  return typeof value === 'number' ? value : fallback
}

function failPendingMessage(sessionId: string, messageId: string, message: string) {
  useChatStore.setState((state) => {
    const sessions = state.sessions.map((session) => {
      if (session.id !== sessionId) return session
      return {
        ...session,
        status: 'failed' as const,
        activeJobId: null,
        activeMessageId: null,
        messages: session.messages.map((item) =>
          item.id === messageId
            ? {
                ...item,
                content: `${item.content}\n\n> **错误**: ${message}`,
                isStreaming: false,
              }
            : item
        ),
      }
    })
    saveSessions(sessions)
    return {
      sessions,
      agentStatus: state.currentSessionId === sessionId ? 'idle' : state.agentStatus,
      wrfProgress: state.currentSessionId === sessionId ? null : state.wrfProgress,
      progress: state.currentSessionId === sessionId ? null : state.progress,
    }
  })
}

function finalizeJob(
  sessionId: string,
  messageId: string,
  status: ChatJobStatus,
  error?: string | null,
) {
  useChatStore.setState((state) => {
    const sessions = state.sessions.map((session) => {
      if (session.id !== sessionId) return session
      const failed = status === 'failed' || status === 'orphaned'
      const cancelled = status === 'cancelled'
      return {
        ...session,
        status: failed ? 'failed' as const : 'completed' as const,
        activeJobId: null,
        activeMessageId: null,
        messages: session.messages.map((item) => {
          if (item.id !== messageId) return item
          let content = item.content
          if (error && !content.includes(error)) {
            content += `\n\n> **错误**: ${error}`
          } else if (cancelled && !content.includes('已取消')) {
            content += '\n\n*（已取消）*'
          }
          return { ...item, content, isStreaming: false }
        }),
      }
    })
    saveSessions(sessions)
    return {
      sessions,
      agentStatus: state.currentSessionId === sessionId ? 'idle' : state.agentStatus,
      wrfProgress: state.currentSessionId === sessionId ? null : state.wrfProgress,
      progress: state.currentSessionId === sessionId ? null : state.progress,
    }
  })
}

function recordJobEvent(
  sessionId: string,
  messageId: string,
  eventId: number,
  type: string,
  data: JobEventData,
) {
  useChatStore.setState((state) => {
    let wrfProgress = state.wrfProgress
    let progress = state.progress
    let agentStatus = state.agentStatus
    const isCurrent = state.currentSessionId === sessionId

    const sessions = state.sessions.map((session) => {
      if (session.id !== sessionId) return session
      let status = session.status
      let activeJobId = session.activeJobId
      let activeMessageId = session.activeMessageId
      let messages = session.messages

      if (type === 'job_status') {
        const jobStatus = stringValue(data, 'status') as ChatJobStatus
        if (jobStatus === 'completed' || jobStatus === 'cancelled') {
          status = 'completed'
          activeJobId = null
          activeMessageId = null
          messages = messages.map((item) =>
            item.id === messageId ? { ...item, isStreaming: false } : item
          )
          if (isCurrent) agentStatus = 'idle'
        } else if (jobStatus === 'failed' || jobStatus === 'orphaned') {
          status = 'failed'
          activeJobId = null
          activeMessageId = null
          messages = messages.map((item) =>
            item.id === messageId ? { ...item, isStreaming: false } : item
          )
          if (isCurrent) agentStatus = 'idle'
        } else {
          status = 'running'
          if (isCurrent) agentStatus = 'thinking'
        }
      }

      messages = messages.map((item) => {
        if (item.id !== messageId) return item

        if (type === 'llm_chunk') {
          return { ...item, content: item.content + stringValue(data, 'text') }
        }
        if (type === 'response' || type === 'final') {
          return {
            ...item,
            finalSummary: stringValue(data, 'text') || item.finalSummary,
            isStreaming: type === 'final' ? false : item.isStreaming,
          }
        }
        if (type === 'reasoning' || type === 'thinking') {
          const text = stringValue(data, 'text')
          if (!text) return item
          const toolCalls = item.toolCalls ? [...item.toolCalls] : undefined
          const toolCallId = stringValue(data, 'tool_call_id')
          if (toolCalls && toolCallId) {
            for (let index = toolCalls.length - 1; index >= 0; index--) {
              if (toolCalls[index].toolCallId === toolCallId) {
                toolCalls[index] = {
                  ...toolCalls[index],
                  log: (toolCalls[index].log || '') + text,
                }
                break
              }
            }
          }
          return {
            ...item,
            toolContent: (item.toolContent || '') + text,
            toolCalls,
          }
        }
        if (type === 'tool_start') {
          const entry: ToolCallLog = {
            id: generateId(),
            tool: stringValue(data, 'tool'),
            input: JSON.stringify(data.input || {}).slice(0, 60),
            status: 'running',
            toolCallId: stringValue(data, 'tool_call_id') || undefined,
          }
          return { ...item, toolCalls: [...(item.toolCalls || []), entry] }
        }
        if (type === 'tool_end' || type === 'tool_skip' || type === 'tool_error') {
          const tool = stringValue(data, 'tool')
          const calls = [...(item.toolCalls || [])]
          for (let index = calls.length - 1; index >= 0; index--) {
            if (calls[index].tool === tool) {
              const nextStatus: ToolCallLog['status'] = type === 'tool_skip'
                ? 'skipped'
                : type === 'tool_error' || stringValue(data, 'status') === 'error'
                  ? 'error'
                  : 'success'
              calls[index] = { ...calls[index], status: nextStatus }
              break
            }
          }
          return { ...item, toolCalls: calls }
        }
        if (type === 'error') {
          const message = stringValue(data, 'message') || '未知错误'
          return {
            ...item,
            content: `${item.content}\n\n> **错误**: ${message}`,
          }
        }
        if (type === 'interrupted') {
          return {
            ...item,
            content: item.content.includes('已取消')
              ? item.content
              : `${item.content}\n\n*（已取消）*`,
          }
        }
        return item
      })

      if (isCurrent && type === 'wrf_progress') {
        const percent = numberValue(data, 'percent')
        wrfProgress = percent === 100 || data.done === true
          ? null
          : {
              percent,
              current_time: stringValue(data, 'current_time') || undefined,
              elapsed: numberValue(data, 'elapsed') || undefined,
              eta: numberValue(data, 'eta') || undefined,
              error: stringValue(data, 'error') || undefined,
            }
      } else if (isCurrent && type === 'palm_progress') {
        progress = {
          label: 'PALM',
          percent: numberValue(data, 'percent'),
          elapsed: numberValue(data, 'elapsed') || undefined,
          eta: numberValue(data, 'eta') || undefined,
          progressLine: stringValue(data, 'progress_line') || undefined,
        }
      } else if (isCurrent && type === 'download_progress') {
        progress = {
          label: '下载',
          percent: numberValue(data, 'percent'),
          transferred: numberValue(data, 'transferred') || undefined,
          total: numberValue(data, 'total') || undefined,
        }
      } else if (isCurrent && type === 'upload_progress') {
        progress = {
          label: '上传',
          percent: numberValue(data, 'percent'),
          transferred: numberValue(data, 'transferred') || undefined,
          total: numberValue(data, 'total') || undefined,
          currentFile: stringValue(data, 'current_file') || undefined,
        }
      }

      return {
        ...session,
        status,
        activeJobId,
        activeMessageId,
        lastEventId: Math.max(session.lastEventId || 0, eventId),
        messages,
      }
    })

    saveSessions(sessions)
    return { sessions, agentStatus, wrfProgress, progress }
  })
}

async function followJob(sessionId: string, messageId: string, jobId: string) {
  if (activeJobSubscriptions.has(jobId)) return
  activeJobSubscriptions.add(jobId)
  try {
    while (true) {
      const session = useChatStore.getState().sessions.find((item) => item.id === sessionId)
      if (!session || session.activeJobId !== jobId) break

      const jobBefore = await getChatJob(jobId)
      if (jobBefore && ['completed', 'failed', 'cancelled', 'orphaned'].includes(jobBefore.status)) {
        finalizeJob(sessionId, messageId, jobBefore.status, jobBefore.error)
        break
      }

      try {
        await subscribeChatJob(
          jobId,
          session.lastEventId || 0,
          (eventId, type, data) => recordJobEvent(sessionId, messageId, eventId, type, data),
        )
      } catch {
        // The Job is independent of this connection. Retry from the saved cursor.
      }

      const jobAfter = await getChatJob(jobId)
      if (jobAfter && ['completed', 'failed', 'cancelled', 'orphaned'].includes(jobAfter.status)) {
        finalizeJob(sessionId, messageId, jobAfter.status, jobAfter.error)
        break
      }
      await new Promise((resolve) => setTimeout(resolve, 1500))
    }
  } finally {
    activeJobSubscriptions.delete(jobId)
  }
}
