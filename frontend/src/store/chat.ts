import { create } from 'zustand'
import type {
  AgentRunEventData,
  AgentRunRecord,
  AgentRunStatus,
  AgentTraceSummary,
  AgentStatus,
  ConversationRecord,
  ConversationState,
  Message,
  ProgressData,
  ProjectRecord,
  Theme,
  ToolCallLog,
  UserConfig,
} from '../types'
import { generateId, DEFAULT_USER_CONFIG, DEFAULT_MODEL_CONFIG } from '../lib/utils'
import {
  cancelAgentRun,
  createAgentRun,
  createConversation,
  createProject,
  deleteConversation as apiDeleteConversation,
  fetchConversationMessages,
  fetchConversations,
  fetchProjects,
  fetchAgentRunReadableLog,
  fetchAgentRuns,
  getAgentRun,
  isBackendAlive,
  subscribeAgentRun,
  updateConfig as apiUpdateConfig,
  updateConversation as apiUpdateConversation,
} from '../lib/api'
import type { WrfProgressData } from '../lib/api'

interface ChatState {
  projects: ProjectRecord[]
  currentProjectId: string | null
  conversations: ConversationState[]
  currentConversationId: string | null
  agentStatus: AgentStatus
  wrfProgress: WrfProgressData | null
  progress: ProgressData | null
  userConfig: UserConfig
  theme: Theme
  newConversation: (title?: string) => void
  switchConversation: (conversationId: string) => void
  deleteConversation: (conversationId: string) => Promise<void>
  renameConversation: (conversationId: string, title: string) => void
  sendMessage: (content: string) => Promise<void>
  cancelResponse: () => void
  resumeActiveAgentRuns: () => void
  updateConfig: (partial: Partial<UserConfig>) => void
  updateMessageContent: (messageId: string, content: string) => void
  getCurrentConversation: () => ConversationState | undefined
  setTheme: (theme: Theme) => void
}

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
      username: config.server.username,
      host: config.server.host,
      port: config.server.port,
      auth_type: config.server.auth_type,
      password: config.server.password,
      identity_file: config.server.identity_file,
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
    web: {
      enabled: config.web.enabled,
      search_provider: config.web.search_provider,
      search_api_key: config.web.search_api_key,
      timeout_seconds: config.web.timeout_seconds,
      max_results: config.web.max_results,
      max_page_chars: config.web.max_page_chars,
      max_page_bytes: config.web.max_page_bytes,
    },
  }
}

function isoToMs(value?: string | null): number {
  if (!value) return Date.now()
  const parsed = Date.parse(value)
  return Number.isFinite(parsed) ? parsed : Date.now()
}

function defaultProjectId(): string {
  const saved = localStorage.getItem('wpagent_active_project_id')
  if (saved) return saved
  const projectId = `proj_${generateId()}`
  localStorage.setItem('wpagent_active_project_id', projectId)
  return projectId
}

function loadActiveConversationId(): string | null {
  return localStorage.getItem('wpagent_active_conversation_id') || null
}

function saveActiveConversation(projectId: string | null | undefined, conversationId: string | null | undefined) {
  if (projectId) {
    localStorage.setItem('wpagent_active_project_id', projectId)
  }
  if (conversationId) {
    localStorage.setItem('wpagent_active_conversation_id', conversationId)
  } else {
    localStorage.removeItem('wpagent_active_conversation_id')
  }
}

function toConversationState(
  record: ConversationRecord,
  messages: Message[] = [],
  previous?: ConversationState,
): ConversationState {
  const activeMessageId = resolveActiveMessageId(messages, previous)
  return {
    projectId: record.project_id,
    conversationId: record.conversation_id,
    title: record.title || record.conversation_id,
    summary: record.summary || '',
    createdAt: isoToMs(record.created_at),
    messages: messages.length ? messages : (previous?.messages || []),
    activeSimulationCaseId: record.active_simulation_case_id || previous?.activeSimulationCaseId || null,
    activeWorkflowStepId: previous?.activeWorkflowStepId || null,
    status: previous?.status || 'idle',
    activeAgentRunId: previous?.activeAgentRunId || null,
    activeMessageId,
    lastEventId: previous?.lastEventId || 0,
  }
}

