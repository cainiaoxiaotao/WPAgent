import { useState, useEffect } from 'react'
import { Dialog } from './ui/dialog'
import { useChatStore } from '../store/chat'

interface SettingsDialogProps {
  open: boolean
  onClose: () => void
}

function ConfigRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(10rem,14rem)_minmax(0,1fr)] items-center gap-x-6 gap-y-1">
      <span className="min-w-0 break-words text-sm text-muted-foreground font-mono leading-snug">{label}</span>
      <div className="min-w-0">{children}</div>
    </div>
  )
}

function TextInput({ value, onSave, placeholder, type }: {
  value: string
  onSave: (v: string) => void
  placeholder?: string
  type?: string
}) {
  const [local, setLocal] = useState(value)

  useEffect(() => { setLocal(value) }, [value])

  return (
    <input
      type={type || 'text'}
      value={local}
      onChange={(e) => setLocal(e.target.value)}
      onBlur={() => onSave(local)}
      placeholder={placeholder}
      className="flex h-9 w-full rounded-lg border border-input bg-transparent px-3 py-1 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    />
  )
}

function NumberInput({ value, onSave, placeholder }: {
  value: number
  onSave: (v: number) => void
  placeholder?: string
}) {
  const [local, setLocal] = useState(String(value))

  useEffect(() => { setLocal(String(value)) }, [value])

  return (
    <input
      type="text"
      value={local}
      onChange={(e) => setLocal(e.target.value)}
      onBlur={() => onSave(parseInt(local) || 22)}
      placeholder={placeholder}
      className="flex h-9 w-full rounded-lg border border-input bg-transparent px-3 py-1 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    />
  )
}

