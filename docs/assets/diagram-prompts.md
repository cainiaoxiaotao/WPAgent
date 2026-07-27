# WPAgent 配图提示词 / Diagram Prompts

> 本文档管理 `docs/dev/` 和 `docs/user/` 中所有配图的 AI 生成提示词。
> 每个图片维护中文和英文两个版本，根据画图 AI 的语言偏好选择使用。
> 使用方法：将对应语言的提示词发给画图 AI，生成后将图片放入 `docs/assets/`，文件名与 ID 一致（例：`arch-01-overview.png`）。
> 更新文档配图后同步更新本文档中对应的提示词。
>
> This file manages all diagram prompts for `docs/dev/` and `docs/user/`.
> Each image has both Chinese and English prompts. Use either based on your AI's language preference.
> Generated images go into `docs/assets/` with filenames matching the ID (e.g. `arch-01-overview.png`).

> **统一风格要求：学术论文插图风格**
> 所有配图遵循以下准则：
> - 黑白为主，可搭配有限配色（深蓝、灰色），**不使用彩色渐变和阴影**
> - 纯 2D 扁平风格，无 3D 效果、无立体感、无光泽
> - 线条清晰简洁，边框用实线
> - 字体使用衬线字体（类似 Times New Roman），字号统一
> - 整体风格与气象/地学期刊（如 Journal of Applied Meteorology / Atmospheric Research）的系统架构图一致
>
> **统一英文风格要求：**
> All diagrams must follow academic paper style: black-and-white with limited color accents (dark blue, gray), no gradients, no shadows, no 3D effects, flat 2D line art, clear thin borders, serif font (Times New Roman-like), consistent with figures in meteorological/geoscientific journals.

---

## 01-architecture.md