function resolveActiveMessageId(
  messages: Message[],
  previous?: ConversationState,
): string | null {
  const activeAgentRunId = previous?.activeAgentRunId
  if (!activeAgentRunId) return previous?.activeMessageId || null
  const assistant = messages.find(
    (message) => message.role === 'assistant' && message.agentRunId === activeAgentRunId,
  )
  return assistant?.id || previous?.activeMessageId || runningMessageId(activeAgentRunId)
}

function toMessage(raw: any): Message {
  return {
    id: raw.message_id || raw.id || generateId(),
    messageId: raw.message_id || raw.id,
    role: raw.role,
    content: raw.content || '',
    timestamp: isoToMs(raw.created_at),
    agentRunId: raw.agent_run_id || null,
  }
}

function mergeRunningLocalMessages(
  remoteMessages: Message[],
  previous?: ConversationState,
): Message[] {
  if (!previous?.activeAgentRunId) return remoteMessages

  const remoteHasActiveRun = remoteMessages.some(
    (message) => message.agentRunId === previous.activeAgentRunId,
  )
  if (remoteHasActiveRun) return remoteMessages

  const activeMessageId = previous.activeMessageId || runningMessageId(previous.activeAgentRunId)
  const activeIndex = previous.messages.findIndex(
    (message) => message.id === activeMessageId || message.agentRunId === previous.activeAgentRunId,
  )
  if (activeIndex < 0) {
    return [
      ...remoteMessages,
      createRunningAssistantMessage(previous.activeAgentRunId, activeMessageId),
    ]
  }

  const activeTail = previous.messages.slice(
    activeIndex > 0 && previous.messages[activeIndex - 1]?.role === 'user'
      ? activeIndex - 1
      : activeIndex,
  )
  const knownIds = new Set(remoteMessages.map((message) => message.id))
  return [
    ...remoteMessages,
    ...activeTail.filter((message) => !knownIds.has(message.id)),
  ]
}

function runningMessageId(agentRunId: string): string {
  return `running_${agentRunId}`
}

function createRunningAssistantMessage(agentRunId: string, messageId = runningMessageId(agentRunId)): Message {
  return {
    id: messageId,
    role: 'assistant',
    content: '',
    timestamp: Date.now(),
    agentRunId,
    isStreaming: true,
  }
}

function agentRunErrorText(error: AgentTraceSummary['error']): string {
  if (typeof error === 'string') return error
  if (error && typeof error === 'object') {
    const message = error.message
    if (typeof message === 'string') return message
  }
  return ''
}

/** 为没有 assistant Message 的 AgentRun 补一个日志显示载体。 */
function mergeOrphanAgentRunMessages(
  messages: Message[],
  agentRuns: AgentTraceSummary[],
): Message[] {
  const assistantRunIds = new Set(
    messages
      .filter((message) => message.role === 'assistant' && message.agentRunId)
      .map((message) => message.agentRunId as string),
  )
  const recovered: Message[] = []

  for (const run of agentRuns) {
    if (!run.agent_run_id || assistantRunIds.has(run.agent_run_id)) continue
    const errorText = agentRunErrorText(run.error)
    const content = run.result_summary
      || errorText
      || (run.status === 'completed'
        ? 'AgentRun 已完成，执行日志已保留。'
        : `AgentRun 状态：${run.status || 'unknown'}`)
    const isStreaming = ['queued', 'running', 'cancelling'].includes(run.status)
    recovered.push({
      id: `agent_run_${run.agent_run_id}`,
      role: 'assistant',
      content,
      finalSummary: isStreaming ? undefined : content,
      timestamp: isoToMs(run.finished_at || run.started_at),
      agentRunId: run.agent_run_id,
      isStreaming,
    })
  }

  if (recovered.length === 0) return messages
  return [...messages, ...recovered].sort((left, right) => left.timestamp - right.timestamp)
}

