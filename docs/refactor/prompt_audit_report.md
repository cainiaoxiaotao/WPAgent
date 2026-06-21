# LLM Context 审计报告

> 审计范围：`code/V4/` 下所有可能进入 LLM 上下文的提示词、描述、指令和运行时拼接内容。
> 审计目标：盘点"什么内容、从哪里、以什么方式、以什么频率"进入 LLM。
> 约束：本报告只做结构性分析和建议，不提出具体代码修改。

---

## 1. 当前提示词分布文件

### 1.1 System Prompt（主提示词）

| # | 文件 | 规模 | 加载方式 |
|---|------|------|---------|
| 1 | `config/system_prompt.md` | ~1080 行 / ~15K tokens | `main.py:_load_system_prompt()` → `Template.safe_substitute()` → 作为 system message |
| 2 | `main.py:L44-46` | ~5 行（回退 prompt） | 仅当 system_prompt.md 不存在时使用 |
| 3 | `agent/runtime.py:L814-818` | ~5 行（QA 模式附加） | QA 模式时追加到 system prompt 末尾 |

### 1.2 Tool Description（工具描述）

| # | 文件 | 工具数 | 描述风格 | 发送方式 |
|---|------|--------|---------|---------|
| 1 | `agent/tools/wrf_tools.py` | 16 | 函数 docstring，部分含长文（如 `generate_namelist` ~50 行） | `@tool` → `Function.to_dict()` → 作为 tool schema 的 `function.description` |
| 2 | `agent/tools/palm_tools.py` | 20 | 同上 | 同上 |
| 3 | `agent/tools/knowledge_tools.py` | 7 | 中等长度 | 同上 |
| 4 | `agent/tools/validation_tools.py` | 1 | 较长（L1/L2/L3 参数说明） | 同上 |
| 5 | `agent/tools/execution_tools.py` | 1 | 中等 | 同上 |
| 6 | `agent/tools/qloop_tools.py` | 2 | 中等 | 同上 |
| 7 | `agent/tools/web_tools.py` | 3 | 中等 | 同上 |
| 8 | `agent/tools/debug_tools.py` | 3 | 中等 | 同上 |
| 9 | `agent/tools/data_source_tools.py` | 4 | 中等 | 同上 |
| 10 | `agent/tools/data_tools.py` | 2 | 短 | 同上 |
| 11 | `agent/tools/download_tools.py` | 3 | 中等 | 同上 |
| 12 | `agent/tools/radar_tools.py` | 2 | 中等 | 同上 |
| 13 | `agent/tools/obsgrid_tools.py` | 1 | 中等 | 同上 |
| 14 | `agent/tools/evolution_tools.py` | 4 | 短 | 同上 |
| 15 | `agent/tools/diagnose_palm_log.py` | 1 | 中等 + ~70 行崩溃签名表 | 同上 |
| 16 | `agent/planning/planner.py` | 1 | 中等（`decompose_task` schema） | 同上 |
| 17 | `agent/planning/tracker.py` | 2 | 中等 | 同上 |
| 18 | `agent/planning/reflector.py` | 1 | 中等 | 同上 |

> **合计：74 个工具描述**，全部进入 tool schema 的 `function.description` 字段。

### 1.3 Tool Schema（参数 JSON Schema）

全部 74 个工具的 `parameters`（JSON Schema 格式），定义位置同 1.2 的每个文件，发送方式同 1.2。

### 1.4 运行时注入提示词（代码内常量/拼接）

| # | 位置 | 内容 | 触发条件 |
|---|------|------|---------|
| 1 | `agent/runtime.py:L648-652` | Plan 进度 + 下一步建议 | **每次 tool calling 轮次后** |
| 2 | `agent/runtime.py:L343-374` | 上下文摘要（计划/错误/知识/缓存） | **每次 `run()` 后** |
| 3 | `agent/runtime.py:L591-597` | `_error_analysis` 字段注入工具结果 | 工具调用失败时 |
| 4 | `agent/runtime.py:L599-605` | `_llm_summary` 字段注入工具结果 | 工具返回大结果时 |
| 5 | `agent/runtime.py:L455-457` | 文本工具调用纠正 prompt | 工具返回对象类型不匹配时 |
| 6 | `agent/context/compressor.py:L134-188` | `build_context_summary()` 组装的结构化摘要 | 每次 `run()` 后 |