### arch-01-overview

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/01-architecture.md` |
| **Purpose** | WPAgent 四层架构总览图，文档开篇主图 / Four-layer architecture overview |
| **Style** | 自下而上分层技术架构图，学术论文风格，2D 扁平无渐变 / Bottom-up layered tech architecture diagram, academic paper style, flat 2D no gradients |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 的四层技术架构图，自下而上排列，每层用水平区域分隔。

第四层（最底层）—— 基础设施层，浅灰色背景：
- 本地运行环境（Agent/Python/前端运行的机器，含文件存储和 CPU/内存）
- 远程通信层（SSH 连接封装：命令执行 + 文件传输）
- 远程服务器（标注：只做数值模拟，不处理数据）
三个方块横向排列。

第三层 —— 工具层，白色背景：
横向排列 8 个工具方块，每个用圆角矩形，浅蓝色边框：
1. 需求理解工具（NL → 结构化需求契约）
2. WRF 执行工具（通过远程通信层 运行 WPS/WRF）
3. PALM 执行工具（PALMPY → WRF4PALM → PALM）
4. 指标提取工具（读取 wrfout/PALM 输出提取指标）
5. 输出验证工具（L1 数据完整性 / L2 物理合理性 / L3 交叉验证）
6. 护栏检查工具（NaN、CFL、物理范围硬约束验证）
7. 图表生成工具（绘图提示词 → AI 自主调用 Python 绘制）
8. Python 执行工具（自定义分析 / ad-hoc 验证代码）

第二层 —— 大脑层 + 知识库，并列布局，紧密交互：
左侧 —— 大脑层，深蓝色背景，白色文字：
- 标题：WpaAgent — AI 主大脑（agno Agent）
- 内部标注：持续对话上下文（用户需求 / 需求契约 / 当前配置 / 实验历史 / 所有指标）
- 通过 Tool Calling 箭头连接到第三层工具层（标注箭头：tool calling）
- 通过"反问用户"箭头向上连接到第一层用户层
- 通过"查询/写入"双向箭头连接到右侧知识库
右侧 —— 知识库，浅绿色背景：
- 五个分区竖向排列：
  ① 物理方案手册（YSU / MYJ / Noah 等方案的气象学含义）
  ② 参数参考（domains / io_form / dynamics 等参数说明）
  ③ 绘图提示词库（35+ 种气象图生成提示词）
  ④ 错误诊断树（d04 损坏 / CFL 爆炸 / NaN / 文件锁的排查路径）
  ⑤ 历史经验库（每次 trial 的决策记录，跨会话持久化）

第一层（最顶层）—— 用户层，白色背景：
- CLI 交互模式（python main.py，代码框样式）
- 桌面客户端（Tauri + React，窗口图标样式）
两个方块横向排列。

关键交互标注：
1. 大脑层 → 工具层：Tool Calling（带箭头实线）
2. 工具层 → 基础设施层：实际调用（带箭头虚线）
3. 大脑层 → 知识库：双向箭头实线（标注：查询 + 写入）
4. 大脑层 → 用户层：双向箭头（标注：拿不准时问用户）
5. 右侧画一个大循环箭头标注：Trial 循环——直到收敛或 max_trials

配色方案（学术论文风格）：严格限制在深蓝、浅蓝、白、浅灰范围内，
不要使用彩色渐变色、阴影、3D 效果。文字用黑色，2D 扁平线条风格。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a four-layer technical architecture diagram of WPAgent, arranged bottom-up, each layer separated by a horizontal divider.

Layer 4 (bottom) — Infrastructure Layer, light gray background:
Three boxes arranged horizontally:
- Local Runtime (machine running Agent/Python/frontend, includes file storage and CPU/memory)
- Remote Communication Layer (SSH connection wrapper: command execution + file transfer)
- Remote Server (label: numerical computation only, no data processing)

Layer 3 — Tool Layer, white background:
8 tool boxes arranged horizontally, rounded rectangles with light blue borders:
1. Requirement Parser (NL → structured requirement contract)
2. WRF Executor (calls Remote Communication Layer to run WPS/WRF)
3. PALM Executor (PALMPY → WRF4PALM → PALM)
4. Metrics Extractor (read wrfout/PALM output, extract metrics)
5. Output Validator (L1 data integrity / L2 physical plausibility / L3 cross-validation)
6. Guard Checker (NaN, CFL, physical range constraints)
7. Chart Generator (plot prompts → AI uses execute_python to draw)
8. Python Executor (custom analysis / ad-hoc validation code)

Layer 2 — Brain Layer + Knowledge Base, side-by-side, tightly coupled:
Left — Brain Layer, dark blue background, white text:
- Title: WpaAgent — AI Brain (agno Agent)
- Inner text: Persistent conversation context (User Requirements / Requirement Contract / Current Config / Experiment History / All Metrics)
- Arrow down to Tool Layer labeled "Tool Calling"
- Arrow up to User Layer labeled "Ask User When Uncertain"
- Bidirectional arrow right to Knowledge Base labeled "Query / Write"
Right — Knowledge Base, light green background:
- Five sections stacked vertically:
  ① Physics Reference (meteorological meaning of YSU/MYJ/Noah schemes)
  ② Parameter Reference (domains / io_form / dynamics documentation)
  ③ Plot Prompt Library (35+ meteorological plot generation prompts)
  ④ Troubleshooting Tree (d04 corruption / CFL instability / NaN / file lock diagnosis)
  ⑤ Experience Log (trial decisions, cross-session persistence)

Layer 1 (top) — User Layer, white background:
Two boxes horizontally:
- CLI mode (python main.py, code-block style)
- Desktop Client (Tauri + React, window icon style)

Interaction annotations:
1. Brain Layer → Tool Layer: solid arrow labeled "Tool Calling"
2. Tool Layer → Infrastructure: dashed arrow labeled "Actual Invocation"
3. Brain Layer ↔ Knowledge Base: bidirectional solid arrow labeled "Query + Write"
4. Brain Layer ↔ User Layer: bidirectional arrow labeled "Ask When Uncertain"
5. Right side: large loop arrow labeled "Trial Loop — until convergence or max_trials"

Color palette (academic paper style): restrict to dark blue, light blue, white, light gray only.
No gradients, no shadows, no 3D effects. Text in black. Flat 2D line art style.
```

---

