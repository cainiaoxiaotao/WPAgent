import type { Message as MessageType } from '../types'
import { cn } from '../lib/utils'
import { useState, Children } from 'react'
import { useChatStore } from '../store/chat'
import { API_BASE } from '../lib/api'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkBreaks from 'remark-breaks'
import rehypeHighlight from 'rehype-highlight'
import rehypeRaw from 'rehype-raw'
import 'highlight.js/styles/github-dark.min.css'

interface MessageProps {
  message: MessageType
  hideAvatar?: boolean
}

export function Message({ message, hideAvatar }: MessageProps) {
  const isUser = message.role === 'user'

  return (
    <div className={cn('flex gap-3 px-4 py-3 md:px-8', isUser ? 'justify-end' : 'justify-start')}>
      {!isUser && !hideAvatar && (
        <img
          src="/logo-avatar.png"
          alt="WPAgent"
          className="h-7 w-7 shrink-0 rounded-full"
        />
      )}
      <div className={cn(
        'leading-relaxed',
        isUser
          ? 'max-w-[75%] rounded-2xl dark:bg-[#2f2f2f] bg-muted px-4 py-2.5 text-sm dark:text-white text-foreground'
          : 'max-w-full text-foreground'
      )}>
        <MarkdownContent content={message.content} isStreaming={message.isStreaming} messageId={message.id} />
      </div>
      {isUser && (
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#22c55e] text-xs font-medium text-white">
          我
        </div>
      )}
    </div>
  )
}

/** Toggle a GFM task list item (`[ ]` ↔ `[x]`) in markdown source by task index. */
function toggleTaskInContent(content: string, taskIndex: number): string {
  const lines = content.split('\n')
  let idx = -1
  return lines.map((line) => {
    const trimmed = line.trimStart()
    if (/^[-*+] \[.\]/.test(trimmed)) {
      idx++
      if (idx !== taskIndex) return line
      const indent = line.slice(0, line.length - trimmed.length)
      const checked = trimmed[3] === 'x' || trimmed[3] === 'X'
      return indent + (checked
        ? trimmed.replace(/\[x\]/i, '[ ]')
        : trimmed.replace('[ ]', '[x]'))
    }
    return line
  }).join('\n')
}

/** 将连续独行图片 markdown 分组到 div.image-grid 中（最多3列）。 */
function preprocessImageGroups(md: string): string {
  return md.replace(
    /((?:^!\[.*?\]\(.*?\)\s*$[\r\n]*)+)/gm,
    (match) => {
      const images = match.trim().split('\n').map((line) => {
        const m = line.match(/^!\[(.*?)\]\((.*?)\)\s*$/)
        if (!m) return line
        return `<img src="${m[2].replace(/"/g, '&quot;')}" alt="${m[1].replace(/"/g, '&quot;')}" />`
      })
      return `<div class="image-grid">\n${images.join('\n')}\n</div>\n`
    },
  )
}

