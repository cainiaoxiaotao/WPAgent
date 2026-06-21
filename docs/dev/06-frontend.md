# 桌面客户端

## 概述

桌面客户端是 WPAgent 的图形界面，提供 Codex 风格的聊天界面。基于 React + Vite + shadcn/ui 构建，通过 Tauri 打包为桌面应用。

通信方式：前端通过 HTTP SSE 与 Python 后端通信，不直连 AI API。

---

## 技术栈

| 层 | 技术 | 用途 |
|----|------|------|
| 框架 | React 18 + TypeScript | UI 组件 |
| 构建 | Vite | 开发服务器与打包 |
| UI 库 | shadcn/ui (Radix + Tailwind) | 组件样式 |
| 状态管理 | Zustand | 全局状态 |
| 桌面壳 | Tauri (Rust) | 桌面应用打包（包名 app → wpagent） |
| 通信 | HTTP SSE | 与 Python 后端流式通信 |

---

## 目录结构

```
frontend/src/
├── App.tsx                 # 主应用布局
├── main.tsx                # 入口
├── components/             # UI 组件
│   ├── chat-area.tsx       # 聊天区域（消息列表 + 输入框）
│   ├── message.tsx         # 单条消息渲染
│   ├── input-box.tsx       # 输入框
│   ├── sidebar.tsx         # 侧边栏（会话列表 + 设置入口）
│   ├── log-box.tsx         # 工具调用日志折叠框
│   ├── progress-bar.tsx    # 通用进度条（WRF/PALM/下载/上传）
│   ├── settings-dialog.tsx # 设置对话框
│   ├── docs-dialog.tsx     # 文档查看对话框
│   ├── evolution-dialog.tsx# 进化中心对话框（候选/Skill 管理）
│   ├── knowledge-dialog.tsx# 知识摄取对话框（URL/文件/文本导入）
│   └── ui/                 # shadcn/ui 基础组件
│       ├── button.tsx
│       ├── dialog.tsx
│       ├── input.tsx
│       └── scroll-area.tsx
├── store/
│   └── chat.ts             # Zustand 全局状态
├── types/
│   └── index.ts            # TypeScript 类型定义
└── lib/
    ├── api.ts              # API 客户端（SSE 流式通信）
    └── utils.ts            # 工具函数
```

---

## 核心组件

### App.tsx — 主布局

三栏布局：左侧边栏（会话列表）+ 中间聊天区 + 弹出式对话框（设置/文档/进化中心/知识摄取）。

### ChatArea — 聊天区域

核心 UI 组件，包含三个子组件：

```
ChatArea
├── MessagesList    ← 消息列表（含工具日志折叠）
├── ProgressBar     ← 通用进度条（WRF/PALM/下载/上传）
└── InputBox        ← 输入框
```

### 消息分段渲染

`chat-area.tsx` 中的 `buildSegments()` 函数将单条 assistant 消息智能拆分为日志部分和摘要部分。拆分逻辑：

1. **事件驱动模式**（新格式）：消息携带 `toolCalls[]` + `finalSummary` → 工具日志在可折叠框内展示，摘要展示在下方
2. **内容解析模式**（旧格式）：消息包含 `**第N步:**` 标记 → 按步骤拆分日志，`---` 或 `##` 之后为摘要
3. **普通模式**：无特殊标记 → 直接渲染

### LogBox — 工具调用日志

每条工具调用显示为一行：图标（▶/✅/❌/⚠️）+ 工具名 + 输入参数摘要。支持可折叠展开。

实时日志：日志区域下方显示 `textContent`（工具循环期间的 AI 中间思考文本），自动滚动跟随最新内容。日志区高度可容纳约 34 行，隐藏滚动条。

### Sidebar — 侧边栏

功能：
- 新建/切换/重命名/删除会话（Project）
- 会话列表持久化到 localStorage，异步同步到后端
- 底部入口：文档查看、设置、知识库、进化中心

新增"知识库"按钮（信息图标）和"进化中心"按钮（靶心图标），点击分别打开 KnowledgeDialog 和 EvolutionDialog。

### DocsDialog — 文档查看器

原为占位符组件，现已重写为完整的文档浏览器：