### arch-02-directory

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/01-architecture.md` |
| **Purpose** | 目录结构可视化 / directory tree visualization |
| **Style** | 树形目录图，学术论文风格，2D 扁平无渐变 / Tree diagram, academic paper style, flat 2D |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 项目的目录结构树形图，使用文件夹图标和文件图标区分。学术论文风格，2D 扁平，无渐变无阴影。

顶部标题：code/V4/ 目录结构

树结构（严格缩进对齐）：

V4/
├── agent/                      ← AI 大脑层（文件夹用浅蓝色背景框）
│   ├── runtime.py              Agent 主循环（agno Agent 封装）
│   ├── brain.py                大脑核心逻辑
│   ├── server.py               HTTP API 服务器模式
│   ├── output.py               终端输出 / 日志管理器
│   ├── events.py               事件定义
│   ├── storage.py              持久化存储
│   ├── provider/               ← AI 服务商适配层
│   │   ├── base.py             抽象接口
│   │   ├── anthropic.py        Claude
│   │   └── openai.py           OpenAI / 兼容 API
│   ├── tools/                  ← 工具定义
│   │   ├── wrf_tools.py        WRF 执行 / 配置工具
│   │   ├── palm_tools.py       PALM 执行工具
│   │   ├── knowledge_tools.py  知识库查询工具
│   │   ├── data_tools.py       数据下载 / 管理工具
│   │   ├── debug_tools.py      调试诊断工具
│   │   ├── execution_tools.py  Python 代码执行工具
│   │   ├── validation_tools.py 模拟输出验证工具
│   │   └── plot_prompts.py     绘图提示词库（35+ 种图）
│   ├── planning/               ← 任务规划
│   │   ├── planner.py          任务分解器
│   │   ├── reflector.py        结果反思器
│   │   ├── tracker.py          状态跟踪器
│   │   └── validators.py       验证器
│   ├── context/                上下文管理
│   │   └── compressor.py       上下文压缩器
│   └── memory/                 记忆管理
├── app/                        ← 应用层（从 V2 搬运）
│   ├── functions/              工具函数
│   │   ├── provider_wrf.py     WPS + WRF 远程执行
│   │   ├── provider_palm.py    PALM 远程执行
│   │   ├── provider_data.py    数据下载 / 预处理
│   │   ├── extract_metrics.py  读取 wrfout 指标
│   │   ├── guard_check.py      安全护栏检查
│   │   ├── validate_namelist.py namelist 验证
│   │   ├── requirement.py      需求契约
│   │   ├── apply_decision.py   应用参数修改
│   │   ├── error_analyzer.py   错误分析
│   │   ├── check_remote_env.py 远程环境检查
│   │   ├── domain_geometry.py  域几何计算
│   │   └── validation/         三级验证模块（L1/L2/L3）
│   ├── services/               公共服务
│   │   ├── ssh_skill_client.py SSH 通信客户端
│   │   └── namelist_renderer.py namelist 模板渲染
│   └── postprocessing/         后处理
│       ├── spatial.py          空间图
│       ├── timeseries.py       时序图
│       └── profiles.py         廓线图
├── knowledge/                  ← 知识库
│   ├── physics/                物理方案手册
│   ├── namelist/               参数参考
│   ├── palm/                   PALM 知识
│   ├── constraints/            WRF 约束规则
│   ├── troubleshooting/        错误诊断树
│   └── experience/             历史经验（运行时写入）
├── config/                     ← 配置文件
│   ├── user_config.yaml        （已 gitignore，含 API key）
│   ├── system_prompt.md        Agent 系统提示词
│   ├── scenarios/              场景配置 JSON
│   └── chengdu_*/ namelist.*   成都案例模板
├── frontend/                   ← 桌面客户端
│   ├── src/                    React 源码
│   │   ├── components/         UI 组件
│   │   ├── store/              zustand 状态管理
│   │   └── lib/                API 客户端
│   └── src-tauri/              Tauri 后端（Rust）
├── scripts/                    辅助脚本
├── tests/                      测试
├── docs/                       文档
├── main.py                     入口
└── requirements.txt            依赖

配色（学术论文风格）：深蓝色用于 agent/，浅蓝色用于 app/，浅绿色用于 knowledge/，
浅橙色用于 frontend/，灰色用于其余目录。无渐变色，无阴影。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a directory tree diagram for the WPAgent project. Use folder icons for directories and file icons for files. Academic paper style, flat 2D, no gradients no shadows.

Top title: code/V4/ Directory Structure

Tree structure (strict indentation alignment):

V4/
├── agent/                      ← AI Brain Layer (light blue folder background)
│   ├── runtime.py              Agent main loop (agno Agent wrapper)
│   ├── brain.py                Brain core logic
│   ├── server.py               HTTP API server mode
│   ├── output.py               Terminal output / log manager
│   ├── events.py               Event definitions
│   ├── storage.py              Persistent storage
│   ├── provider/               ← AI provider adapter layer
│   │   ├── base.py             Abstract interface
│   │   ├── anthropic.py        Claude
│   │   └── openai.py           OpenAI / compatible APIs
│   ├── tools/                  ← Tool definitions
│   │   ├── wrf_tools.py        WRF execution / config tools
│   │   ├── palm_tools.py       PALM execution tools
│   │   ├── knowledge_tools.py  Knowledge base tools
│   │   ├── data_tools.py       Data download / management
│   │   ├── debug_tools.py      Debugging tools
│   │   ├── execution_tools.py  Python code execution tool
│   │   ├── validation_tools.py Output validation tool
│   │   └── plot_prompts.py     Plot prompt library (35+ types)
│   ├── planning/               ← Task planning
│   │   ├── planner.py          Task decomposer
│   │   ├── reflector.py        Result reflector
│   │   ├── tracker.py          Status tracker
│   │   └── validators.py       Validators
│   ├── context/                Context management
│   │   └── compressor.py       Context compressor
│   └── memory/                 Memory management
├── app/                        ← Application layer (ported from V2)
│   ├── functions/              Tool functions
│   │   ├── provider_wrf.py     WPS + WRF remote execution
│   │   ├── provider_palm.py    PALM remote execution
│   │   ├── provider_data.py    Data download / preprocessing
│   │   ├── extract_metrics.py  Read wrfout metrics
│   │   ├── guard_check.py      Safety guard checks
│   │   ├── validate_namelist.py Namelist validation
│   │   ├── requirement.py      Requirement contract
│   │   ├── apply_decision.py   Apply parameter changes
│   │   ├── error_analyzer.py   Error analysis
│   │   ├── check_remote_env.py Remote env check
│   │   ├── domain_geometry.py  Domain geometry calculation
│   │   └── validation/         3-level validation (L1/L2/L3)
│   ├── services/               Shared services
│   │   ├── ssh_skill_client.py SSH client
│   │   └── namelist_renderer.py Namelist template renderer
│   └── postprocessing/         Post-processing
│       ├── spatial.py          Spatial plots
│       ├── timeseries.py       Time series plots
│       └── profiles.py         Profile plots
├── knowledge/                  ← Knowledge base
│   ├── physics/                Physics reference
│   ├── namelist/               Parameter reference
│   ├── palm/                   PALM knowledge
│   ├── constraints/            WRF constraint rules
│   ├── troubleshooting/        Troubleshooting tree
│   └── experience/             Historical experience (runtime writes)
├── config/                     ← Configuration
│   ├── user_config.yaml        (gitignored, contains API key)
│   ├── system_prompt.md        Agent system prompt
│   ├── scenarios/              Scenario JSON configs
│   └── chengdu_*/              Chengdu case templates
├── frontend/                   ← Desktop client
│   ├── src/                    React source
│   │   ├── components/         UI components
│   │   ├── store/              zustand state management
│   │   └── lib/                API client
│   └── src-tauri/              Tauri backend (Rust)
├── scripts/                    Helper scripts
├── tests/                      Tests
├── docs/                       Documentation
├── main.py                     Entry point
└── requirements.txt            Dependencies

Colors (academic paper style): dark blue for agent/, light blue for app/, light green for knowledge/,
light orange for frontend/, gray for remaining directories. No gradients, no shadows.
```

