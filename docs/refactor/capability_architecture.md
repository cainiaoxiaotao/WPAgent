# WPAgent 目标架构：从工具堆叠到能力模块

## 文档用途

本文档描述 WPAgent 重构的目标架构——**能力模块系统（Capability Module System）**。
当前系统以"工具堆叠"（flat tool stacking）为主：所有注册的 @tool 被平等地暴露给 LLM，
工具间通过共享全局变量（如 `_TRIAL_STATE`、`_PLAN_STATE`）松散耦合。
重构的目标是将系统重组为按专业能力分层的模块化架构。

---

## 全局 ID 与路径规则

目标架构必须统一 ID 边界，避免 `project_id`、`session_id`、`case_id`、run id 和 artifact id 混用。

| ID | 含义 | 是否作为默认路径层级 |
|---|---|---|
| `project_id` | 项目 / 工作空间隔离层。 | 是 |
| `case_id` | 一个模拟案例，由 `case_control` 创建和管理。 | 是 |
| `session_id` | 一次前端对话或交互会话。 | 否，写入 manifest / trace |
| `wrf_run_id` | 一次 WRF 运行尝试。 | 是 |
| `palm_run_id` | 一次 PALM 运行尝试。 | 是 |
| `job_id` | 后台任务 ID。 | 否，写入 manifest |
| `remote_job_id` | 远程调度器任务 ID。 | 否，写入 manifest |
| `artifact_id` | 单个产物索引。 | 否，由 `artifact_control` 管理 |

推荐本地 artifact 路径：

```text
data/projects/{project_id}/cases/{case_id}/
  wrf/
    runs/{wrf_run_id}/
  palm/
    runs/{palm_run_id}/
  diagnosis/
  reports/
```

`session_id` 不作为默认目录层级，因为同一个 case 需要跨会话恢复和继续执行。它必须写入 manifest，用于追踪是哪次会话创建或更新了相关 run。

## 目标范围与计算范围

目标架构必须区分用户目标和模式计算配置：

| 概念 | 含义 | 规则 |
|---|---|---|
| `target_area A` | 用户真正关心的目标区域。 | 不可缩小，不可替换。 |
| `simulation_domain C` | WRF / PALM 实际计算区域。 | 可扩大，但必须覆盖 A。 |
| `target_time B` | 用户真正关心的目标时间段。 | 不可缩短，不可替换。 |
| `simulation_time D` | 模式实际积分时间段。 | 可扩展，但必须覆盖 B。 |

允许在诊断证据充分、资源影响已估算、必要时用户确认的前提下扩大 C 或扩展 D。任何阶段都不能悄悄改变 A 或 B。

默认展示、验证摘要和用户报告应聚焦 A / B。C / D 主要用于模式计算、边界缓冲、spin-up 和诊断说明。

---

## 架构分层

```
┌─────────────────────────────────────────────────────────────┐
│                      LLM (AI 大脑)                          │
│  通过 function calling / tool use 与 Agent 层交互            │
└──────────────────────┬──────────────────────────────────────┘
                       │ tool calling
┌──────────────────────▼──────────────────────────────────────┐
│  Agent 层 (agent/)                                          │
│  · runtime.py — 手动工具调用循环                              │
│  · context/   — 上下文压缩与连续性                              │
│  · planning/  — 任务分解、步骤追踪、复盘                        │
│  · provider/  — LLM API 适配层                                │
│  · tools/     — @tool 定义（函数签名 + schema）                │
│  · evolution/ — Trace 记录、经验蒸馏、Skill 评测发布            │
│  Role: 编排 LLM 与 Capability 之间的调用流程                   │
├──────────────────────────────────────────────────────────────┤
│  Agent Tool 层 (agent/tools/)                                │
│  * 对 LLM 暴露的 @tool 函数入口                                │
│  * 每个 tool 是一个薄包装：校验参数 → 调用 Capability → 格式化返回 │
│  * 不包含核心逻辑——逻辑在 Capability 中                        │
├──────────────────────────────────────────────────────────────┤
│  Capability 层 (app/capabilities/)  ← 重构目标                 │
│  * 专业能力模块，每个模块对应一个 WRF/PALM 子领域                │
│  * 可以包含多个内部 Service/Engine                             │
│  * 自身承载该领域所需的知识（常量、经验、约束规则）               │
│  * 对外暴露统一接口供 Agent Tool 调用                           │
│  候选模块：                                                   │
│  · namelist      — namelist 生成、校验、参数管理                 │
│  · wrf_exec      — WRF 运行（run_wrf, check_wrf_job 等）       │
│  · palm          — PALM 全流程（PALMPY/WRF4PALM/PALM）         │
│  · validation    — L1/L2/L3 验证                               │
│  · knowledge     — 知识库查询、搜索、写入                       │
│  · data_source   — 数据源注册、获取、上传                       │
│  · radar         — 雷达数据处理                                 │
│  · web_search    — 联网搜索与网页抓取                           │
│  · evolution     — Skill 注册、评测、匹配                       │
│  · remote_access — SSH 远程执行                                │
│  · visualization — 绘图提示词生成与编排                          │
├──────────────────────────────────────────────────────────────┤
│  Service / Engine 层 (app/services/, app/functions/)          │
│  * 纯粹的领域逻辑实现，无 tool 包装                             │
│  * Service 一般指轻量服务，Engine 指较重执行引擎                │
│  * 可被多个 Capability 复用                                    │
├──────────────────────────────────────────────────────────────┤
│  Knowledge / Memory / Rules / Prompts                         │
│  * 可配置的知识来源                                            │
│  · knowledge/         — Markdown 知识库                        │
│  · config/            — 静态配置文件                            │
│  · agent/planning/    — 规划模板                                │
│  · agent/tools/*.py   — tool description（由 LLM 读取）        │
│  * Skill 也属于知识来源，但以可执行/可评测形式存在               │
└──────────────────────────────────────────────────────────────┘
```

