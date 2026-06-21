# Prompt 资源盘点

扫描范围：`code/V4/` 中与 prompt、system prompt、tool description、skill instruction 相关的所有文件。

---

## 一、System Prompt（主提示词）

| # | 文件路径 | 主要用途 | 是否含长提示词 | 是否运行时送入 LLM |
|---|---------|---------|--------------|------------------|
| 1 | `config/system_prompt.md` | **核心 System Prompt**：角色定位、思维框架、决策树、工作流程模板、工具使用指南、Q-Loop 说明、联网搜索规则、常见陷阱、Few-Shot 示例、沟通规范、受控进化机制、环境配置、雷达/ERA5 说明。约 1080 行 | **是**（~15K tokens） | **是**——作为 system message 注入每次对话 |

文件位置：`main.py:28-71` 中的 `_load_system_prompt()` 读取此文件，使用 `Template.safe_substitute()` 渲染 `$data_type`、`$wrf_home` 等环境变量。

---

## 二、Tool Description（工具描述）

每个 `@tool(name=...)` 装饰的函数 docstring 同时充当 tool description，通过 Agno 的 `Function.to_dict()` 转换为 OpenAI tool schema 的 `function.description`。总计约 74 个工具。

| 文件 | 工具数 | 是否含长提示词 | 是否运行时送入 LLM |
|------|--------|--------------|------------------|
| `agent/tools/wrf_tools.py` | 16 | 个别较长（如 `generate_namelist` ~50 行 docstring） | **是**——作为 tool schema 的 function.description 送入 |
| `agent/tools/palm_tools.py` | 20 | 个别较长 | **是**——同上 |
| `agent/tools/knowledge_tools.py` | 7 | 中等长度 | **是**——同上 |
| `agent/tools/data_tools.py` | 2 | 短 | **是**——同上 |
| `agent/tools/debug_tools.py` | 3 | 中等长度 | **是**——同上 |
| `agent/tools/validation_tools.py` | 1 | 较长（多层参数说明） | **是**——同上 |
| `agent/tools/execution_tools.py` | 1 | 中等长度 | **是**——同上 |
| `agent/tools/data_source_tools.py` | 4 | 中等长度 | **是**——同上 |
| `agent/tools/radar_tools.py` | 2 | 中等长度 | **是**——同上 |
| `agent/tools/obsgrid_tools.py` | 1 | 中等长度 | **是**——同上 |
| `agent/tools/download_tools.py` | 3 | 中等长度 | **是**——同上 |
| `agent/tools/qloop_tools.py` | 2 | 中等长度 | **是**——同上 |
| `agent/tools/evolution_tools.py` | 4 | 短 | **是**——同上 |
| `agent/tools/web_tools.py` | 3 | 中等长度 | **是**——同上 |
| `agent/tools/diagnose_palm_log.py` | 1 | 中等长度（含 PALM 崩溃签名表 ~70 行） | **是**——同上 |

---

## 三、Tool Schema（参数定义）

每个 tool 的 schema 定义文件中的 `*_SCHEMA` 常量：

