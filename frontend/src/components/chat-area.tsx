import { useChatStore } from '../store/chat'
import { Message } from './message'
import { InputBox } from './input-box'
import { LogBox, type LogEntry } from './log-box'
import { useLayoutEffect, useRef } from 'react'
import type { Message as MessageType } from '../types'

const toolLogViewMode: 'classic' | 'raw' = 'raw'

/* ── 日志分组辅助函数 ──────────────────── */

/** 检查内容是否包含步骤日志（**第N步: name** 或 **步骤N: name**） */
function hasLogContent(content: string): boolean {
  return /\*\*第\d+步[^*]*\*\*/.test(content) || /\*\*步骤\d+[^*]*\*\*/.test(content)
}

/** 找到日志与总结的分界位置 */
function findSummaryBoundary(content: string): number {
  const patterns = [/\n---\n/, /\n## ✅/, /\n### /, /\n## /]
  let earliest = content.length
  for (const pat of patterns) {
    const m = content.match(pat)
    if (m && m.index !== undefined && m.index < earliest) earliest = m.index
  }
  return earliest < content.length ? earliest : -1
}

/** 按 **第N步： / **步骤N：** 拆分单条消息为多个步骤片段 */
function splitLogContent(content: string): string[] {
  const re = /\*\*(第\d+步|步骤\d+)[：:]/g
  const parts: string[] = []
  let match
  let prevIdx = -1
  while ((match = re.exec(content)) !== null) {
    if (prevIdx >= 0) parts.push(content.slice(prevIdx, match.index).trim())
    prevIdx = match.index
  }
  if (prevIdx >= 0) parts.push(content.slice(prevIdx).trim())
  return parts
}

/** 将一条 assistant 消息压缩为单行日志条目 */
function makeLogEntry(content: string): LogEntry {
  // 判断状态图标
  let icon = '▶'
  if (/成功|✅|completed|success/i.test(content)) icon = '✅'
  else if (/失败|❌|failed|error|crashed/i.test(content)) icon = '❌'
  else if (/警告|⚠️|warn/i.test(content)) icon = '⚠️'

  // 提取步骤信息（**第N步：名称** 或 **步骤N：名称**）
  const m = content.match(/\*\*(第\d+步|步骤\d+)[：:]\s*(.*?)\*\*/)
  let text: string
  if (m) {
    const stepLabel = `${m[1]}${m[2] ? `：${m[2]}` : ''}`
    const desc = content.slice(content.indexOf(m[0]) + m[0].length).replace(/^[\s，。:：]*/, '').slice(0, 50)
    text = `${stepLabel} — ${desc}`
  } else {
    // 无步骤名，取纯文本前 70 字
    text = content.replace(/\*\*/g, '').replace(/#{1,6}\s/g, '').replace(/\n+/g, ' ').trim().slice(0, 70)
  }
  return { text, icon }
}

/** 将消息列表转换为渲染片段（消息/日志组） */
type Segment =
  | { type: 'message'; message: MessageType }
  | { type: 'log-group'; entries: LogEntry[] }
  | { type: 'message-with-log'; entries: LogEntry[]; summary: MessageType; textContent?: string; rawLogContent?: string }

function statusToIcon(status: string): string {
  switch (status) {
    case 'success': return '✅'
    case 'error': return '❌'
    case 'skipped': return '⚠️'
    default: return '▶'
  }
}

function buildSegments(messages: MessageType[]): Segment[] {
  const segs: Segment[] = []
  let logBuf: LogEntry[] = []

  function flushLog() {
    if (logBuf.length > 0) { segs.push({ type: 'log-group', entries: logBuf }); logBuf = [] }
  }

  /** 将日志内容拆分为多个步骤 entry 并入 logBuf */
  function pushLogContent(content: string) {
    const steps = splitLogContent(content)
    if (steps.length > 0) {
      steps.forEach(s => logBuf.push(makeLogEntry(s)))
    } else {
      logBuf.push(makeLogEntry(content))
    }
  }

  function makeLogEntries(tcs: any[]): LogEntry[] {
    return tcs.map((tc: any) => ({
      text: `${tc.tool}${tc.input ? ` ${tc.input}` : ''}`,
      icon: statusToIcon(tc.status),
      tool: tc.tool,
      input: tc.input,
      status: tc.status === 'running' ? 'running' : tc.status === 'success' ? 'success' : 'error',
      log: tc.log,
    }))
  }

  for (const msg of messages) {
    if (msg.role !== 'assistant') { flushLog(); segs.push({ type: 'message', message: msg }); continue }

    // ── 事件驱动分支：有 finalSummary 就走日志框 + markdown ──────────
    if (msg.finalSummary) {
      flushLog()
      segs.push({
        type: 'message-with-log',
        entries: makeLogEntries(msg.toolCalls || []),
        summary: { ...msg, content: msg.finalSummary.replace(/【完成】\s*$/, '') },
        textContent: msg.toolContent,
        rawLogContent: msg.rawLogContent,
      })
      continue
    }

    // ── 实时日志框：正在流式输出的 assistant 消息有 toolCalls 就显示 ──
    if (msg.isStreaming && (msg.toolCalls?.length || msg.rawLogContent)) {
      flushLog()
      segs.push({
        type: 'message-with-log',
        entries: makeLogEntries(msg.toolCalls || []),
        summary: { ...msg, content: '' },
        textContent: msg.toolContent,
        rawLogContent: msg.rawLogContent,
      })
      continue
    }

    // ── 断联回退分支：有 toolCalls 但无 finalSummary 且非流式 ──
    if (!msg.isStreaming && (msg.toolCalls?.length || msg.rawLogContent) && !msg.finalSummary) {
      flushLog()
      segs.push({
        type: 'message-with-log',
        entries: makeLogEntries(msg.toolCalls || []),
        summary: { ...msg, content: msg.content || '' },
        textContent: msg.toolContent,
        rawLogContent: msg.rawLogContent,
      })
      continue
    }

    // ── 内容解析分支：旧消息向后兼容 ─────────────────────────
    const content = msg.content
    const hasLog = hasLogContent(content)
    const boundaryIdx = findSummaryBoundary(content)
    const hasSummary = boundaryIdx >= 0 || content.includes('【完成】')

    if (hasLog && hasSummary && boundaryIdx >= 0) {
      pushLogContent(content.slice(0, boundaryIdx))
      const entries = [...logBuf]
      logBuf = []
      segs.push({
        type: 'message-with-log',
        entries,
        summary: { ...msg, content: content.slice(boundaryIdx).trim().replace(/【完成】\s*$/, '') },
      })
    } else if (hasLog && !hasSummary) {
      pushLogContent(content)
    } else {
      flushLog()
      segs.push({ type: 'message', message: msg })
    }
  }

  flushLog()
  return segs
}

/* ── 组件 ──────────────────────────────── */

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center text-center px-8">
      <div className="mb-4 text-3xl font-bold text-foreground/20">WPAgent</div>
      <p className="text-sm text-muted-foreground/60 max-w-md">
        AI 驱动的 WRF/PALM 模拟优化系统
      </p>
      <p className="mt-2 text-xs text-muted-foreground/40">
        在下方输入框描述你的模拟需求
      </p>
    </div>
  )
}

