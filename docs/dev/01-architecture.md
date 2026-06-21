# WPAgent 系统架构

## 概述

WPAgent 是一个 **AI 驱动的 WRF/PALM 气象数值模拟智能体系统**。用户用自然语言描述模拟需求（如"成都区域 2025-01-08 00:00 4 层嵌套 WRF 模拟"），AI 大脑自动完成需求解析、配置生成、远程执行、结果诊断、参数调优的全流程。

与旧版（基于 if/else 硬编码决策的自动化脚本）的关键区别：新版将决策权交给 AI 模型，系统架构围绕 AI agent 的 tool calling 机制重新设计。

> ![架构总览](../assets/image/arch-01-overview_zh.png)
> *图：WPAgent 四层架构总览*

---

## 四层架构

系统从下到上分为四层：

| 层级 | 名称 | 职责 |
|------|------|------|
| 4 | 用户层 | 交互入口，CLI / 桌面客户端 |
| 3 | 大脑层 + 知识库 | 决策引擎 + 专业知识存储 |
| 2 | 工具层 | 具体功能的函数级封装 |
| 1 | 基础设施层 | SSH 通信、远程执行、本地存储 |

### 第 1 层：基础设施层

基础设施层提供系统运行所需的外部资源：

**SSH-Skill** — 统一的远程通信层。所有 SSH 操作通过 `app/services/ssh_skill_client.py` 的 `SshSkillClient` 进行，使用预配置的 `wrf-server` 别名。支持连接池、跳板机、隧道转发，禁止手写 raw SSH 命令。

**远程服务器** — 只做纯数值计算。WPS（WRF Preprocessing System）和 WRF 主程序在远程 Linux 服务器上运行。数据提取、验证分析、图表生成全部在本地完成。

**本地文件存储** — 包括 ERA5 数据下载缓存、WPS 静态地理数据、历史 trial 归档。目录结构：

```
data/
├── downloads/era5/       # ERA5 数据缓存
├── download/era5/        # （旧版路径）
├── wps_static/           # WPS 静态地理数据
├── state/                # 运行时状态
├── logs/                 # 运行日志
├── palm_prep/inputs/     # PALM 预处理输入
├── jobs/                 # 持久化后台 Job 事件流
└── traces/               # Agent 运行 Trace 记录
```

### 第 2 层：工具层

工具层是大脑层可直接调用的函数集合。每个工具是一个 **JSON Schema 定义 + Python 执行函数**的组合。

| 工具 | 文件 | 功能 |
|------|------|------|
| `run_wrf` | `agent/tools/wrf_tools.py` | 生成 namelist → WPS → WRF 完整执行链路 |
| `run_palm` | `agent/tools/palm_tools.py` | PALMPY → WRF4PALM → PALM 执行链路 |
| `extract_metrics` | `app/functions/extract_metrics.py` | 从 wrfout 提取 2m 温度、10m 风速、降水等指标 |
| `guard_check` | `app/functions/guard_check.py` | 安全约束验证（数值范围、物理一致性） |
| `validate_namelist` | `app/functions/validate_namelist.py` | namelist 参数合法性校验 |
| `apply_decision` | `app/functions/apply_decision.py` | 将 AI 决策写入 namelist 配置 |
| `query_knowledge` | `agent/tools/knowledge_tools.py` | 查询知识库获取专业知识 |
| `download_data` | `agent/tools/data_tools.py` | 数据下载与预处理 |
| `check_env` | `app/functions/check_remote_env.py` | 检查远程服务器环境状态 |
| `domain_geometry` | `app/functions/domain_geometry.py` | 计算嵌套域几何参数 |
| `diagnose_error` | `agent/tools/debug_tools.py` | 分析 rsl 日志定位错误原因 |
| `configure_palm` | `agent/tools/palm_tools.py` | PALM 配置生成 |
| `edit_source_file` | `agent/tools/debug_tools.py` | 安全地在项目内编辑 .py 文件 |
| `web_search` | `agent/tools/web_tools.py` | 联网搜索（Tavily/HTTP/browser） |
| `fetch_webpage` | `agent/tools/web_tools.py` | HTTP 页面抓取 |
| `browser_read_page` | `agent/tools/web_tools.py` | Playwright 浏览器渲染页面读取 |
| `prepare_radar_obsgrid` | `agent/tools/obsgrid_tools.py` | 雷达观测转 WRF OBS_DOMAIN 文件 |
| `list_evolution_candidates` | `agent/tools/evolution_tools.py` | 查看进化候选 |
| `list_skills` | `agent/tools/evolution_tools.py` | 查看已发布 Skill |
| `match_skills` | `agent/tools/evolution_tools.py` | 按条件匹配 Skill |
| `evaluate_evolution_candidate` | `agent/tools/evolution_tools.py` | 运行候选回归评测 |