async function hydrateReadableLogs(messages: Message[], previousMessages: Message[] = []): Promise<Message[]> {
  const previousByAgentRun = new Map(
    previousMessages
      .filter((message) => message.agentRunId && message.rawLogContent)
      .map((message) => [message.agentRunId as string, message]),
  )

  return Promise.all(messages.map(async (message) => {
    if (message.role !== 'assistant' || !message.agentRunId) return message
    const cached = previousByAgentRun.get(message.agentRunId)
    if (cached?.rawLogContent) {
      return {
        ...message,
        rawLogContent: cached.rawLogContent,
        rawLogSize: cached.rawLogSize,
      }
    }
    const result = await fetchAgentRunReadableLog(message.agentRunId, 0)
    if (!result?.content) return message
    return {
      ...message,
      rawLogContent: result.content,
      rawLogSize: result.size,
    }
  }))
}

function loadConversations(): ConversationState[] {
  try {
    const saved = localStorage.getItem('wpagent_conversations')
    const parsed = saved ? JSON.parse(saved) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveConversations(conversations: ConversationState[]) {
  localStorage.setItem('wpagent_conversations', JSON.stringify(conversations))
}

function loadConfig(): UserConfig {
  try {
    const saved = localStorage.getItem('wpagent_config')
    if (saved) {
      const parsed = JSON.parse(saved)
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
          web: DEFAULT_USER_CONFIG.web,
        }
      }
      return {
        ...DEFAULT_USER_CONFIG,
        ...parsed,
        ai: { ...DEFAULT_USER_CONFIG.ai, ...(parsed.ai || {}) },
        server: { ...DEFAULT_USER_CONFIG.server, ...(parsed.server || {}) },
        wrf: { ...DEFAULT_USER_CONFIG.wrf, ...(parsed.wrf || {}) },
        palm: { ...DEFAULT_USER_CONFIG.palm, ...(parsed.palm || {}) },
        local: { ...DEFAULT_USER_CONFIG.local, ...(parsed.local || {}) },
        data: { ...DEFAULT_USER_CONFIG.data, ...(parsed.data || {}) },
        web: { ...DEFAULT_USER_CONFIG.web, ...(parsed.web || {}) },
      }
    }
  } catch {
    return DEFAULT_USER_CONFIG
  }
  return DEFAULT_USER_CONFIG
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

const activeAgentRunSubscriptions = new Set<string>()

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '连接失败'
}

function stringValue(data: AgentRunEventData, key: string): string {
  const value = data[key]
  return typeof value === 'string' ? value : ''
}

function numberValue(data: AgentRunEventData, key: string, fallback = 0): number {
  const value = data[key]
  return typeof value === 'number' ? value : fallback
}

function normalizeError(error: AgentRunRecord['error']): string | null {
  if (!error) return null
  if (typeof error === 'string') return error
  const message = error.message
  return typeof message === 'string' ? message : JSON.stringify(error)
}