### 1.5 Skill Instructions

| # | 文件 | 规模 | 加载方式 |
|---|------|------|---------|
| 1 | `.claude/skills/ssh-skill/SKILL.md` | ~475 行（含 frontmatter） | 由 Claude Code 自身加载，**不进入 WPAgent LLM** |

> 注：SKILL.md 被 Claude Code（CLI 工具）读取，而非 WPAgent 内部的 LLM agent。WPAgent 的 LLM 通过 `ssh_execute` 工具操作远程服务器。

### 1.6 前端 / API 层消息模板

| # | 文件 | 内容 | 发送方式 |
|---|------|------|---------|
| 1 | `agent/server.py` | FastAPI server，接收用户消息 → 封装为 `Message(role="user")` | 通过 API 通道进入 runtime |

### 1.7 知识库（按需读取）

| # | 目录 | 文件数 | 读取方式 |
|---|------|--------|---------|
| 1 | `knowledge/physics/` | 4 | `query_knowledge` tool → 读取 .md 全文返回 |
| 2 | `knowledge/namelist/` | 3 | 同上 |
| 3 | `knowledge/troubleshooting/` | 1 | 同上 |
| 4 | `knowledge/palm/` | 3 | 同上 |
| 5 | `knowledge/constraints/` | 5 | 同上 |
| 6 | `knowledge/data/` | 1 | 同上 |
| 7 | `knowledge/experience/` | 5+ | 同上 |

### 1.8 绘图提示词库

| # | 文件 | 内容 | 读取方式 |
|---|------|------|---------|
| 1 | `agent/tools/plot_prompts.py` | `PLOT_CATALOG` ~40 条图的提示词 | `generate_plots` tool 内部读取，返回给 LLM |

### 1.9 Tool Output Summarizer（工具输出摘要）

| # | 文件 | 规模 | 作用 |
|---|------|------|------|
| 1 | `app/functions/tool_output_summarizer.py` | 557 行，~25 个 summarizer | 工具大结果 → `< 500 char` 摘要，注入 `_llm_summary` 字段 |

### 1.10 Error Analyzer（错误分析器）

| # | 文件 | 内容 | 作用 |
|---|------|------|------|
| 1 | `app/functions/error_analyzer.py` | 11 种错误签名 + 诊断规则 | 工具失败时 → 生成 `_error_analysis` 字段注入 |

---

## 2. 每次对话都会进入 LLM 的内容

### 2.1 固定注入（每轮必送）

| 内容 | 所在文件 | 规模估计 | 注入方式 |
|------|---------|---------|---------|
| **System Prompt** | `config/system_prompt.md` | ~15K tokens | system message（OpenAI: `{"role":"system"}`, Anthropic: `kwargs["system"]`） |
| **所有 74 个 Tool Schema** | 16 个工具文件 | ~20-30K tokens（含 function.name + description + parameters） | provider 层的 tool 参数（OpenAI: `tools=[...]`, Anthropic: `tools=[...]`） |
| **累积消息历史** | runtime 循环 | 持续增长（每轮+1~3 条消息） | messages array 传递 |

### 2.2 轮次注入（每轮 tool calling 后）

| 内容 | 来源 | 规模估计 | 注入方式 |
|------|------|---------|---------|
| **Plan 进度提示** | `tracker.py:build_next_step_hint()` | ~200-500 tokens | 作为 user message 注入 |
| **工具执行结果（原始）** | 工具返回值 | 不定 | 以 tool result 形式追加 |
| **工具结果摘要（`_llm_summary`）** | `tool_output_summarizer.py` | ~500 char/条 | 注入工具结果字段 |
| **错误分析（`_error_analysis`）** | `error_analyzer.py` | ~300 char/条 | 注入失败工具结果字段 |

### 2.3 阶段注入（每次 `run()` 后）

