import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ingestKnowledge,
  uploadKnowledge,
  fetchUserKnowledge,
  deleteUserKnowledge,
} from '../lib/api'
import type { KnowledgeItem } from '../lib/api'
import { Button } from './ui/button'

interface KnowledgeDialogProps {
  open: boolean
  onClose: () => void
}

type Tab = 'add' | 'manage'
type AddTab = 'url' | 'text' | 'file'

const CATEGORIES = [
  { value: '', label: '自动分类' },
  { value: 'namelist', label: '参数' },
  { value: 'physics', label: '物理方案' },
  { value: 'palm', label: 'PALM' },
  { value: 'troubleshooting', label: '故障排查' },
  { value: 'constraints', label: '约束规则' },
  { value: 'data', label: '数据' },
  { value: 'experience', label: '经验' },
]

export function KnowledgeDialog({ open, onClose }: KnowledgeDialogProps) {
  const [tab, setTab] = useState<Tab>('add')
  const [addTab, setAddTab] = useState<AddTab>('url')

  // Add form state
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [category, setCategory] = useState('')

  // Result state
  const [loading, setLoading] = useState(false)
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Manage state
  const [items, setItems] = useState<KnowledgeItem[]>([])
  const [manageLoading, setManageLoading] = useState(false)
  const [filterCat, setFilterCat] = useState('')

  const refreshList = useCallback(async () => {
    setManageLoading(true)
    const next = await fetchUserKnowledge(filterCat)
    setItems(next)
    setManageLoading(false)
  }, [filterCat])

  useEffect(() => {
    if (open && tab === 'manage') void refreshList()
  }, [open, tab, refreshList])

  useEffect(() => {
    if (!open) return
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [open, onClose])

  const resetForm = useCallback(() => {
    setUrl('')
    setText('')
    setFile(null)
    setTitle('')
    setCategory('')
    setPreview(null)
    setNotice('')
  }, [])

  const handleSubmit = useCallback(async () => {
    setLoading(true)
    setNotice('')
    setPreview(null)

    let result
    if (addTab === 'url') {
      if (!url.trim()) { setNotice('请输入 URL'); setLoading(false); return }
      result = await ingestKnowledge('url', url.trim(), title, category, false)
    } else if (addTab === 'text') {
      if (!text.trim()) { setNotice('请输入文本内容'); setLoading(false); return }
      result = await ingestKnowledge('text', text.trim(), title, category, false)
    } else if (addTab === 'file') {
      if (!file) { setNotice('请选择文件'); setLoading(false); return }
      const tagStr = ''
      result = await uploadKnowledge(file, title, category, tagStr)
    } else {
      result = { status: 'failed', error: '未知来源类型' }
    }

    setLoading(false)

    if (result.status === 'failed') {
      setNotice(`失败: ${result.error}`)
    } else {
      const path = result.store_result?.path || ''
      setNotice(`成功! 已存入知识库${path ? ` (${result.category}/${result.title})` : ''}`)
      resetForm()
    }
  }, [addTab, url, text, file, title, category, resetForm])

  const handleDelete = useCallback(async (filename: string) => {
    if (!window.confirm(`确认删除 "${filename}"？`)) return
    const ok = await deleteUserKnowledge(filename)
    if (ok) {
      setNotice('已删除')
      void refreshList()
    } else {
      setNotice('删除失败')
    }
  }, [refreshList])

  const handleFileChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (f) {
      const allowed = ['.pdf', '.docx', '.pptx', '.md', '.txt', '.xlsx']
      const ext = '.' + f.name.split('.').pop()?.toLowerCase()
      if (!allowed.includes(ext)) {
        setNotice(`不支持的文件格式: ${ext}`)
        setFile(null)
        return
      }
      setFile(f)
      if (!title) setTitle(f.name.replace(/\.[^.]+$/, ''))
      setNotice('')
    }
  }, [title])

  // Key handler for Enter to submit
  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey && !loading) {
      e.preventDefault()
      handleSubmit()
    }
  }, [handleSubmit, loading])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-background">
      <header className="flex items-center justify-between border-b border-border px-5 py-3">
        <div>
          <h2 className="text-sm font-semibold text-foreground">知识库</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">管理用户导入的外部知识</p>
        </div>
        <button
          onClick={onClose}
          aria-label="关闭"
          className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </header>

      <div className="flex items-center gap-1 border-b border-border px-5 py-2">
        {[
          ['add', '添加知识'],
          ['manage', `管理 (${items.length})`],
        ].map(([value, label]) => (
          <button
            key={value}
            onClick={() => { setTab(value as Tab); setNotice('') }}
            className={`rounded-md px-3 py-1.5 text-xs transition-colors ${
              tab === value ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {notice ? (
        <div className={`border-b border-border px-5 py-2 text-xs ${
          notice.startsWith('失败') || notice.startsWith('失败')
            ? 'bg-red-500/10 text-red-400'
            : 'bg-emerald-500/10 text-emerald-500'
        }`}>
          {notice}
        </div>
      ) : null}

      <main className="flex-1 overflow-y-auto p-5">
        {/* ── Add Tab ── */}
        {tab === 'add' ? (
          <div className="mx-auto max-w-2xl space-y-5">
            {/* Source type tabs */}
            <div className="flex items-center gap-1 rounded-lg bg-muted/50 p-1">
              {[
                ['url', '网页链接'],
                ['text', '纯文本'],
                ['file', '上传文件'],
              ].map(([value, label]) => (
                <button
                  key={value}
                  onClick={() => { setAddTab(value as AddTab); setNotice('') }}
                  className={`flex-1 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    addTab === value ? 'bg-card text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {/* URL input */}
            {addTab === 'url' ? (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">网页 URL</label>
                <input
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="https://example.com/wrf-parameters.html"
                  className="w-full rounded-lg border border-border bg-card px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/40 outline-none transition-colors focus:border-foreground/30"
                />
              </div>
            ) : null}

            {/* Text input */}
            {addTab === 'text' ? (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">文本内容</label>
                <textarea
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  rows={8}
                  placeholder="粘贴或输入知识内容..."
                  className="w-full rounded-lg border border-border bg-card px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/40 outline-none transition-colors focus:border-foreground/30 resize-y"
                />
              </div>
            ) : null}

            {/* File upload */}
            {addTab === 'file' ? (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                  选择文件 (PDF, DOCX, PPTX, MD, TXT, XLSX)
                </label>
                <div
                  onClick={() => fileInputRef.current?.click()}
                  className="flex cursor-pointer flex-col items-center gap-2 rounded-lg border-2 border-dashed border-border bg-card px-4 py-8 text-sm text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground"
                >
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="opacity-50">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                    <polyline points="17 8 12 3 7 8" />
                    <line x1="12" y1="3" x2="12" y2="15" />
                  </svg>
                  {file ? (
                    <span className="text-foreground">{file.name} ({(file.size / 1024).toFixed(0)} KB)</span>
                  ) : (
                    <span>点击选择文件或拖拽到此处</span>
                  )}
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.docx,.pptx,.md,.txt,.xlsx"
                  onChange={handleFileChange}
                  className="hidden"
                />
              </div>
            ) : null}

            {/* Metadata */}
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">标题（可选）</label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="留空自动提取"
                  className="w-full rounded-lg border border-border bg-card px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/40 outline-none transition-colors focus:border-foreground/30"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">分类（可选）</label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full rounded-lg border border-border bg-card px-3 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-foreground/30"
                >
                  {CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>{c.label}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Preview area */}
            {preview ? (
              <div className="rounded-lg border border-border bg-card p-4">
                <div className="mb-2 text-xs font-medium text-muted-foreground">提取结果预览</div>
                <div className="max-h-48 overflow-y-auto whitespace-pre-wrap text-xs text-foreground/80 leading-5">
                  {preview}
                </div>
              </div>
            ) : null}

            {/* Submit */}
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={onClose}>取消</Button>
              <Button size="sm" onClick={handleSubmit} disabled={loading}>
                {loading ? '处理中...' : '导入知识'}
              </Button>
            </div>
          </div>
        ) : null}

        {/* ── Manage Tab ── */}
        {tab === 'manage' ? (
          <div className="mx-auto max-w-2xl space-y-4">
            {/* Filter */}
            <div className="flex items-center gap-2">
              <select
                value={filterCat}
                onChange={(e) => setFilterCat(e.target.value)}
                className="rounded-lg border border-border bg-card px-3 py-2 text-xs text-foreground outline-none"
              >
                <option value="">全部类别</option>
                {CATEGORIES.filter((c) => c.value).map((c) => (
                  <option key={c.value} value={c.value}>{c.label}</option>
                ))}
              </select>
              <Button variant="secondary" size="sm" onClick={() => void refreshList()} disabled={manageLoading}>
                {manageLoading ? '加载中' : '刷新'}
              </Button>
            </div>

            {/* List */}
            {items.length === 0 && !manageLoading ? (
              <div className="rounded-lg border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
                暂无用户导入的知识。切换到"添加知识"选项卡开始导入。
              </div>
            ) : null}

            {manageLoading && items.length === 0 ? (
              <div className="py-16 text-center text-sm text-muted-foreground">加载中...</div>
            ) : null}

            <div className="grid gap-2">
              {items.map((item) => (
                <div key={item.file} className="flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-3">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="shrink-0 text-muted-foreground">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                    <line x1="16" y1="13" x2="8" y2="13" />
                    <line x1="16" y1="17" x2="8" y2="17" />
                    <polyline points="10 9 9 9 8 9" />
                  </svg>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm text-foreground">{item.title}</div>
                    <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                      <span>{item.category}</span>
                      <span>{(item.size / 1024).toFixed(0)} KB</span>
                      {item.created ? <span>{item.created}</span> : null}
                    </div>
                  </div>
                  <button
                    onClick={() => handleDelete(item.file)}
                    className="rounded p-1 text-muted-foreground/40 transition-colors hover:text-red-400"
                    title="删除"
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M18 6L6 18M6 6l12 12" />
                    </svg>
                  </button>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </main>
    </div>
  )
}