export const useChatStore = create<ChatState>((set, get) => {
  setTimeout(() => {
    void initializeFromBackend()
  }, 0)

  return {
    projects: [],
    currentProjectId: localStorage.getItem('wpagent_active_project_id') || null,
    conversations: loadConversations(),
    currentConversationId: (() => {
      const conversations = loadConversations()
      const saved = loadActiveConversationId()
      return conversations.some((item) => item.conversationId === saved)
        ? saved
        : conversations[0]?.conversationId || null
    })(),
    agentStatus: 'idle',
    wrfProgress: null,
    progress: null,
    userConfig: loadConfig(),
    theme: initialTheme,

    newConversation: (titleInput = '') => {
      const projectId = get().currentProjectId || defaultProjectId()
      const conversationId = `conv_${generateId()}`
      const title = titleInput.trim() || '新对话'
      const conversation: ConversationState = {
        projectId,
        conversationId,
        title,
        summary: '',
        createdAt: Date.now(),
        messages: [],
        activeSimulationCaseId: null,
        activeWorkflowStepId: null,
        status: 'idle',
        activeAgentRunId: null,
        activeMessageId: null,
        lastEventId: 0,
      }
      set((state) => {
        const conversations = [conversation, ...state.conversations]
        saveConversations(conversations)
        saveActiveConversation(projectId, conversationId)
        return {
          currentProjectId: projectId,
          conversations,
          currentConversationId: conversationId,
          agentStatus: 'idle',
          wrfProgress: null,
          progress: null,
        }
      })
      createProject({ project_id: projectId, name: `Project ${projectId}` })
        .then((project) => {
          set((state) => ({ projects: upsertProject(state.projects, project) }))
          return createConversation(projectId, { conversation_id: conversationId, title })
        })
        .catch(() => {})
    },

    switchConversation: (conversationId) => {
      const target = get().conversations.find((item) => item.conversationId === conversationId)
      saveActiveConversation(target?.projectId || get().currentProjectId, conversationId)
      set({
        currentProjectId: target?.projectId || get().currentProjectId,
        currentConversationId: conversationId,
        agentStatus: target?.activeAgentRunId ? 'thinking' : 'idle',
        wrfProgress: null,
        progress: null,
      })
    },

    deleteConversation: async (conversationId) => {
      const target = get().conversations.find(
        (item) => item.conversationId === conversationId,
      )
      if (!target) return
      await apiDeleteConversation(target.projectId, conversationId)
      set((state) => {
        const conversations = state.conversations.filter((item) => item.conversationId !== conversationId)
        const currentConversationId = state.currentConversationId === conversationId
          ? conversations[0]?.conversationId || null
          : state.currentConversationId
        const currentProjectId = currentConversationId
          ? conversations.find((item) => item.conversationId === currentConversationId)?.projectId || state.currentProjectId
          : state.currentProjectId
        saveConversations(conversations)
        saveActiveConversation(currentProjectId, currentConversationId)
        return {
          conversations,
          currentProjectId,
          currentConversationId,
        }
      })
    },

    renameConversation: (conversationId, title) => {
      const nextTitle = title.trim() || '新对话'
      set((state) => {
        const conversations = state.conversations.map((item) =>
          item.conversationId === conversationId ? { ...item, title: nextTitle } : item,
        )
        saveConversations(conversations)
        return { conversations }
      })
      const conversation = get().conversations.find((item) => item.conversationId === conversationId)
      if (conversation) {
        apiUpdateConversation(conversation.projectId, conversationId, { title: nextTitle }).catch(() => {})
      }
    },

    sendMessage: async (content) => {
      const conversation = get().getCurrentConversation()
      if (!conversation || conversation.activeAgentRunId) return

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

      set((state) => {
        const conversations = state.conversations.map((item) => {
          if (item.conversationId !== conversation.conversationId) return item
          return {
            ...item,
            status: 'running' as const,
            messages: [...item.messages, userMsg, aiMsg],
          }
        })
        saveConversations(conversations)
        return { conversations, agentStatus: 'thinking' }
      })

      const alive = await isBackendAlive()
      if (!alive) {
        failPendingMessage(conversation.conversationId, aiMsg.id, '后端服务未连接，无法创建 AgentRun。')
        return
      }

      try {
        const agentRun = await createAgentRun(
          content,
          conversation.projectId,
          conversation.conversationId,
          {
            projectTitle: `Project ${conversation.projectId}`,
            conversationTitle: conversation.title,
          },
        )
        set((state) => {
          const conversations = state.conversations.map((item) =>
            item.conversationId === conversation.conversationId
              ? {
                  ...item,
                  activeAgentRunId: agentRun.agent_run_id,
                  activeMessageId: aiMsg.id,
                  lastEventId: 0,
                  status: 'running' as const,
                  messages: item.messages.map((message) =>
                    message.id === aiMsg.id
                      ? { ...message, agentRunId: agentRun.agent_run_id }
                      : message,
                  ),
                }
              : item,
          )
          saveConversations(conversations)
          return { conversations }
        })
        await followAgentRun(conversation.conversationId, aiMsg.id, agentRun.agent_run_id)
      } catch (error) {
        failPendingMessage(conversation.conversationId, aiMsg.id, errorMessage(error))
      }
    },

    cancelResponse: () => {
      const conversation = get().getCurrentConversation()
      if (conversation?.activeAgentRunId) {
        cancelAgentRun(conversation.activeAgentRunId).catch(() => {})
      }
      set({ wrfProgress: null, progress: null })
    },

    resumeActiveAgentRuns: () => {
      const current = get().getCurrentConversation()
      if (current?.activeAgentRunId) {
        set({ agentStatus: 'thinking' })
      }
      for (const conversation of get().conversations) {
        if (conversation.activeAgentRunId && conversation.activeMessageId) {
          void followAgentRun(
            conversation.conversationId,
            conversation.activeMessageId,
            conversation.activeAgentRunId,
          )
        }
      }
    },

    updateConfig: (partial) => {
      set((state) => {
        const config: UserConfig = {
          ...state.userConfig,
          ai: partial.ai ? { ...state.userConfig.ai, ...partial.ai } : state.userConfig.ai,
          server: partial.server ? { ...state.userConfig.server, ...partial.server } : state.userConfig.server,
          wrf: partial.wrf ? { ...state.userConfig.wrf, ...partial.wrf } : state.userConfig.wrf,
          palm: partial.palm ? { ...state.userConfig.palm, ...partial.palm } : state.userConfig.palm,
          local: partial.local ? { ...state.userConfig.local, ...partial.local } : state.userConfig.local,
          data: partial.data ? { ...state.userConfig.data, ...partial.data } : state.userConfig.data,
          web: partial.web ? { ...state.userConfig.web, ...partial.web } : state.userConfig.web,
        }
        saveConfig(config)
        apiUpdateConfig(mapUserConfigToYaml(config)).catch(() => {})
        return { userConfig: config }
      })
    },

    updateMessageContent: (messageId, content) => {
      set((state) => {
        const conversations = state.conversations.map((conversation) =>
          conversation.conversationId !== state.currentConversationId
            ? conversation
            : {
                ...conversation,
                messages: conversation.messages.map((message) =>
                  message.id === messageId ? { ...message, content } : message,
                ),
              },
        )
        saveConversations(conversations)
        return { conversations }
      })
    },

    getCurrentConversation: () => {
      const { conversations, currentConversationId } = get()
      return conversations.find((item) => item.conversationId === currentConversationId)
    },

    setTheme: (theme) => {
      document.documentElement.classList.toggle('dark', theme === 'dark')
      localStorage.setItem('wpagent_theme', theme)
      set({ theme })
    },
  }
})