| 内容 | 来源 | 规模估计 | 注入方式 |
|------|------|---------|---------|
| **上下文摘要** | `compressor.py:build_context_summary()` | ~500-1000 tokens | 作为 system 或 user message 注入 |

---

## 3. 按需进入 LLM 的内容

| 内容 | 来源 | 触发条件 | 规模估计 |
|------|------|---------|---------|
| **知识库全文** | `knowledge/*.md` | LLM 调用 `query_knowledge` | 每篇 ~200-2000 tokens |
| **知识库上下文片段** | `knowledge/*.md` | LLM 调用 `search_knowledge` | 每篇 ~100-500 tokens |
| **绘图提示词** | `plot_prompts.py:PLOT_CATALOG` | LLM 调用 `generate_plots` | 全部 ~3-5K tokens |
| **PALM 崩溃签名表** | `diagnose_palm_log.py:PALM_SIGNATURES` | LLM 调用 `diagnose_palm_log` | ~70 行 |
| **网络搜索结果** | 外部 API | LLM 调用 `web_search` | 不定 |
| **网页抓取内容** | 外部 URL | LLM 调用 `fetch_webpage` / `browser_read_page` | 不定 |
| **Q-Loop 诊断结果** | `qloop_tools.py:diagnose_failure` | 质量门失败时 | ~500-1000 tokens |
| **经验文件** | `knowledge/experience/*.md` | compressor 匹配到相关关键词 | ~500 token/篇 |
| **进化候选/技能列表** | `evolution/` | LLM 调用 `list_evolution_candidates` / `list_skills` / `match_skills` | 不定 |
| **雷达数据** | 外部 CSV 文件 | LLM 调用 `convert_radar_to_obs` / `register_radar_source` | 不定 |
| **数据源信息** | `data_source_tools.py` | LLM 调用 `list_sources` / `inspect_source` | 不定 |
| **SSH 命令输出** | 远程服务器 | LLM 调用 `ssh_execute` | 不定 |
| **WRF/PALM 运行日志** | 远程服务器 | LLM 调用 `diagnose_rsl_log` / `diagnose_palm_log` | 不定 |
| **ScienceGate 知识** | `app/knowledge_ingestion/` | LLM 调用 `user_add_knowledge` / `list_user_knowledge` | 不定 |

---

## 4. 潜在 Token 浪费

### 4.1 高浪费（每次对话必产生）

| # | 浪费来源 | 原因 | 影响 |
|---|---------|------|------|
| 1 | **system_prompt.md 中完整的工作流模板** | `planner.py` 已有 10 种 plan 模板，system_prompt.md 中又包含重复的 WRF/PALM 工作流程序列说明。LLM 同时从 system prompt 和 planner 获得类似指令 | ~2-4K tokens 重复 |
| 2 | **system_prompt.md 中工具使用说明** | 每个工具已有 `function.description`，但 system_prompt.md 又花篇幅描述"遇到 X 情况用 Y 工具"。LLM 两种方式都会读 | ~1-2K tokens 冗余 |
| 3 | **全部 74 个工具每轮都送** | LLM 每轮看到的 tools 列表包含全部工具，包括当前不相关的类别（例如做 WRF 时仍看到 PALM 的 20 个工具） | ~3-5K tokens 可优化 |
| 4 | **累积消息历史无截断** | 长对话中早期轮次的历史消息持续占用上下文窗口，但 LLM 越来越少参考它们 | 随轮次线性增长 |

### 4.2 中浪费（按需但可优化）

| # | 浪费来源 | 原因 | 影响 |
|---|---------|------|------|
| 5 | **`query_knowledge` 返回全文** | 当前实现读取 .md 文件的全部内容作为 JSON 字符串返回，LLM 需要自己过滤相关段落 | 每篇 ~200-2000 tokens |
| 6 | **`PLOT_CATALOG` 全部返回** | `generate_plots` 的 info 模式一次性返回全部 ~40 种图的信息、required_vars、prompt 文本 | ~3-5K tokens/次 |
| 7 | **`diagnose_rsl_log` 返回完整日志** | WRF 崩溃日志可能很长，LLM 需要从大量无关行中找到问题 | 不定 |
| 8 | **tool 描述过长** | 部分工具的 docstring 包含了完整的参数说明，但 JSON Schema 的 `description` 字段已在 schema 层面提供，二者有重叠 | ~500-1000 tokens/工具 |

