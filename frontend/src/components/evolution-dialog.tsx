import { useCallback, useEffect, useState } from 'react'
import {
  fetchAgentRuns,
  fetchEvolution,
  postEvolutionAction,
} from '../lib/api'
import { useChatStore } from '../store/chat'
import type {
  AgentTraceSummary,
  EvolutionCandidate,
  EvolutionSkill,
} from '../types'
import { Button } from './ui/button'

interface EvolutionDialogProps {
  open: boolean
  onClose: () => void
}

type Tab = 'candidates' | 'skills' | 'traces'

function StatusBadge({ status }: { status: string }) {
  const tone = status === 'published' || status === 'completed'
    ? 'bg-emerald-500/10 text-emerald-500'
    : status === 'approved'
      ? 'bg-sky-500/10 text-sky-400'
      : status === 'rejected' || status === 'failed'
        ? 'bg-red-500/10 text-red-400'
        : 'bg-amber-500/10 text-amber-400'
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${tone}`}>{status}</span>
}

function JsonSummary({ value }: { value: Record<string, unknown> }) {
  const entries = Object.entries(value)
  if (entries.length === 0) return <span className="text-muted-foreground">无</span>
  return (
    <div className="flex flex-wrap gap-1.5">
      {entries.map(([key, item]) => (
        <code key={key} className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-foreground">
          {key}={JSON.stringify(item)}
        </code>
      ))}
    </div>
  )
}

export function EvolutionDialog({ open, onClose }: EvolutionDialogProps) {
  const currentProjectId = useChatStore((s) => s.currentProjectId)
  const currentConversationId = useChatStore((s) => s.currentConversationId)
  const [tab, setTab] = useState<Tab>('candidates')
  const [candidates, setCandidates] = useState<EvolutionCandidate[]>([])
  const [skills, setSkills] = useState<EvolutionSkill[]>([])
  const [traces, setTraces] = useState<AgentTraceSummary[]>([])
  const [loading, setLoading] = useState(false)
  const [actionId, setActionId] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    const [nextCandidates, nextSkills, nextTraces] = await Promise.all([
      fetchEvolution('candidates'),
      fetchEvolution('skills'),
      currentProjectId && currentConversationId
        ? fetchAgentRuns(currentProjectId, currentConversationId)
        : Promise.resolve([]),
    ])
    setCandidates(nextCandidates)
    setSkills(nextSkills)
    setTraces(nextTraces)
    setLoading(false)
  }, [currentProjectId, currentConversationId])

  useEffect(() => {
    if (open) void refresh()
  }, [open, refresh])

  useEffect(() => {
    if (!open) return
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [open, onClose])

  const runAction = useCallback(async (id: string, action: () => Promise<boolean>, message: string) => {
    setActionId(id)
    setNotice('')
    const ok = await action()
    setNotice(ok ? message : '操作失败，请检查候选状态或后端日志。')
    setActionId('')
    if (ok) await refresh()
  }, [refresh])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-background">
      <header className="flex items-center justify-between border-b border-border px-5 py-3">
        <div>
          <h2 className="text-sm font-semibold text-foreground">进化中心</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">Trace 证据、候选评测、人工发布与版本回滚</p>
        </div>
        <button
          onClick={onClose}
          aria-label="关闭进化中心"
          className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </header>

      <div className="flex items-center gap-1 border-b border-border px-5 py-2">
        {([
          ['candidates', `候选 ${candidates.length}`],
          ['skills', `已发布 Skill ${skills.length}`],
          ['traces', `Trace ${traces.length}`],
        ] as const).map(([value, label]) => (
          <button
            key={value}
            onClick={() => setTab(value)}
            className={`rounded-md px-3 py-1.5 text-xs transition-colors ${
              tab === value ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            {label}
          </button>
        ))}
        <Button variant="ghost" size="sm" className="ml-auto" onClick={() => void refresh()} disabled={loading}>
          {loading ? '刷新中' : '刷新'}
        </Button>
      </div>

      {notice ? (
        <div className="border-b border-border bg-muted/40 px-5 py-2 text-xs text-foreground">{notice}</div>
      ) : null}

      <main className="flex-1 overflow-y-auto p-5">
        {loading && candidates.length === 0 && skills.length === 0 && traces.length === 0 ? (
          <div className="py-16 text-center text-sm text-muted-foreground">正在加载进化数据...</div>
        ) : null}

        {tab === 'candidates' ? (
          <div className="grid gap-3">
            {candidates.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
                暂无候选。通过质量门的模拟 Trace 会自动提炼候选经验。
              </div>
            ) : candidates.map((candidate) => (
              <article key={candidate.id} className="rounded-lg border border-border bg-card p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-medium text-foreground">{candidate.title}</h3>
                      <StatusBadge status={candidate.status} />
                    </div>
                    <p className="mt-1 max-w-4xl text-xs leading-5 text-muted-foreground">{candidate.summary}</p>
                  </div>
                  <span className="shrink-0 font-mono text-[10px] text-muted-foreground">{candidate.id}</span>
                </div>
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  <div>
                    <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">适用条件</div>
                    <JsonSummary value={candidate.conditions} />
                  </div>
                  <div>
                    <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">建议参数</div>
                    <JsonSummary value={candidate.recommended_params} />
                  </div>
                </div>
                <div className="mt-3 flex items-center gap-2 border-t border-border pt-3">
                  <span className="mr-auto text-xs text-muted-foreground">
                    证据 {candidate.evidence?.length || 0} 条
                    {candidate.evaluation ? ` · 评测 ${Math.round(candidate.evaluation.score * 100)}%` : ''}
                  </span>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={actionId === candidate.id || candidate.status === 'published' || candidate.status === 'rejected'}
                    onClick={() => void runAction(
                      candidate.id,
                      () => postEvolutionAction('candidates', candidate.id, 'evaluate'),
                      '评测完成，结果已写入候选记录。',
                    )}
                  >
                    评测
                  </Button>
                  <Button
                    size="sm"
                    disabled={actionId === candidate.id || !candidate.evaluation?.passed || candidate.status === 'published'}
                    onClick={() => {
                      if (!window.confirm('确认发布这个候选为生产 Skill？发布后可能影响后续参数补全。')) return
                      void runAction(
                        candidate.id,
                        () => postEvolutionAction('candidates', candidate.id, 'publish', { confirm: true }),
                        '候选已发布为生产 Skill。',
                      )
                    }}
                  >
                    发布
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    disabled={actionId === candidate.id || candidate.status === 'published' || candidate.status === 'rejected'}
                    onClick={() => {
                      const reason = window.prompt('请输入拒绝原因：')
                      if (!reason) return
                      void runAction(
                        candidate.id,
                        () => postEvolutionAction('candidates', candidate.id, 'reject', { reason }),
                        '候选已拒绝。',
                      )
                    }}
                  >
                    拒绝
                  </Button>
                </div>
              </article>
            ))}
          </div>
        ) : null}

        {tab === 'skills' ? (
          <div className="grid gap-3">
            {skills.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
                暂无已发布 Skill。
              </div>
            ) : skills.map((skill) => (
              <article key={skill.id} className="rounded-lg border border-border bg-card p-4">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-medium text-foreground">{skill.title}</h3>
                  <StatusBadge status={skill.status} />
                  <span className="text-xs text-muted-foreground">v{skill.version}</span>
                </div>
                <div className="mt-3">
                  <JsonSummary value={skill.recommended_params} />
                </div>
                <div className="mt-3 flex items-center border-t border-border pt-3">
                  <span className="mr-auto text-xs text-muted-foreground">
                    评测 {Math.round((skill.evaluation?.score || 0) * 100)}%
                  </span>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={actionId === skill.id}
                    onClick={() => {
                      if (!window.confirm('确认回滚到上一个已归档版本？')) return
                      void runAction(skill.id, () => postEvolutionAction('skills', skill.id, 'rollback', { confirm: true }), 'Skill 已回滚。')
                    }}
                  >
                    回滚
                  </Button>
                </div>
              </article>
            ))}
          </div>
        ) : null}

        {tab === 'traces' ? (
          <div className="overflow-hidden rounded-lg border border-border bg-card">
            {traces.length === 0 ? (
              <div className="p-10 text-center text-sm text-muted-foreground">暂无结构化 Trace。</div>
            ) : traces.map((trace) => (
              <div key={`${trace.project_id}/${trace.conversation_id}/${trace.agent_run_id}`} className="flex items-center gap-4 border-b border-border px-4 py-3 last:border-b-0">
                <StatusBadge status={trace.status} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm text-foreground">{trace.user_input || '无用户输入摘要'}</div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    {trace.project_id} · {trace.conversation_id} · {trace.agent_run_id} · {trace.tool_call_count} 次工具调用
                  </div>
                </div>
                <time className="shrink-0 text-xs text-muted-foreground">
                  {trace.started_at ? new Date(trace.started_at).toLocaleString() : ''}
                </time>
              </div>
            ))}
          </div>
        ) : null}
      </main>
    </div>
  )
}