function upsertProject(projects: ProjectRecord[], project: ProjectRecord): ProjectRecord[] {
  const index = projects.findIndex((item) => item.project_id === project.project_id)
  if (index < 0) return [project, ...projects]
  const next = [...projects]
  next[index] = project
  return next
}

async function initializeFromBackend() {
  const local = loadConversations()
  const savedConversationId = loadActiveConversationId()
  try {
    let projects = await fetchProjects()
    const savedProjectId = localStorage.getItem('wpagent_active_project_id') || ''
    let currentProjectId = projects.some((project) => project.project_id === savedProjectId)
      ? savedProjectId
      : projects[0]?.project_id || ''
    if (!currentProjectId) {
      currentProjectId = defaultProjectId()
      const project = await createProject({
        project_id: currentProjectId,
        name: `Project ${new Date().toISOString().slice(0, 10)}`,
      })
      projects = [project]
    }
    localStorage.setItem('wpagent_active_project_id', currentProjectId)

    const records = await fetchConversations(currentProjectId)
    const remoteConversations: ConversationState[] = []
    for (const record of records) {
      const previous = local.find((item) => item.conversationId === record.conversation_id)
      const rawMessages = await fetchConversationMessages(currentProjectId, record.conversation_id)
      const agentRuns = await fetchAgentRuns(currentProjectId, record.conversation_id)
      const mergedMessages = mergeOrphanAgentRunMessages(mergeRunningLocalMessages(
        rawMessages.map(toMessage),
        previous,
      ), agentRuns)
      const messages = await hydrateReadableLogs(
        mergedMessages,
        previous?.messages || [],
      )
      remoteConversations.push(
        toConversationState(
          record,
          messages,
          previous,
        ),
      )
    }

    const conversations = remoteConversations.length ? remoteConversations : local
    useChatStore.setState((state) => {
      const savedStillExists = conversations.some(
        (item) => item.conversationId === savedConversationId,
      )
      const currentStillExists = conversations.some(
        (item) => item.conversationId === state.currentConversationId,
      )
      const currentConversationId = savedStillExists
        ? savedConversationId
        : currentStillExists
          ? state.currentConversationId
          : conversations[0]?.conversationId || null
      const activeConversation = conversations.find(
        (item) => item.conversationId === currentConversationId,
      )
      saveConversations(conversations)
      saveActiveConversation(activeConversation?.projectId || currentProjectId, currentConversationId)
      return {
        projects,
        currentProjectId: activeConversation?.projectId || currentProjectId,
        conversations,
        currentConversationId,
      }
    })
    useChatStore.getState().resumeActiveAgentRuns()
  } catch {
    const currentConversationId = local.some((item) => item.conversationId === savedConversationId)
      ? savedConversationId
      : local[0]?.conversationId || null
    const activeConversation = local.find((item) => item.conversationId === currentConversationId)
    saveActiveConversation(activeConversation?.projectId || null, currentConversationId)
    useChatStore.setState({
      conversations: local,
      currentProjectId: activeConversation?.projectId || localStorage.getItem('wpagent_active_project_id') || null,
      currentConversationId,
    })
    useChatStore.getState().resumeActiveAgentRuns()
  }
}