---

## 02-setup.md

### setup-01-flow

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/02-setup.md` |
| **Purpose** | 开发环境搭建步骤流程图 / Development environment setup flowchart |
| **Style** | 垂直流程图，学术论文风格，简洁清晰 / Vertical flowchart, academic paper style, clean |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 开发环境搭建的垂直流程图，从上到下，每个步骤用圆角矩形框，箭头连接。学术论文风格，2D 扁平，无渐变色。文字用黑色。

步骤 1（顶部）：克隆 / 进入项目目录
内容：cd code/V4/
图标或样式：终端代码框样式

步骤 2：创建 Python 虚拟环境
内容：python -m venv venv
      source venv/bin/activate  (Linux/Mac)
      venv\Scripts\activate     (Windows)
图标：Python 图标

步骤 3：安装依赖
内容：pip install -r requirements.txt
标注：包含 agno、anthropic、openai、netCDF4 等
图标：Python 包安装图标

步骤 4：配置 SSH（如果使用远程服务器）
内容：编辑 ~/.ssh/config
      添加 wrf-server 主机配置
右边分支出一个子步骤：测试连接
内容：ssh wrf-server 是否能连通

步骤 5：配置 AI API Key
内容：编辑 config/user_config.yaml 或设置环境变量
      export ANTHROPIC_API_KEY=YOUR_API_KEY
      或 export OPENAI_API_KEY=YOUR_API_KEY
右边分支出：可选使用 example 模板
内容：cp config/user_config.yaml.example config/user_config.yaml

步骤 6（底部）：验证安装
内容：python main.py
预期结果：出现欢迎界面和 > 提示符
图标：绿色对勾

右侧用虚线框标注："可选步骤"用于 SSH 配置和 API Key 配置
每一步左侧标注序号 ① ② ③ ④ ⑤ ⑥

配色（学术论文风格）：步骤框用浅蓝色背景，深蓝色边框，2D 无渐变。箭头用深灰色。
验证步骤用绿色边框和绿色对勾标注。
可选步骤的虚线框用浅灰色。无阴影。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a vertical flowchart for setting up the WPAgent development environment, top to bottom. Each step is a rounded rectangle connected by arrows. Academic paper style, flat 2D, no gradients, text in black.

Step 1 (top): Clone / Enter project directory
Content: cd code/V4/
Style: terminal code block style

Step 2: Create Python virtual environment
Content: python -m venv venv
         source venv/bin/activate  (Linux/Mac)
         venv\Scripts\activate     (Windows)
Icon: Python icon

Step 3: Install dependencies
Content: pip install -r requirements.txt
Note: includes agno, anthropic, openai, netCDF4, etc.
Icon: Python package install icon

Step 4: Configure SSH (if using remote server)
Content: Edit ~/.ssh/config
         Add wrf-server host configuration
Right branch: Test connection
Content: ssh wrf-server (verify connectivity)

Step 5: Configure AI API Key
Content: Edit config/user_config.yaml or set environment variable
         export ANTHROPIC_API_KEY=YOUR_API_KEY
         or export OPENAI_API_KEY=YOUR_API_KEY
Right branch: Optional: use example template
Content: cp config/user_config.yaml.example config/user_config.yaml

Step 6 (bottom): Verify installation
Content: python main.py
Expected result: welcome screen and > prompt appear
Icon: green checkmark

Right side annotation with dashed box: "Optional steps" for SSH and API Key configuration
Label each step with numbers 1 2 3 4 5 6 on the left

Colors (academic paper style): step boxes with light blue background, dark blue borders, flat 2D no gradients. Arrows in dark gray.
Verification step with green border and green checkmark.
Optional steps marked with light gray dashed box. No shadows.
```

