import { useState, useEffect } from 'react'
import { Sidebar } from './components/sidebar'
import { ChatArea } from './components/chat-area'
import { SettingsDialog } from './components/settings-dialog'
import { DocsDialog } from './components/docs-dialog'
import { EvolutionDialog } from './components/evolution-dialog'
import { KnowledgeDialog } from './components/knowledge-dialog'
import { useChatStore } from './store/chat'
import { getConfig } from './lib/api'
import type { UserConfig } from './types'

// 页面开始加载的时间戳（用于 splash 最短展示时长计算）
const START_TIME = Date.now()

function App() {
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [docsOpen, setDocsOpen] = useState(false)
  const [evolutionOpen, setEvolutionOpen] = useState(false)
  const [knowledgeOpen, setKnowledgeOpen] = useState(false)
  const updateConfig = useChatStore((s) => s.updateConfig)

  // Hide splash after at least MIN_SPLASH_MS milliseconds
  useEffect(() => {
    const MIN_SPLASH_MS = 2000
    const elapsed = Date.now() - START_TIME
    const remaining = Math.max(0, MIN_SPLASH_MS - elapsed)

    const timer = setTimeout(() => {
      const el = document.getElementById('splash')
      if (el) el.classList.add('hidden')
    }, remaining)

    return () => clearTimeout(timer)
  }, [])

  // On startup, try to sync config from backend
  useEffect(() => {
    let cancelled = false
    getConfig().then((backendConfig) => {
      if (cancelled || !backendConfig) return

      // Map backend config format to UserConfig format
      const merged: Partial<UserConfig> = {}
      const ai = backendConfig.ai
      if (ai) {
        merged.ai = {
          provider: ai.provider || 'openai',
          model: ai.model || 'deepseek-chat',
          apiKey: ai.api_key || '',
          baseUrl: ai.base_url || '',
          temperature: ai.temperature ?? 0.7,
          maxTokens: ai.max_tokens ?? 16384,
          systemPrompt: ai.system_prompt || '',
        }
      }
      const server = backendConfig.server
      if (server) {
        merged.server = {
          username: server.username || '',
          host: server.host || '',
          port: server.port ?? 22,
          auth_type: server.auth_type === 'key' ? 'key' : 'password',
          password: server.password || '',
          identity_file: server.identity_file || '',
        }
      }
      const wrf = backendConfig.wrf
      if (wrf) {
        merged.wrf = {
          home: wrf.home || '',
          wps_dir: wrf.wps_dir || '',
          wrf_exe_dir: wrf.wrf_exe_dir || '',
          wrf_run_dir: wrf.wrf_run_dir || '',
        }
      }
      const palm = backendConfig.palm
      if (palm) {
        merged.palm = {
          home: palm.home || '',
          palmpy_dir: palm.palmpy_dir || '',
          wrf4palm_dir: palm.wrf4palm_dir || '',
        }
      }
      const local = backendConfig.local
      if (local) {
        merged.local = {
          state_dir: local.state_dir || '',
          data_dir: local.data_dir || '',
          log_dir: local.log_dir || '',
        }
      }
      const data = backendConfig.data
      if (data) {
        merged.data = {
          type: data.type || 'ERA5',
          local_path: data.local_path || '',
          remote_path: data.remote_path || '',
          palmpy_input_dir_remote: data.palmpy_input_dir_remote || '',
          palmpy_input_dir_local: data.palmpy_input_dir_local || '',
        }
      }
      const web = backendConfig.web
      if (web) {
        merged.web = {
          enabled: web.enabled ?? true,
          search_provider: web.search_provider || 'tavily',
          search_api_key: web.search_api_key || '',
          timeout_seconds: web.timeout_seconds ?? 30,
          max_results: web.max_results ?? 5,
          max_page_chars: web.max_page_chars ?? 20000,
          max_page_bytes: web.max_page_bytes ?? 2000000,
        }
      }
      updateConfig(merged)
    }).catch(() => {
      // Backend not available — use local config
    })
    return () => { cancelled = true }
  }, [updateConfig])

  return (
    <div className="flex h-screen w-screen overflow-hidden">
      <div className="w-[260px] shrink-0">
        <Sidebar
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenDocs={() => setDocsOpen(true)}
          onOpenEvolution={() => setEvolutionOpen(true)}
          onOpenKnowledge={() => setKnowledgeOpen(true)}
        />
      </div>
      <div className="flex-1 min-w-0">
        <ChatArea />
      </div>
      <SettingsDialog open={settingsOpen} onClose={() => setSettingsOpen(false)} />
      <DocsDialog open={docsOpen} onClose={() => setDocsOpen(false)} />
      <EvolutionDialog open={evolutionOpen} onClose={() => setEvolutionOpen(false)} />
      <KnowledgeDialog open={knowledgeOpen} onClose={() => setKnowledgeOpen(false)} />
    </div>
  )
}

export default App