function failPendingMessage(conversationId: string, messageId: string, message: string) {
  useChatStore.setState((state) => {
    const conversations = state.conversations.map((conversation) => {
      if (conversation.conversationId !== conversationId) return conversation
      return {
        ...conversation,
        status: 'failed' as const,
        activeAgentRunId: null,
        activeMessageId: null,
        messages: conversation.messages.map((item) =>
          item.id === messageId
            ? {
                ...item,
                content: `${item.content}\n\n> **错误**: ${message}`,
                isStreaming: false,
              }
            : item,
        ),
      }
    })
    saveConversations(conversations)
    return {
      conversations,
      agentStatus: state.currentConversationId === conversationId ? 'idle' : state.agentStatus,
      wrfProgress: state.currentConversationId === conversationId ? null : state.wrfProgress,
      progress: state.currentConversationId === conversationId ? null : state.progress,
    }
  })
}

function finalizeAgentRun(
  conversationId: string,
  messageId: string,
  status: AgentRunStatus,
  error?: string | null,
) {
  useChatStore.setState((state) => {
    const conversations = state.conversations.map((conversation) => {
      if (conversation.conversationId !== conversationId) return conversation
      const failed = status === 'failed' || status === 'orphaned'
      const cancelled = status === 'cancelled'
      return {
        ...conversation,
        status: failed ? 'failed' as const : 'completed' as const,
        activeAgentRunId: null,
        activeMessageId: null,
        messages: conversation.messages.map((item) => {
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
    saveConversations(conversations)
    return {
      conversations,
      agentStatus: state.currentConversationId === conversationId ? 'idle' : state.agentStatus,
      wrfProgress: state.currentConversationId === conversationId ? null : state.wrfProgress,
      progress: state.currentConversationId === conversationId ? null : state.progress,
    }
  })
}

function recordAgentRunEvent(
  conversationId: string,
  messageId: string,
  eventId: number,
  type: string,
  data: AgentRunEventData,
) {
  useChatStore.setState((state) => {
    let wrfProgress = state.wrfProgress
    let progress = state.progress
    let agentStatus = state.agentStatus
    const isCurrent = state.currentConversationId === conversationId

    const conversations = state.conversations.map((conversation) => {
      if (conversation.conversationId !== conversationId) return conversation
      let status = conversation.status
      let activeAgentRunId = conversation.activeAgentRunId
      let activeMessageId = conversation.activeMessageId
      let messages = conversation.messages

      if (type === 'agent_run_status') {
        const agentRunStatus = stringValue(data, 'status') as AgentRunStatus
        if (agentRunStatus === 'completed' || agentRunStatus === 'cancelled') {
          status = 'completed'
          activeAgentRunId = null
          activeMessageId = null
          messages = messages.map((item) =>
            item.id === messageId ? { ...item, isStreaming: false } : item,
          )
          if (isCurrent) agentStatus = 'idle'
        } else if (agentRunStatus === 'failed' || agentRunStatus === 'orphaned') {
          status = 'failed'
          activeAgentRunId = null
          activeMessageId = null
          messages = messages.map((item) =>
            item.id === messageId ? { ...item, isStreaming: false } : item,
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
          const text = stringValue(data, 'text')
          return {
            ...item,
            content: text || item.content,
            finalSummary: text || item.finalSummary,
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
        progress = null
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
        ...conversation,
        status,
        activeAgentRunId,
        activeMessageId,
        lastEventId: Math.max(conversation.lastEventId || 0, eventId),
        messages,
      }
    })

    saveConversations(conversations)
    return { conversations, agentStatus, wrfProgress, progress }
  })
}

async function refreshReadableLog(conversationId: string, messageId: string, agentRunId: string) {
  const conversation = useChatStore.getState().conversations.find(
    (item) => item.conversationId === conversationId,
  )
  const message = conversation?.messages.find((item) => item.id === messageId)
  if (!conversation || !message) return

  const offset = message.rawLogSize || 0
  const result = await fetchAgentRunReadableLog(agentRunId, offset)
  if (!result) return
  if (!result.content && result.size === offset) return

  useChatStore.setState((state) => {
    const conversations = state.conversations.map((item) => {
      if (item.conversationId !== conversationId) return item
      return {
        ...item,
        messages: item.messages.map((msg) => {
          if (msg.id !== messageId) return msg
          if ((msg.rawLogSize || 0) !== offset) return msg
          return {
            ...msg,
            rawLogContent: `${msg.rawLogContent || ''}${result.content}`,
            rawLogSize: result.size,
          }
        }),
      }
    })
    saveConversations(conversations)
    return { conversations }
  })
}

async function followAgentRun(conversationId: string, messageId: string, agentRunId: string) {
  if (activeAgentRunSubscriptions.has(agentRunId)) return
  activeAgentRunSubscriptions.add(agentRunId)
  let stopLogPolling = false
  const logPolling = (async () => {
    while (!stopLogPolling) {
      await refreshReadableLog(conversationId, messageId, agentRunId)
      await new Promise((resolve) => setTimeout(resolve, 1500))
    }
  })()
  try {
    while (true) {
      const conversation = useChatStore.getState().conversations.find(
        (item) => item.conversationId === conversationId,
      )
      if (!conversation || conversation.activeAgentRunId !== agentRunId) break

      await refreshReadableLog(conversationId, messageId, agentRunId)

      const runBefore = await getAgentRun(agentRunId)
      if (runBefore && ['completed', 'failed', 'cancelled', 'orphaned'].includes(runBefore.status)) {
        await refreshReadableLog(conversationId, messageId, agentRunId)
        finalizeAgentRun(conversationId, messageId, runBefore.status, normalizeError(runBefore.error))
        break
      }

      try {
        await subscribeAgentRun(
          agentRunId,
          conversation.lastEventId || 0,
          (eventId, type, data) => {
            recordAgentRunEvent(conversationId, messageId, eventId, type, data)
            void refreshReadableLog(conversationId, messageId, agentRunId)
          },
        )
      } catch {
        // AgentRun 独立于当前连接，断线后从已保存的事件序号继续。
      }

      const runAfter = await getAgentRun(agentRunId)
      if (runAfter && ['completed', 'failed', 'cancelled', 'orphaned'].includes(runAfter.status)) {
        await refreshReadableLog(conversationId, messageId, agentRunId)
        finalizeAgentRun(conversationId, messageId, runAfter.status, normalizeError(runAfter.error))
        break
      }
      await new Promise((resolve) => setTimeout(resolve, 1500))
    }
  } finally {
    stopLogPolling = true
    await logPolling
    await refreshReadableLog(conversationId, messageId, agentRunId)
    activeAgentRunSubscriptions.delete(agentRunId)
  }
}
