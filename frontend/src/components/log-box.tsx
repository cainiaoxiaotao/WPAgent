import { cn } from '../lib/utils'
import { useState, useRef, useEffect } from 'react'

export interface LogEntry {
  text: string
  icon: string
  tool?: string
  input?: string
  status?: string
  /** 展开后显示的详细日志文本 */
  log?: string
}

interface LogBoxProps {
  entries: LogEntry[]
  /** 工具循环期间的 AI 中间文本（无 per-entry log 时显示在底部） */
  textContent?: string
  /** readable.log 原始文本 */
  rawLogContent?: string
  /** 日志框显示模式：classic 为原工具事件视图，raw 为终端日志视图 */
  mode?: 'classic' | 'raw'
}

const statusConfig: Record<string, { label: string; class: string }> = {
  running: { label: '运行中', class: 'bg-blue-500/20 text-blue-400' },
  success: { label: '成功', class: 'bg-green-500/20 text-green-400' },
  error: { label: '失败', class: 'bg-red-500/20 text-red-400' },
  skipped: { label: '跳过', class: 'bg-yellow-500/20 text-yellow-400' },
}

function iconBg(icon: string): string {
  switch (icon) {
    case '✅': return 'text-green-500'
    case '❌': return 'text-red-500'
    case '⚠️': return 'text-yellow-500'
    default: return 'text-muted-foreground'
  }
}

export function LogBox({ entries, textContent, rawLogContent, mode = 'classic' }: LogBoxProps) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null)

  // 自动展开当前正在运行的条目（流式场景）
  useEffect(() => {
    const runningIdx = entries.findIndex(e => e.status === 'running')
    if (runningIdx >= 0) setExpandedIndex(runningIdx)
  }, [entries])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [entries, expandedIndex, rawLogContent])

  const hasPerEntryLogs = entries.some(e => e.log)

  if (mode === 'raw' && rawLogContent) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-2 md:px-8">
        <div className="overflow-hidden rounded-lg border dark:border-gray-700/60 border-border shadow-sm">
          <div className="flex items-center justify-between bg-[#22c55e]/10 dark:bg-[#22c55e]/15 px-3 py-1.5 text-xs font-medium text-[#22c55e] border-b dark:border-gray-700/60 border-border">
            <span>▶ 执行日志</span>
            <span>terminal</span>
          </div>
          <div ref={scrollRef} className="max-h-[34rem] overflow-y-auto overflow-x-auto scrollbar-hide dark:bg-black/80 bg-muted/80">
            <pre className="whitespace-pre-wrap break-words px-3 py-2 font-mono text-[11px] leading-relaxed text-foreground/85">
              {rawLogContent}
            </pre>
          </div>
        </div>
      </div>
    )
  }

  if (entries.length === 0) return null

  return (
    <div className="mx-auto max-w-5xl px-4 py-2 md:px-8">
      <div className="overflow-hidden rounded-lg border dark:border-gray-700/60 border-border shadow-sm">
        {/* 顶栏 — 绿色主题 */}
        <div className="flex items-center justify-between bg-[#22c55e]/10 dark:bg-[#22c55e]/15 px-3 py-1.5 text-xs font-medium text-[#22c55e] border-b dark:border-gray-700/60 border-border">
          <span>▶ 执行日志</span>
          <span>{entries.length} 条</span>
        </div>

        {/* 日志条目区 — 无分隔线，隐藏滚动条 */}
        <div ref={scrollRef} className="max-h-[34rem] overflow-y-auto overflow-x-hidden scrollbar-hide dark:bg-black/60 bg-muted/80">
          {entries.map((entry, i) => {
            const cfg = entry.status ? statusConfig[entry.status] : null
            const isExpanded = expandedIndex === i
            const hasLog = !!entry.log
            return (
              <div key={i}>
                <div
                  className={`flex items-start gap-2 px-3 py-1.5 text-xs leading-relaxed hover:bg-black/20 dark:hover:bg-white/5 cursor-pointer ${isExpanded ? 'bg-black/10 dark:bg-white/5' : ''}`}
                  onClick={() => setExpandedIndex(isExpanded ? null : i)}
                >
                  <span className={cn('shrink-0 w-4 text-center', iconBg(entry.icon))}>
                    {entry.icon}
                  </span>
                  <div className="flex-1 min-w-0 flex items-center gap-2">
                    {entry.tool && (
                      <span className="font-mono font-semibold text-foreground shrink-0">
                        {entry.tool}
                      </span>
                    )}
                    {entry.input && (
                      <span className="text-muted-foreground/60 text-[10px] truncate">
                        {entry.input}
                      </span>
                    )}
                    {!entry.tool && (
                      <span className="truncate text-foreground/90">{entry.text}</span>
                    )}
                  </div>
                  {cfg && (
                    <span className={cn('shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium', cfg.class)}>
                      {cfg.label}
                    </span>
                  )}
                  {hasLog && (
                    <span className="shrink-0 text-muted-foreground/40 text-[10px]">{isExpanded ? '▲' : '▼'}</span>
                  )}
                </div>
                {isExpanded && hasLog && (
                  <div className="flex gap-2 px-3 pb-2">
                    <span className="w-4 shrink-0" />
                    <div className="flex-1 min-w-0 text-xs text-muted-foreground/80 leading-relaxed whitespace-pre-wrap break-words font-mono">
                      {entry.log}
                    </div>
                  </div>
                )}
              </div>
            )
          })}
          {/* 向后兼容：旧消息没有 per-entry log，在底部显示完整文本 */}
          {!hasPerEntryLogs && textContent && (
            <div className="border-t dark:border-gray-800/50 border-border/30 px-3 py-2 text-sm text-muted-foreground/80 leading-relaxed whitespace-pre-wrap">
              {textContent}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