---

## 核心概念说明

### Agent Tool（入口层）

- 位于 `agent/tools/`，使用 `@tool` 装饰器注册
- 作用：对 LLM 暴露标准化的函数签名 + schema
- 每个 tool 应尽可能薄：参数校验 → 调用 Capability → 结果格式化
- **不包含**核心领域逻辑，不直接 import 第三方 SDK

### Capability（能力模块）

- 位于 `app/capabilities/`（重构目标）
- 是专业能力模块，封装一个完整的子领域
- 特征：
  - 有自己的内部目录结构（`__init__.py`、`service.py`、`engine.py` 等）
  - 可以包含多个类/函数，对外统一导出能力接口
  - 承载该领域特有的常量和规则（如物理方案配对表、io_form 限制等）
  - 可以被多个 Agent Tool 调用
- 典型结构：
  ```
  capabilities/wrf_namelist/
  ├── __init__.py         # 统一导出
  ├── service.py          # 业务逻辑
  ├── schemas.py          # 参数 schema 和校验
  ├── templates/          # namelist 模板
  └── rules.py            # 领域规则（配对、约束）
  ```

### Service / Engine

- 位于 `app/services/`、`app/functions/`
- 纯粹的领域逻辑，**不感知 tool 存在**
- `Engine` 指重量级执行引擎（如 `provider_wrf`），`Service` 指轻量服务
- 可被多个 Capability 共享

### Knowledge / Memory / Rules / Prompts

| 类型 | 位置 | 说明 | 是否运行时送入 LLM |
|------|------|------|-------------------|
| 知识库 | `knowledge/` | Markdown 文件，按主题组织 | 由 `query_knowledge` 工具按需读取 |
| 配置文件 | `config/` | YAML 配置（用户配置、数据源注册） | 仅作为初始参数，不直接送入 |
| 约束规则 | `knowledge/constraints/` | 物理方案配对、嵌套约束等 | 按需查询 |
| System Prompt | `config/system_prompt.md` | 角色定位 + 工作流程 + 决策树 | **是**，作为 system message |
| Tool Description | `agent/tools/*.py` | 每个 tool 的 `docstring` + `name` | **是**，作为 tool schema 送入 |
| Skill Instructions | `.claude/skills/` | SKILL.md 中的指令 | 被加载时为 system message |

### Skill

- 位于 `.claude/skills/<skill-name>/SKILL.md`
- 作用：指导 AI Agent 的**行为流程**，不替代 tool 执行
- Skill 包含流程步骤、约束条件、使用规范
- 由 `Skill 工具` 加载，作为 system prompt 的一部分注入
- 当前系统中 `ssh-skill` 是一个已加载的 Skill

### 顶层 Skill 与 Backend 子类

WPAgent 目标架构统计 Skill 数量时，只统计顶层 Skill。当前顶层 Skill 总数按 21 个记录。

`palmpy-workflow` 和 `wrf4palm-workflow` 是 `palm-driver-generation` 下的 backend 子类，不计入顶层 Skill 总数：

