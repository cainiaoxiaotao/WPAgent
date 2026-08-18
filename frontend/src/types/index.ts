export interface ToolCallLog {
  id: string
  tool: string
  input?: string
  status: 'running' | 'success' | 'error' | 'skipped'
  /** 该工具调用的详细执行日志（由 thinking 事件累加） */
  log?: string
  /** 服务端工具调用唯一 ID，用于 SSE thinking 事件精确路由 */
  toolCallId?: string
}

export interface ProjectRecord {
  project_id: string
  name: string
  description: string
  active_conversation_id?: string | null
  schema_version?: number
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface ConversationRecord {
  conversation_id: string
  project_id: string
  title: string
  summary: string
  active_simulation_case_id?: string | null
  schema_version?: number
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface ArtifactContentUrl {
  location_index: number
  relative_path: string
  mime_type?: string | null
  size_bytes?: number | null
  sha256?: string | null
  url: string
}

export interface ArtifactRecord {
  artifact_id: string
  project_id: string
  conversation_id: string
  simulation_case_id: string
  workflow_step_id?: string | null
  name: string
  description: string
  artifact_type: string
  locations: Array<Record<string, unknown>>
  lifecycle_status: 'registered' | 'available' | 'verified' | 'missing' | 'archived'
  source: Record<string, unknown>
  metadata: Record<string, unknown>
  content_urls: ArtifactContentUrl[]
  created_at: string
  updated_at: string
}

export type AgentRunStatus =
  | 'queued'
  | 'running'
  | 'cancelling'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'orphaned'

export interface AgentRunRecord {
  agent_run_id: string
  project_id: string
  conversation_id: string
  simulation_case_id?: string | null
  workflow_step_id?: string | null
  status: AgentRunStatus
  trigger_type?: string
  trace_id?: string | null
  result_summary?: string
  error?: string | Record<string, unknown> | null
  metadata?: Record<string, unknown>
  created_at: string
  updated_at?: string
  started_at?: string | null
  finished_at?: string | null
  last_event_id: number
}

export type AgentRunEventData = Record<string, unknown>

export interface ConversationState {
  projectId: string
  conversationId: string
  title: string
  summary: string
  createdAt: number
  messages: Message[]
  activeSimulationCaseId?: string | null
  activeWorkflowStepId?: string | null
  status: 'idle' | 'running' | 'completed' | 'failed'
  activeAgentRunId?: string | null
  activeMessageId?: string | null
  lastEventId?: number
}

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: number
  messageId?: string
  agentRunId?: string | null
  isStreaming?: boolean
  toolCalls?: ToolCallLog[]
  finalSummary?: string
  /** 工具循环期间 AI 的中间思考文本（finalSummary 之前的内容） */
  toolContent?: string
  /** AgentRun readable.log 的原始文本，用于终端日志视图 */
  rawLogContent?: string
  /** 已读取的 readable.log 字节偏移 */
  rawLogSize?: number
}

export interface ModelConfig {
  provider: '' | 'openai' | 'anthropic' | 'deepseek'
  model: string
  apiKey: string
  baseUrl: string
  temperature: number
  maxTokens: number
  systemPrompt: string
}

export interface ServerConfig {
  username: string
  host: string
  port: number
  auth_type: 'password' | 'key'
  password: string
  identity_file: string
}

export interface WrfConfig {
  home: string
  wps_dir: string
  wrf_exe_dir: string
  wrf_run_dir: string
}

export interface LocalConfig {
  state_dir: string
  data_dir: string
  log_dir: string
}

export interface DataConfig {
  type: 'ERA5' | 'GFS'
  local_path: string
  remote_path: string
  palmpy_input_dir_remote: string
  palmpy_input_dir_local: string
}

export interface PalmConfig {
  home: string
  palmpy_dir: string
  wrf4palm_dir: string
}

export interface WebConfig {
  enabled: boolean
  search_provider: string
  search_api_key: string
  timeout_seconds: number
  max_results: number
  max_page_chars: number
  max_page_bytes: number
}

export interface UserConfig {
  ai: ModelConfig
  server: ServerConfig
  wrf: WrfConfig
  palm: PalmConfig
  local: LocalConfig
  data: DataConfig
  web: WebConfig
}

export type AgentStatus = 'idle' | 'thinking' | 'responding'
export type Theme = 'dark' | 'light'

export interface ProgressData {
  /** 进度类型标签 */
  label: string
  /** 进度百分比 0-100，0=启动中，-1=错误，100=完成 */
  percent: number
  /** 当前模拟/传输时间描述（如 "01:30:00" 或 "2025-01-08 01:30"） */
  currentTime?: string
  /** 已用秒数 */
  elapsed?: number
  /** 预计剩余秒数 */
  eta?: number
  /** 错误信息 */
  error?: string
  /** 传输字节（下载/上传） */
  transferred?: number
  /** 总字节 */
  total?: number
  /** 当前文件名（上传时） */
  currentFile?: string
  /** 原始进度行文本（PALM RUN_CONTROL） */
  progressLine?: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface DocFile {
  id: string
  title: string
  filename: string
}

export interface DocCategory {
  category: string
  label: string
  files: DocFile[]
}

export interface EvolutionEvaluation {
  passed: boolean
  score: number
  baseline_score: number
  total_cases: number
  applicable_cases: number
  no_regression: boolean
  has_evidence: boolean
}

export interface EvolutionCandidate {
  id: string
  title: string
  summary: string
  status: 'candidate' | 'approved' | 'published' | 'rejected'
  version: number
  conditions: Record<string, unknown>
  recommended_params: Record<string, unknown>
  evidence: string[]
  tags: string[]
  evaluation?: EvolutionEvaluation | null
  updated_at?: string
}

export interface EvolutionSkill extends EvolutionCandidate {
  status: 'published'
  published_at?: string
  candidate_id?: string
}

export interface AgentTraceSummary {
  agent_run_id: string
  project_id: string
  conversation_id: string
  status: string
  started_at: string
  finished_at?: string
  user_input?: string
  tool_call_count: number
  trace_id?: string | null
  result_summary?: string
  error?: string | Record<string, unknown> | null
}