---

## 03-agent-core.md

### agent-01-lifecycle

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/03-agent-core.md` |
| **Purpose** | 一次 `agent.run()` 的完整生命周期时序图 / Full lifecycle sequence diagram of `agent.run()` |
| **Style** | 标准 UML 时序图，学术论文风格，自顶向下时间线 / Standard UML sequence diagram, academic paper style |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 一次 agent.run() 调用的完整生命周期时序图，标准 UML 时序图风格。学术论文风格，2D 扁平，无渐变。

参与者（横向排列，顶部）：
1. 用户（User）
2. Agent 主循环（WpaAgent.run）
3. 上下文管理器（Context）
4. AI Provider（Anthropic/OpenAI）
5. 工具执行器（Tool Executor）
6. 工具函数（WRF/PALM Tools）

时间线（从上到下）：

1. 用户 → Agent.run：发送用户输入（自然语言）
2. Agent.run → Context：追加用户消息到对话历史
3. Agent.run → AI Provider：调用 chat()，传入全部对话 + tools schema
4. AI Provider → Agent.run：返回响应
   自检框（右侧标注）：判断响应类型
   - 分支 A（tool_use）：转入步骤 5
   - 分支 B（text）：转入步骤 8
5. Agent.run → Tool Executor：执行 name=xxx, input={...}
6. Tool Executor → 工具函数：调用具体函数
7. 工具函数 → Tool Executor：返回结果
   Tool Executor → Agent.run：返回格式化结果
   Agent.run → Context：追加 tool_result 到对话
   循环箭头回到步骤 3（继续调用 AI Provider）
8. Agent.run → 用户：返回最终文本回复

自检框说明：
- 如果 AI 需要继续调用工具 → 循环回到步骤 3
- 如果 AI 给出最终回复 → 进入步骤 8
- 如果 max_turns 耗尽 → 强制结束

右侧大括号标注：整个流程直到 AI 输出 text 或 max_turns 达到

配色（学术论文风格）：参与者头部用深蓝，时间线用浅蓝，纯色填充无渐变。
循环箭头用橙色（纯色线条，无渐变）以突出显示。无阴影。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a standard UML sequence diagram showing the full lifecycle of one agent.run() call in WPAgent. Academic paper style, flat 2D, no gradients.

Participants (arranged horizontally at top):
1. User
2. Agent Main Loop (WpaAgent.run)
3. Context Manager (Context)
4. AI Provider (Anthropic/OpenAI)
5. Tool Executor
6. Tool Functions (WRF/PALM Tools)

Timeline (top to bottom):

1. User → Agent.run: Send user input (natural language)
2. Agent.run → Context: Append user message to conversation history
3. Agent.run → AI Provider: Call chat() with full conversation + tools schema
4. AI Provider → Agent.run: Return response
   Self-check box (right annotation): Determine response type
   - Branch A (tool_use): go to step 5
   - Branch B (text): go to step 8
5. Agent.run → Tool Executor: Execute name=xxx, input={...}
6. Tool Executor → Tool Functions: Call the specific function
7. Tool Functions → Tool Executor: Return result
   Tool Executor → Agent.run: Return formatted result
   Agent.run → Context: Append tool_result to conversation
   Loop arrow back to step 3 (continue calling AI Provider)
8. Agent.run → User: Return final text response

Self-check annotations:
- If AI needs more tool calls → loop back to step 3
- If AI gives final text reply → go to step 8
- If max_turns exhausted → force end

Right brace annotation: entire process continues until AI outputs text or max_turns reached

Colors (academic paper style): participant headers in dark blue, timelines in light blue, solid fill no gradients.
Loop arrows in orange (solid line, no gradient) for emphasis. No shadows.
```

