import { useState, useRef, useCallback, useEffect } from 'react'
import { useChatStore } from '../store/chat'

export function InputBox() {
  const [input, setInput] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const sendMessage = useChatStore((s) => s.sendMessage)
  const cancelResponse = useChatStore((s) => s.cancelResponse)
  const agentStatus = useChatStore((s) => s.agentStatus)

  // Auto-focus input when agent becomes idle
  useEffect(() => {
    if (agentStatus === 'idle' && textareaRef.current) {
      textareaRef.current.focus()
    }
  }, [agentStatus])

  const adjustHeight = useCallback(() => {
    const el = textareaRef.current
    if (el) {
      el.style.height = 'auto'
      el.style.height = Math.min(el.scrollHeight, 200) + 'px'
    }
  }, [])

  useEffect(() => {
    adjustHeight()
  }, [input, adjustHeight])

  const handleSend = () => {
    const text = input.trim()
    if (!text || agentStatus !== 'idle') return
    setInput('')
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto'
    }
    sendMessage(text)
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div className="px-4 py-3">
      <div className="mx-auto max-w-5xl">
        <div className="relative overflow-hidden rounded-xl border dark:border-white/10 border-border dark:bg-[#242627]/80 bg-muted backdrop-blur-md focus-within:border-[#22c55e]/50 transition-colors">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={agentStatus === 'idle' ? '输入消息...' : ''}
            rows={3}
            disabled={agentStatus !== 'idle'}
            className="block w-full resize-none bg-transparent px-4 py-3 pr-12 text-sm dark:text-white text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-50"
          />
          <div className="absolute bottom-2 right-2">
            {agentStatus !== 'idle' ? (
              <button
                onClick={cancelResponse}
                className="flex h-8 w-8 items-center justify-center rounded-lg dark:bg-white/10 bg-muted-foreground/20 dark:text-white/70 text-muted-foreground hover:bg-muted-foreground/30 transition-colors"
                title="停止"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                  <rect x="6" y="6" width="12" height="12" rx="2" />
                </svg>
              </button>
            ) : (
              <button
                onClick={handleSend}
                disabled={!input.trim()}
                className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#22c55e] text-white disabled:opacity-30 hover:bg-[#22c55e]/90 transition-colors"
                title="发送"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M22 2L11 13" />
                  <path d="M22 2l-7 20-4-9-9-4 20-7z" />
                </svg>
              </button>
            )}
          </div>
        </div>
        <p className="mt-1.5 text-[10px] text-muted-foreground/40 text-center">
          WPAgent 可能会产生不准确的信息，请注意甄别
        </p>
      </div>
    </div>
  )
}