function MarkdownContent({ content, isStreaming, messageId }: { content: string; isStreaming?: boolean; messageId: string }) {
  if (!content) return null

  const [lightboxSrc, setLightboxSrc] = useState<string | null>(null)

  // Track current task list item index across renders
  let taskIdx = -1

  function saveContent(newContent: string) {
    const { sessions, currentSessionId } = useChatStore.getState()
    const updated = sessions.map((s: any) => {
      if (s.id !== currentSessionId) return s
      return {
        ...s,
        messages: s.messages.map((m: any) =>
          m.id === messageId ? { ...m, content: newContent } : m,
        ),
      }
    })
    useChatStore.setState({ sessions: updated })
    localStorage.setItem('wpagent_sessions', JSON.stringify(updated))
  }

  return (
    <div className="space-y-1">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkBreaks]}
        rehypePlugins={[rehypeRaw, rehypeHighlight]}
        components={{
          p({ children }) {
            return <p className="text-sm leading-relaxed mb-2 last:mb-0">{children}</p>
          },
          h1({ children }) {
            return <h1 className="text-2xl font-bold mt-4 mb-2">{children}</h1>
          },
          h2({ children }) {
            return <h2 className="text-xl font-bold mt-4 mb-2">{children}</h2>
          },
          h3({ children }) {
            return <h3 className="text-lg font-bold mt-3 mb-1">{children}</h3>
          },
          h4({ children }) {
            return <h4 className="text-base font-semibold mt-3 mb-1">{children}</h4>
          },
          code({ className, children, ...props }) {
            const isInline = !className
            if (isInline) {
              return <code className="rounded dark:bg-black/30 bg-muted-foreground/20 px-1 text-sm" {...props}>{children}</code>
            }
            const codeString = String(children).replace(/\n$/, '')
            return <CodeBlock code={codeString} lang={className?.replace('language-', '') || ''} />
          },
          pre({ children }) {
            return <>{children}</>
          },
          ul({ children }) {
            return <ul className="list-disc pl-5 text-sm space-y-0.5 my-1">{children}</ul>
          },
          ol({ children }) {
            return <ol className="list-decimal pl-5 text-sm space-y-0.5 my-1">{children}</ol>
          },
          li({ checked, children }: { checked?: boolean | null; children?: React.ReactNode }) {
            if (typeof checked === 'boolean') {
              taskIdx++
              const idx = taskIdx
              return (
                <li className="flex items-start gap-1.5 list-none -ml-5">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => saveContent(toggleTaskInContent(content, idx))}
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 cursor-pointer accent-[#22c55e]"
                  />
                  <span className="text-sm leading-relaxed">{children}</span>
                </li>
              )
            }
            return <li>{children}</li>
          },
          table({ children }) {
            return (
              <div className="overflow-x-auto my-2">
                <table className="min-w-full text-xs border-collapse">{children}</table>
              </div>
            )
          },
          th({ children }) {
            return <th className="border border-border px-2 py-1 dark:bg-black/20 bg-muted-foreground/10 font-medium text-left">{children}</th>
          },
          td({ children }) {
            return <td className="border border-border px-2 py-1">{children}</td>
          },
          strong({ children }) {
            return <strong className="font-semibold">{children}</strong>
          },
          em({ children }) {
            return <em>{children}</em>
          },
          a({ href, children }) {
            return <a href={href} target="_blank" rel="noreferrer" className="text-[#22c55e] underline underline-offset-2 hover:brightness-110">{children}</a>
          },
          blockquote({ children }) {
            return <blockquote className="border-l-2 border-[#22c55e] pl-3 my-2 text-muted-foreground text-sm">{children}</blockquote>
          },
          hr() {
            return <hr className="my-3 border-border" />
          },
          div({ className, children }) {
            if (className === 'image-grid') {
              return (
                <div className="columns-2 sm:columns-3 gap-4 my-2">
                  {Children.map(children, (child) => (
                    <div className="break-inside-avoid mb-4">{child}</div>
                  ))}
                </div>
              )
            }
            return <div className={className}>{children}</div>
          },
          img({ src, alt }) {
            const fullSrc = src?.startsWith('/api/') ? `${API_BASE}${src}` : src
            if (!fullSrc) return null
            return (
              <img
                src={fullSrc}
                alt={alt || ''}
                className="max-w-full h-auto rounded-md border border-border cursor-pointer hover:opacity-85 transition-opacity"
                loading="lazy"
                onClick={() => setLightboxSrc(fullSrc)}
              />
            )
          },
        }}
      >
        {preprocessImageGroups(content)}
      </ReactMarkdown>
      {isStreaming && (
        <span className="inline-block w-1.5 h-4 bg-[#22c55e] ml-0.5 animate-pulse" />
      )}

      {/* 图片放大查看（lightbox） */}
      {lightboxSrc && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
          onClick={() => setLightboxSrc(null)}
        >
          <img
            src={lightboxSrc}
            alt="放大查看"
            className="max-h-[90vh] max-w-[90vw] object-contain rounded-lg"
            onClick={(e) => e.stopPropagation()}
          />
        </div>
      )}
    </div>
  )
}

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false)

  return (
    <div className="my-2 overflow-hidden rounded-md border border-border dark:bg-black/40 bg-muted">
      {lang && (
        <div className="flex items-center justify-between border-b border-border px-3 py-1 text-[10px] text-muted-foreground">
          <span>{lang}</span>
          <button
            onClick={() => {
              navigator.clipboard.writeText(code)
              setCopied(true)
              setTimeout(() => setCopied(false), 1500)
            }}
            className="hover:text-foreground transition-colors"
          >
            {copied ? '已复制' : '复制'}
          </button>
        </div>
      )}
      <pre className="overflow-x-auto p-3 text-xs leading-relaxed"><code>{code}</code></pre>
    </div>
  )
}