---

### agent-02-tool-calling

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/03-agent-core.md` |
| **Purpose** | Tool Calling 机制流程图 — 工具定义 → 注册 → 执行的完整链路 / Tool calling mechanism: definition → registration → execution |
| **Style** | 三列流程图，学术论文风格 / Three-column flowchart, academic paper style |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 的 Tool Calling 机制流程图，从左到右展示，展示工具从定义到执行的完整链路。学术论文风格，2D 扁平，无渐变。

三个垂直列，用虚线分隔：

左列 —— 工具定义（Tool Definition），浅蓝色背景：
- 每个工具是一个 JSON Schema + Python 函数
- 示例框（tool 1）：
  name: run_wrf
  description: "运行 WRF 模拟"
  input_schema: { domains, start_time, run_hours }
- 示例框（tool 2）：
  name: extract_metrics
  description: "提取 wrfout 指标"
  input_schema: { trial_dir }
- 显示 6 个工具的缩略框：run_wrf、run_palm、extract_metrics、guard_check、query_knowledge、apply_decision
- 标注：每个 tool 定义在 agent/tools/*.py 中

中间列 —— 注册与转换（Registration），白色背景：
- 箭头从左侧进入
- 框：load_all_tools() → 收集所有 tool schema
- 框：转换成 AI Provider 的 tool format（anthropic tool format / openai tool format）
- 右侧箭头到 AI Provider
- 标注：在 agent/runtime.py 的 __init__ 中完成

右列 —— 执行链路（Execution），浅橙色背景：
- AI Provider → Agent.run：返回 tool_use block
- Agent.run → Tool Executor：解析 name + input
- Tool Executor → 工具函数：直接调用对应的 Python 函数
- 工具函数 → Agent.run：返回结果
- Agent.run → Context：结果追加到对话
- 标注：执行结果自动加入下一轮 AI 调用的上下文

底部从右列回左列的箭头：
- Loop：执行结果 → 下一轮 AI 调用 → 可能的更多 tool use → ... → 最终 text 回复

箭头颜色（学术论文风格）：主流程用深蓝实线箭头。循环用橙色虚线箭头。无阴影。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a left-to-right flowchart showing the complete Tool Calling pipeline in WPAgent: from definition to registration to execution. Academic paper style, flat 2D, no gradients.

Three vertical columns separated by dashed lines:

Left column — Tool Definition, light blue background:
- Each tool is a JSON Schema + Python function
- Example box (tool 1):
  name: run_wrf
  description: "Run WRF simulation"
  input_schema: { domains, start_time, run_hours }
- Example box (tool 2):
  name: extract_metrics
  description: "Extract wrfout metrics"
  input_schema: { trial_dir }
- Thumbnail boxes for 6 tools: run_wrf, run_palm, extract_metrics, guard_check, query_knowledge, apply_decision
- Annotation: each tool defined in agent/tools/*.py

Middle column — Registration, white background:
- Arrow enters from left
- Box: load_all_tools() → collect all tool schemas
- Box: Convert to AI Provider tool format (anthropic tool format / openai tool format)
- Right arrow to AI Provider
- Annotation: done in agent/runtime.py __init__

Right column — Execution, light orange background:
- AI Provider → Agent.run: Return tool_use block
- Agent.run → Tool Executor: Parse name + input
- Tool Executor → Tool Function: Directly call corresponding Python function
- Tool Function → Agent.run: Return result
- Agent.run → Context: Append result to conversation
- Annotation: results automatically feed into next AI call

Bottom loop arrow from right column back to left:
- Loop: execution results → next AI call → more tool uses → ... → final text reply

Arrow colors (academic paper style): main flow in dark blue solid arrows. Loop in orange dashed arrows. No shadows.
```