- 通过后端 `/api/docs` 接口获取文档目录列表，`/api/docs/{category}/{filename}` 加载 markdown 内容
- 左侧栏：按分类（开发文档/使用指南）导航，高亮当前选中
- 右侧栏：使用 `react-markdown` + `remark-gfm` + `rehype-highlight` 渲染 markdown，支持代码高亮
- 图片路径自动重写：后端将 `../assets/` 替换为 `/api/docs-assets/`
- Escape 键关闭

---

## 数据流

```
用户输入 → InputBox → ChatStore.sendMessage()
                           │
                ┌──────────┴──────────┐
                │ 有活跃 Job → 直接返回  │
                │ 无活跃 Job → 继续     │
                └──────────┬──────────┘
                           │
                   api.ts createChatJob()
                           │
                     POST /api/jobs
                           │
                   返回 { job_id }
                           │
                   api.ts subscribeChatJob()
                           │
              GET /api/jobs/{id}/events?after=N
                           │
                           ▼
                  持久化事件流
                           │
            ┌──────────────┴──────────────┐
            │  job_status    → 更新 Job 状态 │
            │  llm_chunk     → 追加文本     │
            │  thinking      → 中间思考     │
            │  tool_start    → 显示工具     │
            │  tool_end      → 更新状态     │
            │  wrf_progress  → WRF 进度     │
            │  palm_progress → PALM 进度    │
            │  download/upload_progress     │
            │  final         → 完成渲染     │
            └─────────────────────────────┘
```

### SSE 事件类型

| 事件 | 数据 | 前端处理 |
|------|------|---------|
| `llm_chunk` | `{"text": "..."}` | 追加到当前 AI 消息 |
| `reasoning` | `{"text": "..."}` | 显示推理过程 |
| `thinking` | `{"text": "..."}` | 显示工具循环中的 AI 中间思考 |
| `response` | `{"text": "..."}` | 显示最终回复前的准备文本 |
| `tool_start` | `{"tool": "...", "input": {...}}` | 新增工具日志条目 |
| `tool_end` | `{"tool": "...", "status": "..."}` | 更新工具状态 |
| `tool_error` | `{"tool": "...", "message": "..."}` | 标记为错误 |
| `wrf_progress` | `{"percent": N, ...}` | WRF 进度（旧，palm_progress + onProgress 统一替代） |
| `palm_progress` | `{"percent": N, "progress_line": "..."}` | PALM 模拟进度（从 RUN_CONTROL 解析） |
| `palm_phase` | `{"phase": "...", "status": "..."}` | PALM 阶段切换（started/completed） |
| `download_progress` | `{"percent": N, "transferred": N, "total": N}` | tar 包下载进度 |
| `upload_progress` | `{"percent": N, "current_file": "..."}` | 数据文件上传进度 |
| `plan_update` | `{"hint": "..."}` | 更新计划提示 |
| `final` | `{"text": "..."}` | 结束流式，设置 finalSummary |
| `error` | `{"message": "..."}` | 显示错误信息 |

---

## 状态管理

使用 Zustand 管理的全局状态：

- **sessions**: 会话列表（每个会话包含消息历史）
- **currentSessionId**: 当前激活的会话 ID
- **agentStatus**: AI 状态（idle / thinking / responding）
- **wrfProgress**: WRF 进度数据（兼容旧版）
- **progress**: 通用进度对象 `ProgressData`（WRF/PALM/下载/上传 统一接口）
- **userConfig**: 用户配置
- **theme**: 主题（dark / light）

### ProgressData 统一进度类型

```typescript
interface ProgressData {
  label: string              // 进度类型标签："WRF" / "PALM" / "下载" / "上传"
  percent: number            // 百分比 0-100（0=启动中，-1=错误，100=完成）
  currentTime?: string       // 当前模拟时间（如 "01:30:00"）
  elapsed?: number           // 已用秒数
  eta?: number               // 预计剩余秒数
  error?: string             // 错误信息
  transferred?: number       // 已传输字节
  total?: number             // 总字节
  currentFile?: string       // 当前文件名（上传时）
  progressLine?: string      // PALM RUN_CONTROL 原始行
}
```

