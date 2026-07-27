import { useState, useRef, useEffect, useCallback } from 'react'
import { useChatStore } from '../store/chat'
import { cn } from '../lib/utils'
import type { ConversationState } from '../types'

interface SidebarProps {
  onOpenSettings: () => void
  onOpenDocs: () => void
  onOpenEvolution: () => void
  onOpenKnowledge: () => void
}

function formatDate(ts: number): string {
  const d = new Date(ts)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function timeAgo(ts: number): string {
  const diff = Date.now() - ts
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return '刚刚'
  if (mins < 60) return `${mins} 分钟前`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours} 小时前`
  return `${Math.floor(hours / 24)} 天前`
}

function ConversationDetail({ conversation, onClose }: { conversation: ConversationState; onClose: () => void }) {
  const rows: [string, string][] = [
    ['标题', conversation.title],
    ['Project ID', conversation.projectId],
    ['Conversation ID', conversation.conversationId],
    ['SimulationCase', conversation.activeSimulationCaseId || '无'],
    ['WorkflowStep', conversation.activeWorkflowStepId || '无'],
    ['AgentRun', conversation.activeAgentRunId || '无'],
    ['状态', conversation.status],
    ['创建时间', `${formatDate(conversation.createdAt)} (${timeAgo(conversation.createdAt)})`],
    ['消息数', `${conversation.messages.length} 条`],
    ['事件序号', `${conversation.lastEventId ?? 0}`],
  ]

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"
      onClick={onClose}
    >
      <div
        className="w-[30rem] max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-card p-4 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-bold text-foreground">对话详情</h3>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="space-y-1.5">
          {rows.map(([label, value]) => (
            <div key={label} className="grid grid-cols-[9rem_minmax(0,1fr)] items-start gap-x-4 text-xs">
              <span className="text-muted-foreground">{label}</span>
              <span className="min-w-0 break-all font-mono text-foreground">{value}</span>
            </div>
          ))}
        </div>

        <div className="mt-3 flex gap-2 border-t border-border pt-2">
          <button
            onClick={() => { navigator.clipboard.writeText(conversation.conversationId); onClose() }}
            className="flex-1 rounded-lg border border-border px-2 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            复制 ID
          </button>
          <button
            onClick={() => {
              navigator.clipboard.writeText(JSON.stringify({
                projectId: conversation.projectId,
                conversationId: conversation.conversationId,
                activeSimulationCaseId: conversation.activeSimulationCaseId,
                activeWorkflowStepId: conversation.activeWorkflowStepId,
                activeAgentRunId: conversation.activeAgentRunId,
                status: conversation.status,
                createdAt: conversation.createdAt,
                messageCount: conversation.messages.length,
              }, null, 2))
              onClose()
            }}
            className="flex-1 rounded-lg border border-border px-2 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            复制全部
          </button>
        </div>
      </div>
    </div>
  )
}

function NewConversationDialog({
  open,
  onClose,
  onCreate,
}: {
  open: boolean
  onClose: () => void
  onCreate: (title: string) => void
}) {
  const [title, setTitle] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!open) {
      setTitle('')
      return
    }
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0)
    return () => window.clearTimeout(timer)
  }, [open])

  if (!open) return null

  const submit = () => {
    onCreate(title)
    onClose()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"
      onClick={onClose}
    >
      <div
        className="w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-card p-4 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-bold text-foreground">新对话</h3>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        <label className="mb-1.5 block text-xs text-muted-foreground">对话名称</label>
        <input
          ref={inputRef}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') submit()
            if (e.key === 'Escape') onClose()
          }}
          placeholder="输入新对话名称"
          className="h-9 w-full rounded-lg border border-input bg-transparent px-3 py-1 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />

        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            取消
          </button>
          <button
            type="button"
            onClick={submit}
            className="rounded-lg bg-[#22c55e] px-3 py-1.5 text-xs font-medium text-white transition-colors hover:brightness-110"
          >
            创建
          </button>
        </div>
      </div>
    </div>
  )
}

function ContextMenu({
  x, y,
  onClose, onDetail, onRename, onDelete,
}: {
  x: number; y: number
  onClose: () => void
  onDetail: () => void
  onRename: () => void
  onDelete: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose()
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [onClose])

  const left = Math.min(x, window.innerWidth - 180)
  const top = Math.min(y, window.innerHeight - 160)

  return (
    <div
      ref={ref}
      className="fixed z-50 w-44 rounded-lg border border-border bg-card py-1 shadow-xl"
      style={{ left, top }}
    >
      <button
        onClick={() => { onDetail(); onClose() }}
        className="flex w-full items-center gap-2 px-3 py-2 text-xs text-foreground transition-colors hover:bg-muted"
      >
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="10" />
          <path d="M12 16v-4M12 8h.01" />
        </svg>
        查看详情
      </button>
      <button
        onClick={() => { onRename(); onClose() }}
        className="flex w-full items-center gap-2 px-3 py-2 text-xs text-foreground transition-colors hover:bg-muted"
      >
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
          <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
        </svg>
        重命名
      </button>
      <div className="mx-2 my-1 border-t border-border" />
      <button
        onClick={() => { onDelete(); onClose() }}
        className="flex w-full items-center gap-2 px-3 py-2 text-xs text-red-400 transition-colors hover:bg-red-400/10"
      >
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
        </svg>
        删除
      </button>
    </div>
  )
}

export function Sidebar({ onOpenSettings, onOpenDocs, onOpenEvolution, onOpenKnowledge }: SidebarProps) {
  const conversations = useChatStore((s) => s.conversations)
  const currentConversationId = useChatStore((s) => s.currentConversationId)
  const switchConversation = useChatStore((s) => s.switchConversation)
  const deleteConversation = useChatStore((s) => s.deleteConversation)
  const newConversation = useChatStore((s) => s.newConversation)
  const renameConversation = useChatStore((s) => s.renameConversation)

  const [editingId, setEditingId] = useState<string | null>(null)
  const [editValue, setEditValue] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  const [contextMenu, setContextMenu] = useState<{ x: number; y: number; conversation: ConversationState } | null>(null)
  const [detailConversation, setDetailConversation] = useState<ConversationState | null>(null)
  const [showNewConversationDialog, setShowNewConversationDialog] = useState(false)

  const handleDeleteConversation = (conversationId: string) => {
    const conversation = conversations.find(
      (item) => item.conversationId === conversationId,
    )
    const title = conversation?.title || conversationId
    if (!window.confirm(`确定永久删除对话“${title}”及其全部运行记录吗？`)) {
      return
    }
    void deleteConversation(conversationId).catch((error) => {
      window.alert(error instanceof Error ? error.message : '删除对话失败')
    })
  }

  useEffect(() => {
    if (editingId && inputRef.current) {
      inputRef.current.focus()
      inputRef.current.select()
    }
  }, [editingId])

  // 滚动时关闭右键菜单
  useEffect(() => {
    const onScroll = () => setContextMenu(null)
    const el = document.getElementById('sidebar-scroll')
    if (el) {
      el.addEventListener('scroll', onScroll)
      return () => el.removeEventListener('scroll', onScroll)
    }
  }, [])

  const startEditing = useCallback((id: string, currentTitle: string) => {
    setEditingId(id)
    setEditValue(currentTitle)
  }, [])

  const commitEdit = useCallback(() => {
    if (editingId) {
      renameConversation(editingId, editValue)
      setEditingId(null)
      setEditValue('')
    }
  }, [editingId, editValue, renameConversation])

  const cancelEdit = useCallback(() => {
    setEditingId(null)
    setEditValue('')
  }, [])

  const handleContextMenu = useCallback((e: React.MouseEvent, conversation: ConversationState) => {
    e.preventDefault()
    e.stopPropagation()
    setContextMenu({ x: e.clientX, y: e.clientY, conversation })
  }, [])

  return (
    <>
      <div className="flex h-full flex-col bg-card">
        {/* New Project button */}
        <div className="px-3 pt-3 pb-2">
          <button
            onClick={() => setShowNewConversationDialog(true)}
            className="flex w-full items-center gap-2 rounded-lg border border-border px-3 py-2.5 text-sm text-foreground transition-colors hover:bg-muted/50"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0">
              <path d="M12 5v14M5 12h14" />
            </svg>
            <span>新对话</span>
          </button>
        </div>

        {/* Conversation list */}
        <div id="sidebar-scroll" className="flex-1 overflow-y-auto px-2 pb-2">
          {conversations.length === 0 && (
            <div className="px-3 py-8 text-center text-xs text-muted-foreground">
              暂无对话
            </div>
          )}
          {conversations.map((conversation) => (
            <div
              key={conversation.conversationId}
              onClick={() => {
                if (editingId && editingId !== conversation.conversationId) {
                  commitEdit()
                }
                switchConversation(conversation.conversationId)
              }}
              onContextMenu={(e) => handleContextMenu(e, conversation)}
              className={cn(
                'group relative flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm transition-colors',
                conversation.conversationId === currentConversationId
                  ? 'bg-muted text-foreground'
                  : 'text-muted-foreground hover:bg-muted/50 hover:text-foreground'
              )}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0 opacity-50">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
              {editingId === conversation.conversationId ? (
                <input
                  ref={inputRef}
                  value={editValue}
                  onChange={(e) => setEditValue(e.target.value)}
                  onKeyDown={(e) => {
                    e.stopPropagation()
                    if (e.key === 'Enter') commitEdit()
                    if (e.key === 'Escape') cancelEdit()
                  }}
                  onBlur={commitEdit}
                  onClick={(e) => e.stopPropagation()}
                  onDoubleClick={(e) => e.stopPropagation()}
                  className="flex-1 truncate bg-transparent text-sm text-foreground outline-none"
                />
              ) : (
                <span
                  className="flex-1 truncate"
                  onDoubleClick={(e) => {
                    e.stopPropagation()
                    startEditing(conversation.conversationId, conversation.title)
                  }}
                >
                  {conversation.title}
                </span>
              )}
              {editingId !== conversation.conversationId && (
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    handleDeleteConversation(conversation.conversationId)
                  }}
                  className="rounded p-0.5 text-muted-foreground/40 opacity-0 transition-opacity hover:text-red-400 group-hover:opacity-100"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M18 6L6 18M6 6l12 12" />
                  </svg>
                </button>
              )}
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="border-t border-border px-2 py-2 space-y-1">
          <button
            onClick={onOpenKnowledge}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted/50 hover:text-foreground"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0">
              <circle cx="12" cy="12" r="10" />
              <path d="M12 16v-4M12 8h.01" />
            </svg>
            <span className="flex-1 text-left">知识库</span>
          </button>
          <button
            onClick={onOpenEvolution}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted/50 hover:text-foreground"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0">
              <path d="M12 3v18M3 12h18" />
              <circle cx="12" cy="12" r="7" />
              <path d="m16 8-8 8M8 8l8 8" />
            </svg>
            <span className="flex-1 text-left">进化中心</span>
          </button>
          <button
            onClick={onOpenDocs}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted/50 hover:text-foreground"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0">
              <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5A2.5 2.5 0 0 1 4 19.5z" />
              <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
              <path d="M8 7h8" />
              <path d="M8 11h6" />
            </svg>
            <span className="flex-1 text-left">文档</span>
          </button>
          <button
            onClick={onOpenSettings}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted/50 hover:text-foreground"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0">
              <circle cx="12" cy="12" r="3" />
              <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
            </svg>
            <span className="flex-1 text-left">设置</span>
          </button>
          <div className="px-3 pt-1 text-[10px] text-muted-foreground/40">
            WPAgent v0.1.0
          </div>
        </div>
      </div>

      {/* 右键菜单 */}
      {contextMenu && (
        <ContextMenu
          x={contextMenu.x}
          y={contextMenu.y}
          onClose={() => setContextMenu(null)}
          onDetail={() => setDetailConversation(contextMenu.conversation)}
          onRename={() => startEditing(contextMenu.conversation.conversationId, contextMenu.conversation.title)}
          onDelete={() => handleDeleteConversation(contextMenu.conversation.conversationId)}
        />
      )}

      {/* 会话详情弹窗 */}
      {detailConversation && (
        <ConversationDetail conversation={detailConversation} onClose={() => setDetailConversation(null)} />
      )}

      <NewConversationDialog
        open={showNewConversationDialog}
        onClose={() => setShowNewConversationDialog(false)}
        onCreate={newConversation}
      />
    </>
  )
}
