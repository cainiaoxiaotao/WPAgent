import { useEffect, useState, useCallback } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkBreaks from 'remark-breaks'
import rehypeHighlight from 'rehype-highlight'
import rehypeRaw from 'rehype-raw'
import 'highlight.js/styles/github-dark.min.css'
import { fetchDocList, fetchDocContent } from '../lib/api'
import type { DocCategory } from '../types'

interface DocsDialogProps {
  open: boolean
  onClose: () => void
}

export function DocsDialog({ open, onClose }: DocsDialogProps) {
  const [categories, setCategories] = useState<DocCategory[]>([])
  const [activeDoc, setActiveDoc] = useState<{ category: string; filename: string } | null>(null)
  const [content, setContent] = useState<string>('')
  const [loading, setLoading] = useState(false)
  const [loadingList, setLoadingList] = useState(true)

  // 加载文档列表
  useEffect(() => {
    if (!open) return
    setLoadingList(true)
    fetchDocList().then((cats) => {
      setCategories(cats || [])
      setLoadingList(false)
      // 默认选中第一个文档
      if (cats && cats.length > 0 && cats[0].files.length > 0) {
        const first = cats[0].files[0]
        setActiveDoc({ category: cats[0].category, filename: first.filename })
      }
    })
  }, [open])

  // 选中文档时加载内容
  useEffect(() => {
    if (!activeDoc) return
    setLoading(true)
    setContent('')
    fetchDocContent(activeDoc.category, activeDoc.filename).then((c) => {
      setContent(c || '（文档加载失败）')
      setLoading(false)
    })
  }, [activeDoc])

  const handleSelect = useCallback((category: string, filename: string) => {
    setActiveDoc({ category, filename })
  }, [])

  // Escape 关闭
  useEffect(() => {
    if (!open) return
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [open, onClose])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-background">
      {/* 顶部栏 */}
      <div className="flex items-center justify-between border-b border-border px-4 py-2">
        <div className="flex items-center gap-2">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-muted-foreground">
            <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5A2.5 2.5 0 0 1 4 19.5z" />
            <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
            <path d="M8 7h8" />
            <path d="M8 11h6" />
          </svg>
          <span className="text-sm font-medium text-foreground">文档</span>
        </div>
        <button
          onClick={onClose}
          className="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </div>

      {/* 内容区 */}
      <div className="flex flex-1 overflow-hidden">
        {/* 左侧栏：文档列表 */}
        <div className="w-56 shrink-0 border-r border-border overflow-y-auto">
          {loadingList ? (
            <div className="p-4 text-center text-sm text-muted-foreground">加载中...</div>
          ) : categories.length === 0 ? (
            <div className="p-4 text-center text-sm text-muted-foreground">暂无文档</div>
          ) : (
            categories.map((cat) => (
              <div key={cat.category} className="py-2">
                <div className="px-4 pb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground/60">
                  {cat.label}
                </div>
                {cat.files.map((file) => (
                  <button
                    key={file.filename}
                    onClick={() => handleSelect(cat.category, file.filename)}
                    className={`w-full text-left px-4 py-1.5 text-sm transition-colors ${
                      activeDoc?.category === cat.category && activeDoc?.filename === file.filename
                        ? 'bg-muted text-foreground font-medium'
                        : 'text-muted-foreground hover:bg-muted/50 hover:text-foreground'
                    }`}
                  >
                    {file.title}
                  </button>
                ))}
              </div>
            ))
          )}
        </div>

        {/* 右侧栏：文档内容 */}
        <div className="flex-1 overflow-y-auto p-8">
          {loading ? (
            <div className="flex items-center justify-center py-16">
              <div className="text-sm text-muted-foreground">加载中...</div>
            </div>
          ) : content ? (
            <div className="docs-content text-sm leading-relaxed text-foreground max-w-4xl mx-auto">
              <ReactMarkdown
                remarkPlugins={[remarkGfm, remarkBreaks]}
                rehypePlugins={[rehypeHighlight, rehypeRaw]}
              >
                {content}
              </ReactMarkdown>
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <p className="text-sm text-muted-foreground">选择左侧文档开始阅读</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