工具函数的实现在 `app/functions/` 下（从 V2 搬运并改进），工具注册和 schema 定义在 `agent/tools/`。这种分离使工具函数与 AI 框架解耦——同一函数可通过不同框架暴露。

### 第 3 层：大脑层 + 知识库

大脑层是整个系统的决策中心。它基于 **agno Agent 框架**，封装了 AI 模型调用、tool calling 循环、上下文管理等功能。

**核心文件**：`agent/runtime.py` 中的 `WpaAgent` 类。

大脑持有的完整上下文：
- 用户原始需求（自然语言）
- 需求契约（结构化要求，`app/functions/requirement.py`）
- 当前配置（完整 namelist）
- 实验历史（所有 trial 的指标 + 决策 + 结果）
- 可用的工具列表

**AI Provider 抽象**：系统支持多个 AI 服务商，通过统一的抽象接口切换：

| Provider | 文件 | 支持的模型 |
|----------|------|-----------|
| AnthropicProvider | `agent/provider/anthropic.py` | Claude 系列 |
| OpenAIProvider | `agent/provider/openai.py` | GPT 系列、DeepSeek 等兼容 API |

> ![Provider 类图](../assets/image/agent-03-provider_zh.png)
> *图：AI Provider 抽象层*

**新子系统**（V0.2.0 新增）：

| 模块 | 文件 | 功能 |
|------|------|------|
| 后台 Job 管理器 | `agent/jobs.py` | 持久化 Agent 任务，支持断线续跑和事件重放 |
| Trace 记录 | `agent/evolution/trace_store.py` | 每次 Agent 运行的完整结构化记录 |
| 受控进化 | `agent/evolution/` | 从成功 Trace 提炼候选 → 回归评测 → 人工发布 |
| 知识摄取 | `app/knowledge_ingestion/` | 外部知识自动导入（URL/PDF/DOCX/PPTX/XLSX） |
| 联网搜索 | `app/web_search/` | Tavily/HTTP/Playwright 三级搜索引擎适配 |
| 观测网格 | `agent/tools/obsgrid_tools.py` | 雷达风廓线 → WRF OBS_DOMAIN 文件转换 |
| 回归评测 | `evals/` | namelist 参数回归评测数据集 |
| 测试框架 | `tests/` | pytest 单元/集成测试（11 个测试文件） |

**知识库**与大脑层并列，存储 WRF/PALM 领域的专业知识：

```
knowledge/
├── physics/              物理方案手册（YSU/MYJ/Noah 等的气象学含义和适用场景）
├── namelist/             参数参考（domains、io_form、dynamics 等）
├── palm/                 PALM 配置与参数
├── constraints/          WRF 约束规则（IO 格式、嵌套比例、物理方案组合等）
├── troubleshooting/      错误诊断树（d04 损坏、CFL 爆炸、NaN、文件锁）
└── experience/           历史经验库（运行时自动积累，跨会话持久化）
```

知识库通过 `query_knowledge` tool 供大脑层查询，大脑也能通过写入操作将新经验存入 `experience/` 目录。

### 第 4 层：用户层

用户层提供两个交互入口：

**CLI 模式**（主力）：

```bash
# 交互模式
python main.py

# 单次运行
python main.py -i "成都区域 4层嵌套 WRF 模拟"

# 恢复中断
python main.py --resume

# 服务器模式（HTTP API）
python main.py --server --port 8000
```

**桌面客户端**（React + Tauri）：通过 `restart-services.bat` 启动，提供 Codex 风格的聊天界面、多会话管理、流式输出、工具调用可折叠展示等特性。

服务器模式基于 FastAPI，提供以下 API：