---

### agent-03-provider

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/03-agent-core.md` |
| **Purpose** | Provider 抽象层类图，展示多 AI 服务商支持 / Provider abstraction class diagram showing multi-AI-provider support |
| **Style** | 简易 UML 类图，学术论文风格 / Simple UML class diagram, academic paper style |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 的 AI Provider 抽象层简易类图。学术论文风格，2D 扁平，无渐变。

居中放置抽象基类（abstract class，斜体名称，浅灰色背景）：
类名：AIProvider（<<abstract>>）
方法：
  + chat(messages, tools) → Response
  + count_tokens(text) → int

从基类向下引出两个具体实现类，带空心三角形箭头（继承关系）：

左侧实现类（深蓝色背景，白色文字）：
类名：AnthropicProvider
方法：
  + chat(messages, tools) → 调用 anthropic.messages.create()
  + count_tokens(text) → 使用 Anthropic tokenizer
标注：对应 model: claude-*

右侧实现类（深蓝色背景，白色文字）：
类名：OpenAIProvider
方法：
  + chat(messages, tools) → 调用 openai.chat.completions.create()
  + count_tokens(text) → 使用 tiktoken
标注：对应 model: gpt-* / deepseek-* / 其他兼容 OpenAI API 的服务商

右侧再引出一个虚线框：
注释框内容：通过 base_url 配置可指向任意兼容 OpenAI API 的国内/第三方服务商

底部标注：
用户通过 config/user_config.yaml 的 provider 字段自由切换：
yaml
provider: openai        → OpenAIProvider
model: deepseek-v4-flash

# provider: anthropic   → AnthropicProvider
# model: claude-sonnet-4-6

配色（学术论文风格）：抽象类浅灰色，实现类深蓝色纯色填充。箭头用深灰色实线。无渐变无阴影。
注释框用虚线边框，浅黄色背景。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a simple UML class diagram of the WPAgent AI Provider abstraction layer. Academic paper style, flat 2D, no gradients.

Center: Abstract base class (italic name, light gray background):
Class name: AIProvider (<<abstract>>)
Methods:
  + chat(messages, tools) → Response
  + count_tokens(text) → int

Two concrete implementation classes branching downward from the base class, connected by hollow triangle arrows (inheritance):

Left implementation (dark blue background, white text):
Class name: AnthropicProvider
Methods:
  + chat(messages, tools) → calls anthropic.messages.create()
  + count_tokens(text) → uses Anthropic tokenizer
Annotation: corresponds to model: claude-*

Right implementation (dark blue background, white text):
Class name: OpenAIProvider
Methods:
  + chat(messages, tools) → calls openai.chat.completions.create()
  + count_tokens(text) → uses tiktoken
Annotation: corresponds to model: gpt-* / deepseek-* / other OpenAI-compatible providers

A dashed box extends from the right side:
Note box content: Via base_url config, can point to any OpenAI-compatible domestic/third-party provider

Bottom annotation:
Users switch providers freely through config/user_config.yaml:
yaml
provider: openai        → OpenAIProvider
model: deepseek-v4-flash

# provider: anthropic   → AnthropicProvider
# model: claude-sonnet-4-6

Colors (academic paper style): abstract class in light gray, implementations in dark blue solid fill. Arrows in dark gray solid. No gradients no shadows.
Note box with dashed border and light yellow background.
```

