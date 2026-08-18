import { clsx, type ClassValue } from 'clsx'
import type {
  ModelConfig,
  ServerConfig,
  WrfConfig,
  LocalConfig,
  DataConfig,
  PalmConfig,
  UserConfig,
  WebConfig,
} from '../types'

export function cn(...inputs: ClassValue[]) {
  return clsx(inputs)
}

export function generateId(): string {
  const now = new Date()
  const pad = (value: number) => value.toString().padStart(2, '0')
  const timestamp = [
    now.getFullYear(),
    pad(now.getMonth() + 1),
    pad(now.getDate()),
  ].join('') + '_' + [
    pad(now.getHours()),
    pad(now.getMinutes()),
    pad(now.getSeconds()),
  ].join('')
  return `${timestamp}_${Math.random().toString(16).slice(2, 8)}`
}

export const DEFAULT_MODEL_CONFIG: ModelConfig = {
  provider: '',
  model: '',
  apiKey: '',
  baseUrl: '',
  temperature: 0.7,
  maxTokens: 4096,
  systemPrompt: '',
}

export const DEFAULT_SERVER_CONFIG: ServerConfig = {
  username: '',
  host: '',
  port: 22,
  auth_type: 'password',
  password: '',
  identity_file: '',
}

export const DEFAULT_WRF_CONFIG: WrfConfig = {
  home: '',
  wps_dir: 'WPS',
  wrf_exe_dir: 'WRF/main',
  wrf_run_dir: 'WRF/test/em_real',
}

export const DEFAULT_LOCAL_CONFIG: LocalConfig = {
  state_dir: 'data/state',
  data_dir: 'data',
  log_dir: 'data/logs',
}

export const DEFAULT_DATA_CONFIG: DataConfig = {
  type: 'ERA5',
  local_path: '',
  remote_path: '',
  palmpy_input_dir_remote: '',
  palmpy_input_dir_local: '',
}

export const DEFAULT_PALM_CONFIG: PalmConfig = {
  home: '',
  palmpy_dir: 'PALMPY',
  wrf4palm_dir: 'WRF4PALM',
}

export const DEFAULT_WEB_CONFIG: WebConfig = {
  enabled: true,
  search_provider: 'tavily',
  search_api_key: '',
  timeout_seconds: 30,
  max_results: 5,
  max_page_chars: 20000,
  max_page_bytes: 2000000,
}

export const DEFAULT_USER_CONFIG: UserConfig = {
  ai: DEFAULT_MODEL_CONFIG,
  server: DEFAULT_SERVER_CONFIG,
  wrf: DEFAULT_WRF_CONFIG,
  palm: DEFAULT_PALM_CONFIG,
  local: DEFAULT_LOCAL_CONFIG,
  data: DEFAULT_DATA_CONFIG,
  web: DEFAULT_WEB_CONFIG,
}