### 4.3 低浪费（可接受）

| # | 来源 | 说明 |
|---|------|------|
| 9 | Plan 进度提示每轮重复 | 每次 tool calling 后注入的 plan 进度提示包含已完成步骤列表，在多轮执行后越来越长。但这是必要的上下文 |
| 10 | 上下文摘要每轮重复 | `compressor.build_context_summary()` 每次构建完整的计划摘要+错误+知识，有重复但提供了关键信号 |
| 11 | tool schema 的 JSON Schema 部分 | 必要的参数定义，但参数名和 docstring 存在字段名重复描述 |

---

## 5. 适合迁移为 Skill 的内容

Skill 的定位：**可复用的行为指令**，描述"怎么用工具完成一个任务流程"。适合 Skill 的是**过程性知识**（procedural knowledge）。

### 5.1 高优先级

| # | 内容 | 当前位置 | 理由 |
|---|------|---------|------|
| 1 | **Q-Loop 质量闭环流程** | `config/system_prompt.md` 中 Q-Loop 说明段 | 描述了完整的三层诊断流程（规则→知识→LLM），是独立的过程性知识，只在失败时相关 |
| 2 | **WRF 标准运行流程** | `config/system_prompt.md` 中的 WRF 工作流模板 | 包含 step-by-step 的 WRF 模拟流程，但 `planner.py` 已有 plan 模板做同样的事 |
| 3 | **PALM / PALMPY / WRF4PALM 运行流程** | `config/system_prompt.md` 中的 PALM 工作流模板 | 同上，PALM 相关流程在非 PALM 任务中完全不需要 |
| 4 | **ERA5 数据下载流程** | `config/system_prompt.md` 中的 ERA5 下载说明 | 独立的数据获取流程，不需要每次都进 LLM 上下文 |
| 5 | **雷达数据处理流程（Channel A/B）** | `config/system_prompt.md` 中的雷达说明 | 仅在用户关注雷达数据时相关 |
| 6 | **联网搜索使用规则** | `config/system_prompt.md` 中的 web search 规则 | 描述了"什么时候搜索"、"搜索后怎么验证"等过程性知识 |

### 5.2 中优先级

| # | 内容 | 当前位置 | 理由 |
|---|------|---------|------|
| 7 | **沟通规范与回复格式** | `config/system_prompt.md` 中的沟通规范 | 定义了 LLM 回复的风格和格式，是独立的"表达方式"指令 |
| 8 | **验证流程（L1/L2/L3）** | `config/system_prompt.md` 中验证相关部分 | 描述了多层级验证过程，但 `validate_output` 工具已有完整的 schema 和 description |
| 9 | **LLM 思维框架** | `config/system_prompt.md` 中的思考框架 | 定义"分析→决策→执行→验证"的通用思考模式，适用于所有任务 |

---

## 6. 适合迁移为 Knowledge 的内容

Knowledge 的定位：**事实性参考信息**，描述"什么参数可用"、"什么配置合法"。适合 Knowledge 的是**声明性知识**（declarative knowledge）。

### 6.1 高优先级

| # | 内容 | 当前位置 | 理由 |
|---|------|---------|------|
| 1 | **常见陷阱列表（9 项）** | `config/system_prompt.md` 中的 "Common Pitfalls" | 纯事实性列表，属于"什么不要做"的参考知识 |
| 2 | **物理方案说明** | `config/system_prompt.md` 中分散的物理方案描述 | `knowledge/physics/` 已有这些内容，system_prompt.md 中又重复提及 |
| 3 | **WRF/PALM 参数参考** | `config/system_prompt.md` 中分散的参数说明 | `knowledge/namelist/` 已有参考，system_prompt.md 中又概述 |
| 4 | **嵌套约束规则** | `config/system_prompt.md` 中嵌套域说明 | `knowledge/constraints/nesting.md` 已存在，system_prompt.md 描述冗余 |
| 5 | **io_form 约束** | `config/system_prompt.md` 中 io_form 说明 | `knowledge/namelist/io_form.md` 已存在 |
| 6 | **常见错误诊断** | `config/system_prompt.md` 中 troubleshooting 部分 | `knowledge/troubleshooting/common_issues.md` 已存在 |