---

### agent-04-multi-turn

| Field | Value |
|-------|-------|
| **Document** | `docs/dev/03-agent-core.md` |
| **Purpose** | 多轮 Trial 循环图 — Agent 如何迭代优化 / Multi-turn trial loop showing iterative optimization |
| **Style** | 流程图 + 循环，学术论文风格 / Flowchart with loop, academic paper style |

#### 中文版提示词

```
【图中所有文字必须使用中文】
画出 WPAgent 的多轮 Trial 循环流程图。学术论文风格，2D 扁平，无渐变。

从顶部"用户输入"开始，垂直向下流程：

步骤 1：用户输入
内容：自然语言描述模拟需求
框样式：圆角矩形，浅蓝色

步骤 2：需求解析
内容：AI 理解需求 → 输出需求契约（structured requirements）
框样式：圆角矩形，浅蓝色

步骤 3：执行 Trial
内容：生成 namelist → 运行 WPS → 运行 WRF
框样式：圆角矩形，浅蓝色
右侧标注：每个 trial 有唯一编号

步骤 4：结果验证
内容：提取指标 → 检查护栏 → 对照需求契约
框样式：菱形（决策框），浅橙色

步骤 5A（验证通过 → 向下）：
内容：任务完成，生成图表 + 总结报告
框样式：圆角矩形，浅绿色
标注：绿色对勾

步骤 5B（验证不通过 → 向右循环回到步骤 3）：
内容：AI 诊断失败原因 → 查询知识库 → 修改参数 → 下一轮 Trial
循环箭头从右测回到"执行 Trial"
标注：循环，附带 max_trials 上限

右侧大括号：
覆盖步骤 3-5B，标注：Trial Loop——每轮迭代优化参数

底部显示可选：
内容：所有 trial 的 namelist、wrfout、rsl 日志下载到本地归档

配色（学术论文风格）：主流程用深蓝箭头。循环路径用橙色粗线箭头。绿色用于"完成"状态。
菱形用浅橙色。纯色填充，无渐变无阴影。
```

#### English Prompt

```
【All text in the diagram must be in English】
Create a multi-turn Trial loop flowchart for WPAgent. Academic paper style, flat 2D, no gradients.

Start from "User Input" at the top, flowing downward:

Step 1: User Input
Content: Natural language description of simulation requirements
Style: Rounded rectangle, light blue

Step 2: Requirement Parsing
Content: AI understands request → outputs structured requirement contract
Style: Rounded rectangle, light blue

Step 3: Execute Trial
Content: Generate namelist → Run WPS → Run WRF
Style: Rounded rectangle, light blue
Right annotation: Each trial has a unique ID

Step 4: Result Verification
Content: Extract metrics → Check guards → Validate against requirement contract
Style: Diamond (decision node), light orange

Step 5A (verification passes → down):
Content: Task complete, generate charts + summary report
Style: Rounded rectangle, light green
Annotation: green checkmark

Step 5B (verification fails → right loop back to Step 3):
Content: AI diagnoses failure → queries knowledge base → modifies parameters → next trial
Loop arrow from right side back to "Execute Trial"
Annotation: Loop with max_trials limit

Right brace:
Covers Steps 3-5B, labeled: Trial Loop — iterative parameter optimization per round

Optional bottom section:
Content: All trial namelist, wrfout, rsl logs downloaded to local archive

Colors (academic paper style): main flow in dark blue arrows. Loop path in thick orange line arrows. Green for "complete" state.
Diamond in light orange. Solid fill, no gradients no shadows.
```

---

## 后续文档配图（预留） / Reserved Diagrams

### arch-03-data-flow
> 对应 / Document: `docs/dev/01-architecture.md`，数据流图 / Data flow diagram

### app-01-functions
> 对应 / Document: `docs/dev/04-app-layer.md`，Functions 模块依赖图 / Functions module dependency diagram

### kb-01-structure
> 对应 / Document: `docs/dev/05-knowledge-base.md`，知识库组织结构图 / Knowledge base organization diagram

### front-01-layout
> 对应 / Document: `docs/dev/06-frontend.md`，桌面客户端布局图 / Desktop client layout diagram