| # | 文件 | Schema 常量名 | 说明 |
|---|------|-------------|------|
| 1 | `agent/tools/wrf_tools.py` | `WRF_RUN_SCHEMA`、`GENERATE_NAMELIST_SCHEMA`、`VALIDATE_NAMELIST_CONFIG_SCHEMA` 等 | 由 LLM 读取，指导参数填充 |
| 2 | `agent/tools/palm_tools.py` | `GENERATE_PALMPY_SCHEMA`、`GENERATE_WRF4PALM_SCHEMA`、`RUN_PALM_SCHEMA` 等 | 同上 |
| 3 | `agent/tools/knowledge_tools.py` | `QUERY_KNOWLEDGE_SCHEMA`、`SEARCH_KNOWLEDGE_SCHEMA`、`WRITE_EXPERIENCE_SCHEMA` 等 | 同上 |
| 4 | `agent/tools/data_tools.py` | `CHECK_DATA_SOURCE_SCHEMA`、`UPLOAD_DATA_SCHEMA` | 同上 |
| 5 | `agent/tools/debug_tools.py` | `READ_FILE_SCHEMA`、`SSH_EXECUTE_SCHEMA` | 同上 |
| 6 | `agent/tools/validation_tools.py` | `VALIDATE_OUTPUT_SCHEMA` | 同上 |
| 7 | `agent/tools/execution_tools.py` | `EXECUTE_PYTHON_SCHEMA` | 同上 |
| 8 | `agent/tools/data_source_tools.py` | `LIST_SOURCES_SCHEMA`、`INSPECT_SOURCE_SCHEMA` 等 | 同上 |
| 9 | `agent/tools/radar_tools.py` | `REGISTER_RADAR_SCHEMA`、`CONVERT_RADAR_TO_OBS_SCHEMA` | 同上 |
| 10 | `agent/tools/obsgrid_tools.py` | `PREPARE_RADAR_OBSGRID_SCHEMA` | 同上 |
| 11 | `agent/tools/download_tools.py` | `DOWNLOAD_WRF_INPUT_SCHEMA` 等 | 同上 |
| 12 | `agent/tools/qloop_tools.py` | `DIAGNOSE_FAILURE_SCHEMA`、`GET_QLOOP_STATUS_SCHEMA` | 同上 |
| 13 | `agent/tools/web_tools.py` | `WEB_SEARCH_SCHEMA`、`FETCH_WEBPAGE_SCHEMA`、`BROWSER_READ_SCHEMA` | 同上 |
| 14 | `agent/tools/diagnose_palm_log.py` | `DIAGNOSE_PALM_LOG_SCHEMA` | 同上，含崩溃签名表 |
| 15 | `agent/planning/planner.py` | `DECOMPOSE_TASK_SCHEMA` | 同上 |
| 16 | `agent/planning/tracker.py` | `UPDATE_STEP_STATUS_SCHEMA`、`GET_PLAN_STATUS_SCHEMA` | 同上 |
| 17 | `agent/planning/reflector.py` | `REFLECT_SCHEMA` | 同上 |

注：`plot_prompts.py` 中的 `PLOT_CATALOG` 不直接送入 LLM，而是在 `generate_plots` 工具内部按需读取。

---

## 四、Plot Prompts（绘图提示词库）

| # | 文件路径 | 主要用途 | 是否含长提示词 | 是否运行时送入 LLM |
|---|---------|---------|--------------|------------------|
| 1 | `agent/tools/plot_prompts.py` | 包含 `PLOT_CATALOG` 字典（每张图的元数据：id、name、category、required_vars 等）和对应的提示词字典。约 400 行 | **是**（每张图的提示词为自然语言段落） | **否**——由 `generate_plots` 工具按需读取并返回给 LLM |

---

## 五、Knowledge Base（知识库）