function Select({ value, onChange, options }: {
  value: string
  onChange: (v: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="flex h-9 w-full rounded-lg border border-input bg-transparent px-3 py-1 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&>option]:bg-card"
    >
      {options.map((opt) => (
        <option key={opt.value} value={opt.value}>{opt.label}</option>
      ))}
    </select>
  )
}

function SectionTitle({ children }: { children: string }) {
  return (
    <div className="text-sm font-bold text-foreground mb-3">{children}</div>
  )
}

export function SettingsDialog({ open, onClose }: SettingsDialogProps) {
  const userConfig = useChatStore((s) => s.userConfig)
  const updateConfig = useChatStore((s) => s.updateConfig)
  const theme = useChatStore((s) => s.theme)
  const setTheme = useChatStore((s) => s.setTheme)

  return (
    <Dialog open={open} onClose={onClose}>
      <div className="divide-y divide-border">
        {/* AI 服务商 */}
        <div className="py-3 first:pt-0">
          <SectionTitle>AI 服务商</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="provider">
              <TextInput
                value={userConfig.ai.provider}
                onSave={(v) => updateConfig({ ai: { ...userConfig.ai, provider: v as 'openai' | 'anthropic' | 'deepseek' } })}
                placeholder="deepseek"
              />
            </ConfigRow>
            <ConfigRow label="model">
              <TextInput
                value={userConfig.ai.model}
                onSave={(v) => updateConfig({ ai: { ...userConfig.ai, model: v } })}
                placeholder="deepseek-chat"
              />
            </ConfigRow>
            <ConfigRow label="api_key">
              <TextInput
                value={userConfig.ai.apiKey}
                onSave={(v) => updateConfig({ ai: { ...userConfig.ai, apiKey: v } })}
                placeholder="YOUR_API_KEY"
                type="password"
              />
            </ConfigRow>
            <ConfigRow label="base_url">
              <TextInput
                value={userConfig.ai.baseUrl}
                onSave={(v) => updateConfig({ ai: { ...userConfig.ai, baseUrl: v } })}
                placeholder="https://api.deepseek.com/v1"
              />
            </ConfigRow>
          </div>
        </div>

        {/* 远程服务器 */}
        <div className="py-3">
          <SectionTitle>远程服务器</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="username">
              <TextInput
                value={userConfig.server.username}
                onSave={(v) => updateConfig({ server: { ...userConfig.server, username: v } })}
                placeholder="user"
              />
            </ConfigRow>
            <ConfigRow label="host">
              <TextInput
                value={userConfig.server.host}
                onSave={(v) => updateConfig({ server: { ...userConfig.server, host: v } })}
                placeholder="example.host"
              />
            </ConfigRow>
            <ConfigRow label="port">
              <NumberInput
                value={userConfig.server.port}
                onSave={(v) => updateConfig({ server: { ...userConfig.server, port: v } })}
              />
            </ConfigRow>
            <ConfigRow label="auth_type">
              <Select
                value={userConfig.server.auth_type}
                onChange={(v) => updateConfig({
                  server: {
                    ...userConfig.server,
                    auth_type: v as 'password' | 'key',
                  },
                })}
                options={[
                  { value: 'password', label: '密码' },
                  { value: 'key', label: '私钥' },
                ]}
              />
            </ConfigRow>
            {userConfig.server.auth_type === 'password' ? (
              <ConfigRow label="password">
                <TextInput
                  value={userConfig.server.password}
                  onSave={(v) => updateConfig({ server: { ...userConfig.server, password: v } })}
                  placeholder="SSH 密码"
                  type="password"
                />
              </ConfigRow>
            ) : (
              <ConfigRow label="identity_file">
                <TextInput
                  value={userConfig.server.identity_file}
                  onSave={(v) => updateConfig({ server: { ...userConfig.server, identity_file: v } })}
                  placeholder="C:/Users/name/.ssh/id_ed25519"
                />
              </ConfigRow>
            )}
          </div>
        </div>

        {/* WRF 路径 */}
        <div className="py-3">
          <SectionTitle>WRF 路径</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="home">
              <TextInput
                value={userConfig.wrf.home}
                onSave={(v) => updateConfig({ wrf: { ...userConfig.wrf, home: v } })}
                placeholder="/home/user/wpagent-project"
              />
            </ConfigRow>
            <ConfigRow label="wps_dir">
              <TextInput
                value={userConfig.wrf.wps_dir}
                onSave={(v) => updateConfig({ wrf: { ...userConfig.wrf, wps_dir: v } })}
                placeholder="WPS"
              />
            </ConfigRow>
            <ConfigRow label="wrf_exe_dir">
              <TextInput
                value={userConfig.wrf.wrf_exe_dir}
                onSave={(v) => updateConfig({ wrf: { ...userConfig.wrf, wrf_exe_dir: v } })}
                placeholder="WRF/main"
              />
            </ConfigRow>
            <ConfigRow label="wrf_run_dir">
              <TextInput
                value={userConfig.wrf.wrf_run_dir}
                onSave={(v) => updateConfig({ wrf: { ...userConfig.wrf, wrf_run_dir: v } })}
                placeholder="WRF/test/em_real"
              />
            </ConfigRow>
          </div>
        </div>

        {/* PALM 路径 */}
        <div className="py-3">
          <SectionTitle>PALM 路径</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="home">
              <TextInput
                value={userConfig.palm.home}
                onSave={(v) => updateConfig({ palm: { ...userConfig.palm, home: v } })}
                placeholder="/home/user/palm"
              />
            </ConfigRow>
            <ConfigRow label="palmpy_dir">
              <TextInput
                value={userConfig.palm.palmpy_dir}
                onSave={(v) => updateConfig({ palm: { ...userConfig.palm, palmpy_dir: v } })}
                placeholder="PALMPY"
              />
            </ConfigRow>
            <ConfigRow label="wrf4palm_dir">
              <TextInput
                value={userConfig.palm.wrf4palm_dir}
                onSave={(v) => updateConfig({ palm: { ...userConfig.palm, wrf4palm_dir: v } })}
                placeholder="WRF4PALM"
              />
            </ConfigRow>
          </div>
        </div>

        {/* 本地路径 */}
        <div className="py-3">
          <SectionTitle>本地路径</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="state_dir">
              <TextInput
                value={userConfig.local.state_dir}
                onSave={(v) => updateConfig({ local: { ...userConfig.local, state_dir: v } })}
                placeholder="data/state"
              />
            </ConfigRow>
            <ConfigRow label="data_dir">
              <TextInput
                value={userConfig.local.data_dir}
                onSave={(v) => updateConfig({ local: { ...userConfig.local, data_dir: v } })}
                placeholder="data"
              />
            </ConfigRow>
            <ConfigRow label="log_dir">
              <TextInput
                value={userConfig.local.log_dir}
                onSave={(v) => updateConfig({ local: { ...userConfig.local, log_dir: v } })}
                placeholder="data/logs"
              />
            </ConfigRow>
          </div>
        </div>

        {/* 气象数据源 */}
        <div className="py-3">
          <SectionTitle>气象数据源</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="type">
              <Select
                value={userConfig.data.type}
                onChange={(v) => updateConfig({ data: { ...userConfig.data, type: v as 'ERA5' | 'GFS' } })}
                options={[
                  { value: 'ERA5', label: 'ERA5' },
                  { value: 'GFS', label: 'GFS' },
                ]}
              />
            </ConfigRow>
            <ConfigRow label="local_path">
              <TextInput
                value={userConfig.data.local_path}
                onSave={(v) => updateConfig({ data: { ...userConfig.data, local_path: v } })}
                placeholder="data/sources/era5"
              />
            </ConfigRow>
            <ConfigRow label="remote_path">
              <TextInput
                value={userConfig.data.remote_path}
                onSave={(v) => updateConfig({ data: { ...userConfig.data, remote_path: v } })}
                placeholder="/home/user/wpagent-project/data/era5"
              />
            </ConfigRow>
            <ConfigRow label="palmpy_input_dir_remote">
              <TextInput
                value={userConfig.data.palmpy_input_dir_remote}
                onSave={(v) => updateConfig({ data: { ...userConfig.data, palmpy_input_dir_remote: v } })}
                placeholder="/home/user/wpagent-project/data/palm_input"
              />
            </ConfigRow>
            <ConfigRow label="palmpy_input_dir_local">
              <TextInput
                value={userConfig.data.palmpy_input_dir_local}
                onSave={(v) => updateConfig({ data: { ...userConfig.data, palmpy_input_dir_local: v } })}
                placeholder="data/palm_prep/inputs"
              />
            </ConfigRow>
          </div>
        </div>

        {/* Web 搜索 */}
        <div className="py-3">
          <SectionTitle>Web 搜索</SectionTitle>
          <div className="space-y-2">
            <ConfigRow label="search_provider">
              <TextInput
                value={userConfig.web.search_provider}
                onSave={(v) => updateConfig({ web: { ...userConfig.web, search_provider: v } })}
                placeholder="tavily"
              />
            </ConfigRow>
            <ConfigRow label="search_api_key">
              <TextInput
                value={userConfig.web.search_api_key}
                onSave={(v) => updateConfig({ web: { ...userConfig.web, search_api_key: v } })}
                placeholder="YOUR_SEARCH_API_KEY"
                type="password"
              />
            </ConfigRow>
            <ConfigRow label="max_results">
              <NumberInput
                value={userConfig.web.max_results}
                onSave={(v) => updateConfig({ web: { ...userConfig.web, max_results: v } })}
              />
            </ConfigRow>
          </div>
        </div>

        {/* 外观 */}
        <div className="py-3">
          <SectionTitle>外观</SectionTitle>
          <ConfigRow label="深色模式">
            <button
              type="button"
              role="switch"
              aria-checked={theme === 'dark'}
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
              className={
                'relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors ' +
                (theme === 'dark' ? 'bg-[#22c55e]' : 'bg-border')
              }
            >
              <span className={
                'inline-block h-4 w-4 rounded-full bg-white transition-transform ' +
                (theme === 'dark' ? 'translate-x-[1.375rem]' : 'translate-x-[0.25rem]')
              } />
            </button>
          </ConfigRow>
        </div>
      </div>
    </Dialog>
  )
}
