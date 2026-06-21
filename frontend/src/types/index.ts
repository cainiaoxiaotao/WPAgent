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

export interface Session {
  id: string
  title: string
  createdAt: number
  messages: Message[]
  /** 案例 ID，与 id 相同（一个 Project = 一个 case） */
  caseId: string
  /** 试验计数器，自动递增 */
  trialCounter: number
  /** 活跃的 plan_id（如有） */
  planId: string | null
  /** 项目状态 */
  status: 'idle' | 'running' | 'completed' | 'failed'
  /** 后端独立 Job；页面刷新后用它恢复订阅 */
  activeJobId?: string | null
  /** 当前 Job 对应的 assistant 消息 */
  activeMessageId?: string | null
  /** 已消费的持久化事件序号 */
  lastEventId?: number
}

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: number
  isStreaming?: boolean
  toolCalls?: ToolCallLog[]
  finalSummary?: string
  /** 工具循环期间 AI 的中间思考文本（finalSummary 之前的内容） */
  toolContent?: string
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
  ssh_alias: string
  username: string
  host: string
  port: number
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

export interface UserConfig {
  ai: ModelConfig
  server: ServerConfig
  wrf: WrfConfig
  palm: PalmConfig
  local: LocalConfig
  data: DataConfig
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
  run_id: string
  project_id: string
  status: string
  started_at: string
  finished_at?: string
  user_input: string
  tool_call_count: number
  path: string
}