### 6.2 已经在 Knowledge 中的内容（→ 考虑从 system_prompt.md 中移除）

| # | 内容 | knowledge 位置 | system_prompt 位置 |
|---|------|---------------|-------------------|
| 1 | 物理方案参考 | `knowledge/physics/*` | 分散在各处 |
| 2 | namelist 参数 | `knowledge/namelist/*` | 分散在各处 |
| 3 | 嵌套约束 | `knowledge/constraints/nesting.md` | 雷达 Channel A 等部分 |
| 4 | io_form 约束 | `knowledge/namelist/io_form.md` | 分散 |
| 5 | 常见问题 | `knowledge/troubleshooting/common_issues.md` | 分散 |

---

## 7. 应保留为 Tool Schema / Tool Description 的内容

Tool Schema 的定位：**定义 LLM 可以调用的操作**。应该保留的是"做什么+参数是什么"。

### 7.1 明确保留（执行入口）

以下工具的 schema 和 description 应保持在 `@tool` 中，不迁移：

| 类别 | 工具 | 保留理由 |
|------|------|---------|
| **WRF 执行** | `run_wrf`、`check_wrf_job`、`download_trial` | 核心模拟执行入口 |
| **PALM 执行** | `run_palmpy`、`run_wrf4palm`、`run_palm`、`check_palm_job` | 核心模拟执行入口 |
| **参数生成** | `generate_namelist`、`generate_palmpy_config`、`generate_wrf4palm_config`、`generate_palm_namelist` | 参数文件生成入口 |
| **验证** | `validate_output`、`validate_wrf`、`validate_palm_output`、`validate_palm_era5` | 验证入口 |
| **质量门** | `check_guard`、`check_requirement` | 需求验证入口 |
| **Q-Loop** | `diagnose_failure`、`get_qloop_status` | 诊断入口 |
| **规划** | `decompose_task`、`update_step_status`、`get_plan_status`、`reflect_on_completion` | 任务规划入口 |
| **执行** | `execute_python` | 代码执行入口 |
| **数据获取** | `fetch_data`、`download_wrf_input`、`check_data_source` | 数据入口 |
| **远程/文件** | `read_file`、`ssh_execute`、`edit_source_file` | 系统操作入口 |
| **网络** | `web_search`、`fetch_webpage`、`browser_read_page` | 外部信息入口 |
| **知识** | `query_knowledge`、`search_knowledge`、`write_experience` | 知识访问入口 |

### 7.2 可简化 description（缩短 token）

以下工具的 docstring 包含过长说明，可精简（只保留"做什么"，减少"怎么做"的描述）：

| 工具 | 当前问题 | 建议 |
|------|---------|------|
| `generate_namelist` | docstring ~50 行，包含 io_form 修正规则等详细逻辑说明。这些逻辑在代码中已有体现 | 保留功能概要，详情的"规则"应该进 knowledge 或代码注释 |
| `validate_output` | docstring 包含 L1/L2/L3 的完整分层描述 | tool description 只需要"做什么验证"，验证规则详情进 knowledge |
| `diagnose_palm_log` | docstring 包含 PALM_SIGNATURES 描述 | 签名详情进 knowledge，tool description 只保留功能概要 |
| `generate_plots` | docstring 描述三种模式细节 | 保留模式概要，模式详情进 knowledge |
| `diagnose_failure` | docstring 描述三层诊断流程 | 保留概要，流程详情进 skill |

### 7.3 工具描述中应删除的内容类型

- **参数默认值**（已进入 JSON Schema 的 `default` 字段）
- **约束规则**（应该进 Knowledge，LLM 不需要在 tool description 中看到规则原文）
- **底层实现细节**（如"此函数调用 X 模块的 Y 方法"）
- **重复的安全警告**（如果 system_prompt 或 skill 已有）