| 接口 | 说明 |
|------|------|
| `POST /api/chat` | 发送消息（创建 Job 并订阅事件流，向后兼容） |
| `GET /api/health` | 健康检查（含 active_job_id） |
| `POST /api/cancel` | 取消当前活跃 Job |
| `POST /api/jobs` | 创建后台 Agent Job |
| `GET /api/jobs/{id}` | 查询 Job 状态 |
| `GET /api/jobs/{id}/events?after=N` | 订阅/重放持久化事件 |
| `POST /api/jobs/{id}/cancel` | 按 ID 取消 Job |
| `GET /api/docs` | 文档目录列表 |
| `GET /api/docs/{category}/{filename}` | 返回渲染后的 markdown 文档 |
| `GET /api/media` | 静态文件服务 |
| `GET /api/traces` | 列出 Agent 运行 Trace |
| `GET /api/traces/{project_id}/{run_id}` | 获取完整 Trace |
| `GET /api/evolution/candidates` | 列出进化候选 |
| `POST /api/evolution/candidates/{id}/evaluate` | 运行候选回归评测 |
| `POST /api/evolution/candidates/{id}/publish` | 人工确认发布（需 confirm=true） |
| `POST /api/evolution/candidates/{id}/reject` | 拒绝候选 |
| `GET /api/evolution/skills` | 列出已发布 Skill |
| `POST /api/evolution/skills/{id}/rollback` | 回滚 Skill |
| `POST /api/knowledge/ingest` | URL/文本知识摄取 |
| `POST /api/knowledge/upload` | 文件上传知识摄取（PDF/DOCX/PPTX/XLSX） |
| `GET /api/knowledge/user` | 列出用户导入知识 |
| `DELETE /api/knowledge/user/{filename}` | 删除用户知识 |

---

> ![目录结构](../assets/image/arch-02-directory_zh.png)
> *图：项目目录结构*

---

## 核心流程

### 一次完整的模拟任务

1. **用户输入** → 自然语言描述（如"成都 2025-01-08 4 层嵌套 WRF 模拟 3 小时"）
2. **需求解析** → AI 将自然语言翻译成结构化需求契约（`requirement.py`）
3. **环境检查** → 调用 `check_env` 确认远程服务器就绪
4. **执行 Trial** → 生成 namelist → WPS（预处理） → WRF（主计算）
5. **结果提取** → 下载 wrfout → `extract_metrics` 提取指标
6. **验证** → 对照需求契约逐项检查（所有域都可读？指标合理？）
7. **诊断与迭代** → 如果验证未通过，AI 查询知识库/分析日志 → 修改参数 → 进入下一轮 Trial
8. **完成** → 所有约束满足 → 生成图表 + 总结报告

### 数据流

```
用户输入 → 大脑层解析 → 工具层执行 → 远程服务器计算 → 结果回传 → 大脑分析 → 输出给用户
                               ↕
                            知识库查询
```

---

## 设计决策记录

| 决策 | 选择 | 原因 |
|------|------|------|
| AI 框架 | agno | 相比直接调 API，agno 提供了 tool calling 循环的标准实现 |
| 服务商解耦 | Provider 抽象层 | 不绑定单一服务商，支持国内 API（兼容 OpenAI 的都可以） |
| 远程架构 | 远程计算 + 本地分析 | WRF 需要 Linux + MPI 环境，本地只做轻量分析 |
| 知识库形式 | 纯 Markdown 文件 | 无需向量数据库，减少运维复杂度，AI 足以理解结构化文本 |
| SSH 通信 | ssh-skill | 避免手写 raw SSH 的断连和跳板机等问题 |
| 旧版复用 | 搬运 functions 不搬运逻辑 | 旧版工具函数是正确的，但决策逻辑（if/else）被 AI 替代 |

---

## 新旧版本对比

| 场景 | 旧版 | 新版 |
|------|----------|----------|
| 用户说"成都 4 层 1km" | 手工翻译成 Python dict | AI 解析 → 检查完整性 → 缺啥问啥 |
| d04 损坏 | validation 标黄 → 通过 | 查需求契约 → d04 必须好 → FAIL |
| WRF 崩溃 | 直接 fail，人工排查 | 查知识库 → 诊断原因 → 尝试修复 |
| 改参数 | if/else 硬编码 | AI 结合知识库给出气象学理由 |
| 换 AI 模型 | 改 Python 代码 | 改一行配置文件 |
| 重复错误 | 换了对话就忘 | memory 自动记录，下次加载 |
| 实验整体认知 | 每个函数只知道自己的输入 | 大脑持有全实验上下文 |