| # | 文件路径 | 主要用途 | 是否含长提示词 | 是否运行时送入 LLM |
|---|---------|---------|--------------|------------------|
| 1 | `knowledge/physics/bl_pbl_physics.md` | 边界层物理方案说明 | 中等 | **否**——由 `query_knowledge` 工具按需读取 |
| 2 | `knowledge/physics/mp_physics.md` | 微物理方案说明 | 中等 | 同上 |
| 3 | `knowledge/physics/sf_surface_physics.md` | 陆面物理方案说明 | 中等 | 同上 |
| 4 | `knowledge/physics/scheme_combinations.md` | 物理方案推荐配对表 | 中等 | 同上 |
| 5 | `knowledge/namelist/io_form.md` | io_form 参数说明 | 较短 | 同上 |
| 6 | `knowledge/namelist/physics_params.md` | 物理参数参考 | 中等 | 同上 |
| 7 | `knowledge/namelist/domains.md` | 嵌套域配置参考 | 中等 | 同上 |
| 8 | `knowledge/troubleshooting/common_issues.md` | 常见 WRF 错误诊断 | 中等 | 同上 |
| 9 | `knowledge/palm/land_surface.md` | PALM 陆面参数 | 中等 | 同上 |
| 10 | `knowledge/palm/radiation_microphysics.md` | PALM 辐射与微物理 | 中等 | 同上 |
| 11 | `knowledge/palm/grid_and_runtime.md` | PALM 网格与运行参数 | 中等 | 同上 |
| 12 | `knowledge/constraints/nesting.md` | 嵌套约束规则 | 中等 | 同上 |
| 13 | `knowledge/constraints/phys_pairs.md` | 物理方案配对约束 | 中等 | 同上 |
| 14 | `knowledge/constraints/stability.md` | 稳定性条件（CFL） | 中等 | 同上 |
| 15 | `knowledge/constraints/io.md` | IO 格式约束 | 中等 | 同上 |
| 16 | `knowledge/data/vtable_mapping.md` | VTable 映射说明 | 较短 | 同上 |
| 17 | `knowledge/experience/*.md` | 历史运行经验记录（5 个文件） | 不等 | 同上 |
| 18 | `knowledge/constraints/README.md` | 约束目录索引 | 短 | 同上 |

注：知识库文件总数约 22+ 个，组织在 `knowledge/` 下的 6 个子目录中。

---

## 六、Skill Instructions

| # | 文件路径 | 主要用途 | 是否含长提示词 | 是否运行时送入 LLM |
|---|---------|---------|--------------|------------------|
| 1 | `.claude/skills/ssh-skill/SKILL.md` | SSH 操作技能：守护进程、连接复用、SFTP、隧道等。~50 行 frontmatter + 详细文档 | **是** | **是**——被加载后作为 system message 注入 |
| 2 | `.claude/skills/ssh-skill/README.md` | 中文 README | 中等 | 否 |
| 3 | `.claude/skills/ssh-skill/README_EN.md` | 英文 README | 中等 | 否 |

---

## 七、运行时 Prompt 注入（代码内常量）

| # | 文件路径 | 主要用途 | 是否含长提示词 | 是否运行时送入 LLM |
|---|---------|---------|--------------|------------------|
| 1 | `main.py:44-46` | 内置默认 System Prompt（回退方案，文件不存在时使用） | 短 | **是**——仅作为文件回退 |
| 2 | `runtime.py:79-81` | `_ALWAYS_ALLOWED_TOOLS` 注释中的工具分类 | 短 | **否**——仅作为代码注释 |
| 3 | `runtime.py:814-818` | QA 模式附加 prompt（"仅回答用户问题..."） | 短 | **是**——QA 模式下注入 |
| 4 | `runtime.py:455-457` | 文本工具调用纠正 prompt | 短 | **是**——仅重试时注入 |
| 5 | `runtime.py:650-652` | Plan 进度提示 prompt（"[系统进度]..."） | 短 | **是**——每轮工具调用后注入 |
| 6 | `runtime.py:763-771` | 上下文摘要 prompt（"[上下文摘要]..."） | 中等 | **是**——由 compressor 构建后注入 |

---

## 八、Agent 日志与输出（非 LLM）

| # | 文件路径 | 主要用途 |
|---|---------|---------|
| 1 | `agent/output_design.md` | 前端输出设计文档 |
| 2 | `agent/output.py` | 终端输出格式化（info/warn/error 等） |

---

## 九、前端相关

| # | 文件路径 | 主要用途 |
|---|---------|---------|
| 1 | `frontend/README.md` | 前端 README |
| 2 | `agent/server.py` | HTTP API 服务器模式 |

---

## 十、其他提示词来源

| # | 文件路径 | 主要用途 |
|---|---------|---------|
| 1 | `CLAUDE.md`（项目根目录） | Claude Code 操作指南（目录结构、使用方式、关键规则、文档同步规则）。对 Cliude Code 自身有效，**不被 WPAgent LLM 读取** |
| 2 | `memory/MEMORY.md` | 用户记忆文件 | **否**——仅供 Claude Code 参考 |