function MessagesList() {
  const conversation = useChatStore((s) => {
    const id = s.currentConversationId
    return s.conversations.find((item) => item.conversationId === id)
  })
  const bottomRef = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    if (conversation?.messages.length) {
      bottomRef.current?.scrollIntoView({ behavior: 'auto' })
    }
  }, [conversation?.messages.length, conversation?.messages[conversation.messages.length - 1]?.content, conversation?.messages[conversation.messages.length - 1]?.toolContent, conversation?.messages[conversation.messages.length - 1]?.finalSummary, conversation?.messages[conversation.messages.length - 1]?.rawLogContent, conversation?.messages[conversation.messages.length - 1]?.toolCalls?.length])

  if (!conversation || conversation.messages.length === 0) return <EmptyState />

  const segments = buildSegments(conversation.messages)

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl py-4">
        {segments.map((seg, i) => {
          if (seg.type === 'log-group') {
            return <LogBox key={`log-${i}`} entries={seg.entries} mode={toolLogViewMode} />
          }
          if (seg.type === 'message-with-log') {
            return (
              <div key={seg.summary.id} className="flex gap-3 px-4 py-3 md:px-8 justify-start">
                <img
                  src="/logo-avatar.png"
                  alt="WPAgent"
                  className="h-7 w-7 shrink-0 rounded-full"
                />
                <div className="max-w-full text-foreground min-w-0">
                  <LogBox
                    entries={seg.entries}
                    textContent={seg.textContent}
                    rawLogContent={seg.rawLogContent}
                    mode={toolLogViewMode}
                  />
                  <Message message={seg.summary} hideAvatar />
                </div>
              </div>
            )
          }
          return <Message key={seg.message.id} message={seg.message} />
        })}
      </div>
      <div ref={bottomRef} />
    </div>
  )
}

export function ChatArea() {
  return (
    <div className="flex h-full flex-col bg-background">
      <MessagesList />
      <InputBox />
    </div>
  )
}