```text
palm-driver-generation
  ├─ palmpy-workflow      # backend 子类，生成 static driver
  └─ wrf4palm-workflow    # backend 子类，生成 dynamic driver
```

保留 backend 子类文档是为了描述具体软件的配置、运行、收集和验证细节；架构层面仍然只把 `palm-driver-generation` 作为一个顶层 Skill。

---

## 边界与约束

1. **Capability 不直接调用 LLM**——LLM 交互由 Agent 层统一管理
2. **Agent Tool 不包含核心逻辑**——核心逻辑移至 Capability 或 Service
3. **Service 之间不循环依赖**——Service 可被多个 Capability 依赖，但 Service 内部不感知 Capability
4. **Capability 内部可以互相调用**——但通过接口而非共享全局变量
5. **全局状态逐步消除**——当前 `_TRIAL_STATE`、`_PLAN_STATE` 等全局共享变量应被显式注入替代
6. **Skill 只指导流程，不执行 tool**——Skill 描述"怎么做"，不实现"做什么"

---

## 重构原则

- 每次只拆分/重组一个 Capability，保持其他部分稳定
- 先对工具做"讨论"（使用 `tool_discussion_template.md`）再动手
- 拆分过程中保持向后兼容：旧 @tool 函数签名不变，内部转而调用新 Capability
- 全部完成后再清理旧代码
- **不修改当前运行逻辑**——所有重构行为以文档先行、实现后置

---

## 待讨论问题

- Capability 之间是否允许直接调用？或必须通过 Agent 编排？
- 部分工具横跨多个 Capability（如 `validate_output` 涉及 WRF 验证和 PALM 验证），应如何归属？
- plot_prompts.py 是纯数据（提示词字典），应划归 Knowledge 还是 Capability？
- validate_namelist 的校验逻辑目前分散在多个文件中，应统一到 namelist Capability

---

## SimulationIntentRouter 设计

### 1. 定位

SimulationIntentRouter 是系统的一个**内部 Capability / 服务层组件**，不属于 Skill。

- 它是 **Capability**：封装"任务意图识别"这一专业领域，拥有独立的规则、模型、分类逻辑
- 它不是 **Skill**：不指导 LLM 的行为流程，而是在 LLM 行动之前分析输入、决定后续配置
- 它通常 **不作为 Agent Tool 暴露**：LLM 不需要调用它，它在 runtime 层面自动触发
- 它发生在 Agent **正式规划和调用 tools 之前**：是每轮（或用户新消息时）的前置分析环节

### 2. 目标

- **识别用户任务类型**：判定用户当前想做什么（WRF 模拟、PALM 模拟、诊断、闲聊等）
- **判断当前任务阶段**：识别任务处于规划、执行、验证、复盘等哪个阶段
- **决定需要加载哪些 Skills**：根据意图筛选相关的 Skill 文件注入 system prompt
- **决定需要暴露哪些 Tool groups**：按任务类型裁剪 tools 列表，减少 LLM 上下文噪音
- **判断是否需要向用户追问关键信息**：当信息不足以明确意图时，主动生成追问

### 3. 输入

| 字段 | 来源 | 说明 |
|------|------|------|
| `user_message` | 用户最新输入 | 当前轮次的自然语言请求 |
| `conversation_summary` | Runtime 上下文压缩 | 历史对话的压缩摘要（由 compressor 产出） |
| `active_case` | Case 管理 | 当前工作案例元数据（项目、时间范围、区域） |
| `active_job` | Job 管理 | 当前正在执行的作业信息 |
| `available_artifacts` | Artifact 管理 | 已生成的数据文件列表（wrfout、namelist、图表等） |
| `current_stage` | Plan tracker | 当前 plan 的阶段（idle、planning、executing、validating、completed） |
| `last_tool_result` | Runtime | 最近一次 tool 调用的结果（摘要格式） |

### 4. 输出

以结构化 JSON 形式输出意图判定结果：

```json
{
  "intent": "wrf_to_palm_simulation",
  "confidence": 0.92,
  "stage": "planning",
  "skills_to_load": [
    "simulation-planning",
    "data-preparation",
    "wrf-namelist-generation",
    "wrf-output-validation",
    "palm-driver-generation",
    "palm-namelist-generation"
  ],
  "backend_skills_to_load_by_parent": {
    "palm-driver-generation": [
      "palmpy-workflow",
      "wrf4palm-workflow"
    ]
  },
  "tool_groups_to_enable": ["planning", "case", "data", "wrf", "palm", "knowledge"],
  "need_clarification": true,
  "questions": ["请确认模拟时间范围。"],
  "reason": "用户同时提到 WRF 模拟和 PALM 输入。"
}
```