`onProgress` 通用回调统一接收所有进度事件（wrf_progress / palm_progress / download_progress / upload_progress），前端不再需要区分事件来源。

### 实时日志流

LogBox 组件支持工具循环期间的实时输出：
- `textContent` 属性显示 AI 在工具循环期间的中间思考文本
- 自动滚动到底部（useEffect 监听 entries/textContent 变化）
- 日志区高度从 5 行增加到 ~34 行（max-h-[34rem]）
- 隐藏滚动条（scrollbar-hide 类）

### EvolutionDialog — 进化中心

展示受控进化系统的候选和已发布 Skill。顶部标签切换 Trace 记录 / 候选列表 / 已发布 Skill。候选可点击"评测"运行回归验证，通过后"发布"。已发布 Skill 可查看详情和回滚。

### KnowledgeDialog — 知识摄取

从 URL、文件上传（PDF/DOCX/PPTX/XLSX/MD/TXT）或文本粘贴导入外部知识。支持列出和删除已导入的知识条目。

### API 客户端变更

V0.2.0 新增以下 API 函数：

**Job API：**
- `createChatJob(message, projectId)` → `POST /api/jobs`
- `getChatJob(jobId)` → `GET /api/jobs/{id}`
- `cancelChatJob(jobId)` → `POST /api/jobs/{id}/cancel`
- `subscribeChatJob(jobId, afterEventId, onEvent)` → `GET /api/jobs/{id}/events?after=N`（ReadableStream 解析 SSE）

**知识 API：**
- `ingestKnowledge()` / `uploadKnowledge()` / `fetchUserKnowledge()` / `deleteUserKnowledge()`

**进化 API：**
- `fetchTraces()` / `fetchEvolutionCandidates()` / `fetchEvolutionSkills()`
- `evaluateEvolutionCandidate()` / `publishEvolutionCandidate()` / `rejectEvolutionCandidate()` / `rollbackEvolutionSkill()`

### 类型变更

`Session` 接口新增：
- `activeJobId: string | null` — 当前后台 Job 的 ID
- `activeMessageId: string | null` — Job 对应的 assistant 消息 ID
- `lastEventId: number` — 已消费的最后事件序号

新增接口：
- `ChatJobStatus` — `queued | running | cancelling | completed | failed | cancelled | orphaned`
- `ChatJob` — 含 job_id, project_id, status, last_event_id 等字段
- `EvolutionCandidate` / `EvolutionSkill` — 含 status, version, conditions, recommended_params 等字段
- `AgentTraceSummary` — 含 run_id, status, tool_call_count 等字段

### 状态管理变更

- 重写 `sendMessage()`：先 `createChatJob()` 获取 job_id，再 `followJob()` 订阅事件流
- 新增 `followJob(sessionId, messageId, jobId)` 主循环：持续订阅事件流，断开时自动重连
- 新增 `resumeActiveJobs()`：页面启动时从 localStorage 恢复活跃 Job 并重新订阅
- 新增 `recordJobEvent(sessionId, messageId, eventId, type, data)`：将 SSE 事件路由到正确的消息和工具日志条目
- 取消操作改为 `cancelChatJob(jobId)`，不再使用旧的 `apiCancelChat()`

### 持久化策略

---

## 可恢复后台任务

发送消息时，前端先调用 `POST /api/jobs` 获取 `job_id`，再订阅：

```text
GET /api/jobs/{job_id}/events?after={lastEventId}
```

`Session` 持久化三个恢复字段：

- `activeJobId`：当前后台任务。
- `activeMessageId`：任务对应的 assistant 消息。
- `lastEventId`：最后处理的事件序号。

页面刷新后，Store 从本地和后端会话记录恢复这些字段，并自动重新订阅。短暂断网时订阅器会循环重试，已消费事件不会重复渲染。

点击取消调用 `POST /api/jobs/{job_id}/cancel`。关闭页面、刷新或普通网络断开不会取消任务。

---

## 启动方式

```bash
# 开发模式
cd frontend
npm install
npm run dev              # Vite 开发服务器 → :5173

# 完整启动（前后端同时）
# 在项目根目录
restart-services.bat     # Windows
```

## 配置项

前端配置与后端共享结构，通过设置对话框修改，映射到 `user_config.yaml` 格式。