---

## 8. 结构性建议（仅观察，不涉具体代码）

### 8.1 分层建议

当前 `config/system_prompt.md`（~15K tokens）承担了过多角色，可以将其内容分层：

```
system_prompt.md 当前角色（应当只保留）：
├── 角色定位 + 核心原则（保持）
├── 思维框架（保持精简）
├── 工具使用指南（→ 转移到 tool description / skill）
├── 工作流模板（→ 转移到 skill / planner）
├── Q-Loop 说明（→ 转移到 skill）
├── 联网搜索规则（→ 转移到 skill）
├── 常见陷阱（→ 转移到 knowledge）
├── Few-Shot 示例（→ 可精简）
├── 沟通规范（→ 转移到 skill）
├── 环境配置说明（→ 转移到 knowledge / skill）
├── 雷达/ERA5 说明（→ 转移到 knowledge / skill）
```

### 8.2 工具分组建议

74 个工具在当前架构下每轮全部暴露给 LLM。根据任务类型对工具分组可以大幅减少每轮 tool schema token 消耗：

```
WRF 模式（排除 PALM 工具）→ tools 列表从 74 减至 ~40
PALM 模式（排除 WRF 工具）→ tools 列表从 74 减至 ~40
调试模式（只看 debug/文件/SSH 工具）→ tools 列表 ~10
知识管理模式（只看 knowledge 工具）→ tools 列表 ~10
```

### 8.3 上下文窗口管理建议

当前没有显式的消息历史截断机制。长对话中：

- 早期轮次的上下文摘要（compressor 注入）和 plan 进度提示重复递增
- 可以考虑：保留最近 N 轮完整消息 + 早期轮次的压缩摘要
- 工具结果摘要（`_llm_summary`）机制方向正确，目前已覆盖 ~25 个工具

### 8.4 System Prompt 体积优化方向

- **系统 prompt 应定位为"不变的上下文"**：角色定位、核心原则、安全边界
- **变动的"指令"应通过 tool result 注入**：如 `tool_output_summarizer` 和 `error_analyzer` 的做法
- **过程性知识通过 Skill 按需注入**
- **声明性知识通过 Knowledge 按需读取**

### 8.5 Skill 系统的集成点

evolution 系统已定义了 Skill 注册、匹配、评测流程。当 Skill 系统成熟后，可以在 `runtime.py` 的上下文组装阶段增加 Skill 匹配步骤：

```
当前：system_prompt + tool schema + plan hint + context summary → LLM
未来：system_prompt(精简) + tool schema(按任务分组) + Skill(按需匹配) + Knowledge(按需) → LLM
```

### 8.6 关键比例

| 指标 | 当前值 | 说明 |
|------|-------|------|
| 每轮固定 token | ~35-50K | system_prompt(~15K) + tool schema(~20-30K) + 历史 |
| 其中可剥离内容 | ~15-25K | 可迁移到 skill/knowledge 的 process + declare 内容 |
| 可保留核心 token | ~10-15K | 角色定位 + 核心原则 + 精简工具 schema |
| 最优化后每轮 | ~20-30K | 核心提示 + 按任务分组工具 + 累积历史（含截断） |

### 8.7 建议优先级

```
第一优先（高收益、低风险）：
  1. 工具按 WRF/PALM 分组，运行时只暴露任务相关组
  2. query_knowledge 返回摘要而非全文
  3. system_prompt 中的"常见陷阱"等事实性内容移入 knowledge

第二优先（中等收益、中等风险）：
  4. system_prompt 中的工作流模板移入 skill（planner 已有模板）
  5. system_prompt 中的 ERA5/雷达等专门流程移入 skill
  6. 过长 tool description（generate_namelist 等）精简

第三优先（远期）：
  7. 消息历史自适应截断（保留近 N 轮 + 早期压缩摘要）
  8. Skill 系统集成 runtime 上下文组装
  9. system_prompt 精简到核心角色定位 + 原则
```

---

*报告生成日期：2026-06-18*
*审计范围：code/V4/config/, code/V4/agent/, code/V4/app/, code/V4/.claude/skills/*