字段说明：

| 字段 | 类型 | 说明 |
|------|------|------|
| `intent` | string | 识别的意图类型 |
| `confidence` | float [0,1] | 分类置信度 |
| `stage` | string | 当前任务阶段 |
| `skills_to_load` | string[] | 需要加载的顶层 Skill 名称列表 |
| `backend_skills_to_load_by_parent` | object | 由父级顶层 Skill 在执行时选择和加载的 backend 子类，不由 Router 当作顶层 Skill 直接调度 |
| `tool_groups_to_enable` | string[] | 需要暴露给 LLM 的工具分组 |
| `need_clarification` | bool | 是否需要追问 |
| `questions` | string[] | 追问列表（仅 need_clarification=true 时） |
| `reason` | string | 分类依据简述 |

### 5. 需要识别的 Intent 类型

| # | Intent | 说明 | 典型触发词 |
|---|--------|------|-----------|
| 1 | `general_chat` | 普通对话，不涉及模拟任务 | "你好"、"谢谢"、"什么是 WRF" |
| 2 | `project_explanation` | 询问项目功能、架构 | "你们能做什么"、"架构是怎样的" |
| 3 | `wrf_simulation` | WRF 模拟任务 | "运行 WRF"、"WRF 模拟"、"跑 WRF" |
| 4 | `palm_simulation` | PALM 大涡模拟 | "PALM 模拟"、"LES"、"大涡模拟" |
| 5 | `wrf_to_palm_simulation` | WRF 提供边界驱动 PALM | "用 WRF 驱动 PALM"、"嵌套模拟" |
| 6 | `data_preparation` | 数据准备（ERA5、GIS） | "下载 ERA5"、"准备数据"、"DEM" |
| 7 | `wrf_diagnosis` | WRF 结果诊断、查错 | "WRF 崩了"、"CFL 错误"、"rsl 日志" |
| 8 | `palm_diagnosis` | PALM 结果诊断、查错 | "PALM 报错"、"NaN in PALM" |
| 9 | `visualization` | 绘图、可视化 | "画图"、"可视化"、"绘制剖面" |
| 10 | `knowledge_management` | 知识库管理 | "添加知识"、"查一下知识库" |
| 11 | `evolution_management` | 进化系统管理 | "Skill 列表"、"评测候选经验" |
| 12 | `code_development` | 代码开发相关 | "修改代码"、"加个工具"、"开发" |

### 6. 识别策略

采用**三层递进策略**，优先使用低开销方式，仅在必要时调用 LLM：

```
第 1 层 ── 规则匹配（规则优先）
─────────────────────────────
· 基于关键词/正则的快速匹配
· 覆盖高频、模式明确的意图（general_chat, wrf_simulation 等）
· 规则来自 config/intent_rules.yaml，可配置
· 规则命中且置信度 > 阈值（如 0.85）时直接返回，不走后续

第 2 层 ── 上下文补全
─────────────────────────────
· 结合 current_stage、active_case、last_tool_result 修正意图
· 例如：当前 stage=executing 且刚跑完 WRF，用户说"看看结果" → wrf_diagnosis
· 用少量上下文规则补全，不调用 LLM

第 3 层 ── LLM 分类（低置信度兜底）
─────────────────────────────
· 规则和上下文都无法确定时（置信度 < 阈值）
· 使用小 prompt（classify_intent.md）调用 LLM
· prompt 只包含：intent 类型列表 + 判断规则 + 当前输入上下文摘要
· 不把全部 tools、完整 system prompt、长历史给分类器
· 分类器模型可以使用更便宜的模型
```

关键原则：

- **不把全部 tools 和长 system prompt 塞给分类器**——分类器的 prompt 应精简到足以判断意图即可
- **规则优先**——能通过关键字匹配的就不要走 LLM
- **低置信度降级**——如果三层都无法确定，默认走 general_chat 或 safe 模式

### 7. 与 Skill / Tool 的关系

在目标架构中，Router、Skill、Tool 三者各自承担不同角色：

```
用户输入
    │
    ▼
┌─────────────────────────────────┐
│  SimulationIntentRouter         │  前置分析，不执行任务
│  · 识别意图                      │
│  · 决定加载哪些 Skill             │
│  · 决定暴露哪些 Tool group        │
│  · 判定是否需要追问               │
└────────┬────────────────────────┘
         │ 输出 intent + skill list + tool group list
         ▼
┌─────────────────────────────────┐
│  Runtime (Agent 循环)           │  编排执行
│  · 加载选定的 Skill 到 context   │
│  · 暴露选定的 Tool group 给 LLM   │
│  · 如有追问先暂停等待用户回复      │
└────────┬────────────────────────┘
         │
         ▼  LLM 开始 tool calling
┌─────────────────────────────────┐
│  Skill 指导「怎么做」             │  行为流程
│  · 流程步骤、约束条件、最佳实践    │
│  · 作为 system prompt 的一部分    │
└─────────────────────────────────┘
┌─────────────────────────────────┐
│  Tool 执行具体动作               │  操作入口
│  · run_wrf, generate_namelist 等 │
│  · 由 Capability 提供实现        │
└─────────────────────────────────┘
```

关系总结：

| 组件 | 定位 | 执行阶段 | 对 LLM 可见 | 职责 |
|------|------|---------|------------|------|
| **Router** | 内部 Capability | 每轮 user message 后、tool calling 前 | 否（不暴露为 tool） | 分析意图、决定配置 |
| **Skill** | 行为指令 | tool calling 期间 | 是（注入 system prompt） | 指导 LLM 如何完成任务 |
| **Tool** | 执行入口 | tool calling 期间 | 是（作为 tool schema） | 执行具体操作 |

### 8. 建议目录结构

```
app/capabilities/task_routing/
├── __init__.py                  # 统一导出
├── router.py                    # 主入口 SimulationIntentRouter 类
├── models.py                    # IntentResult, IntentType 等数据模型
├── rule_matcher.py              # 第 1 层：规则匹配（关键词/正则）
├── context_reader.py            # 第 2 层：上下文读取与补全
├── llm_classifier.py            # 第 3 层：LLM 分类器兜底
├── config/
│   ├── intent_rules.yaml        # 规则匹配的条件与阈值
│   ├── tool_groups.yaml         # Tool 分组定义（每组包含哪些 tool name）
│   └── skill_routes.yaml        # Intent → Skill 映射表
├── prompts/
│   └── classify_intent.md       # 第 3 层用的分类 prompt
└── schemas/
    └── intent_result.schema.json # 输出结果的 JSON Schema
```

各文件职责：

| 文件 | 职责 |
|------|------|
| `router.py` | `SimulationIntentRouter` 类，编排三层识别流程，组装输入、调用各层、返回 `IntentResult` |
| `models.py` | `IntentResult` dataclass、`IntentType` Enum、`StageType` Enum |
| `rule_matcher.py` | 读取 `intent_rules.yaml`，对 user_message 执行关键字/正则匹配，返回 `(intent, confidence)` |
| `context_reader.py` | 读取 `conversation_summary`、`active_case`、`current_stage` 等上下文信息，修正或补全意图判断 |
| `llm_classifier.py` | 第 3 层兜底：用小 prompt 调用 LLM 进行分类，返回 `IntentResult` |
| `config/intent_rules.yaml` | 规则配置，如 `wrf_simulation: keywords: ["WRF", "wrf", "模拟"]` |
| `config/tool_groups.yaml` | Tool 分组配置，如 `wrf_group: [run_wrf, check_wrf_job, ...]` |
| `config/skill_routes.yaml` | Intent → Skill 映射，如 `wrf_simulation → simulation-planning, wrf-workflow` |
| `prompts/classify_intent.md` | 传给 LLM 分类器的精简 prompt，只包含 intent 列表和分类规则 |
| `schemas/intent_result.schema.json` | `IntentResult` 的 JSON Schema，用于校验输出 |

### 9. 暂不实现内容

本阶段仅记录设计，**不修改当前运行逻辑**：

- ❌ 不创建 `app/capabilities/task_routing/` 目录和文件
- ❌ 不修改 `agent/runtime.py`——不接入 Router 调用点
- ❌ 不修改 `agent/planning/planner.py`——不改变规划流程
- ❌ 不修改任何 `agent/tools/*.py`——不改变 tools 暴露方式
- ❌ 不修改 `config/system_prompt.md`——不改变当前 system prompt
- ❌ 不实现 Tool 分组和按意图暴露的逻辑
- ❌ 不实现 Skill 按需加载的机制
- ✅ 只作为架构设计文档存在，供后续阶段参考实现
