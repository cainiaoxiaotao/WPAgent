# simulation-planning Skill 规划

## 当前定位

`simulation-planning` 是 `SimulationIntentRouter` 之后的第一个正式 Skill。

它负责把用户的自然语言模拟需求转换为结构化模拟任务，包括 case、缺失信息、执行计划、后续阶段入口和风险提示。

它不负责下载数据、生成 namelist、运行 WRF、运行 PALM 或诊断日志。

## 类型定义

```text
Skill：simulation-planning
Capability：simulation_planning
主要 Tools：case_control、plan_control、knowledge_control、simulation_status、artifact_control
运行位置：用户任务被识别为 WRF / PALM / WRF-PALM 相关任务之后
```

其中：

- `simulation-planning` Skill 负责指导 Agent 如何理解需求、追问信息、建立 case 和规划流程。
- `simulation_planning` Capability 负责结构化解析、case 构建、缺失信息检查、计划生成和可行性初筛。
- `case_control` 负责创建、读取、更新和绑定 case。
- `plan_control` 负责创建、更新和追踪阶段计划。
- `knowledge_control` 负责按需查询知识摘要。
- `simulation_status` 负责读取当前 case、job、artifact 和 stage 状态。
- `artifact_control` 负责登记与查询 case 相关产物。

## 上游与下游

上游：

```text
用户输入
  ↓
SimulationIntentRouter
  ↓
加载 simulation-planning Skill
```

下游：

```text
simulation-planning
  ↓
data-preparation
  ↓
wrf-namelist-generation
  ↓
wrf-execution
  ↓
wrf-output-validation
  ↓
palm-driver-generation
  ↓
palm-namelist-generation
  ↓
palm-execution
  ↓
palm-output-validation
```

## 目标

`simulation-planning` 的目标是：

```text
在进入数据准备和模式配置之前，建立一个结构化、可恢复、可追踪的模拟任务。
```

具体目标：

- 明确用户要做的是 WRF、PALM，还是 WRF 驱动 PALM。
- 抽取模拟区域、时间、目标、分辨率、数据来源和资源限制。
- 判断哪些信息已确定，哪些是系统推断，哪些仍然缺失。
- 创建或更新 case。
- 生成阶段计划。
- 判断是否需要向用户追问。
- 给后续 Skill 提供稳定输入。

## Project / Session / Case 边界

`simulation-planning` 是创建或更新 case 的入口阶段，因此必须明确以下 ID：

| ID | 职责 |
|---|---|
| `project_id` | 项目 / 工作空间隔离层。所有 case、artifact、run、diagnosis 都挂在 project 下。 |
| `session_id` | 当前对话会话，只用于追踪交互来源，不作为默认 artifact 路径。 |
| `case_id` | 一个模拟案例，由 `case_control` 创建和管理。 |

case 本地路径应遵循：

```text
data/projects/{project_id}/cases/{case_id}/
```

`session_id` 应写入 case manifest 或 trace：

```json
{
  "project_id": "project_chengdu",
  "case_id": "chengdu_heat_202407",
  "created_session_id": "session_20260621_abc123",
  "last_session_id": "session_20260621_abc123"
}
```

## Target 与 Simulation 范围

`simulation-planning` 必须从一开始区分用户目标和模式计算范围。

| 字段 | 含义 |
|---|---|
| `target_area A` | 用户真正关心的目标区域。 |
| `target_time B` | 用户真正关心的目标时间段。 |
| `simulation_domain C` | 后续 WRF/PALM 实际计算区域，默认可先为空，由配置阶段确定。 |
| `simulation_time D` | 后续 WRF/PALM 实际积分时间，默认可先为空，由配置阶段确定。 |

规则：

- A 和 B 是 case 的用户目标，不应被后续 retry 阶段缩小或替换。
- C 必须覆盖 A。
- D 必须覆盖 B。
- 如果后续诊断建议扩大 C 或扩展 D，必须保留 A/B 不变，并记录原因、资源影响和用户确认。

## 不负责的内容

`simulation-planning` 不负责：

- 下载 ERA5、GFS、DEM、landuse、building 或观测数据。
- 生成 WRF namelist。
- 生成 PALM namelist。
- 检查远程服务器。
- 提交 WRF / PALM 作业。
- 检查 wrfout 或 PALM 输出。
- 诊断 rsl 日志或 PALM 日志。
- 写入最终经验或发布 Skill。

这些内容应由后续 Skill 和 Capability 处理。

## 输入

`simulation_planning` Capability 的目标输入：

```json
{
  "user_message": "我想模拟成都 7 月高温，并进一步给 PALM 做输入",
  "intent": "wrf_to_palm_simulation",
  "conversation_summary": "",
  "active_case_id": null,
  "active_job_id": null,
  "current_stage": "planning",
  "available_artifacts": [],
  "last_tool_result": null
}
```

输入字段说明：

| 字段 | 含义 |
|---|---|
| `user_message` | 用户当前输入。 |
| `intent` | `SimulationIntentRouter` 已识别出的任务类型。 |
| `conversation_summary` | 对话摘要，用于理解“继续”“下一步”等短指令。 |
| `active_case_id` | 当前正在处理的 case。 |
| `active_job_id` | 当前正在运行或恢复的后台 job。 |
| `current_stage` | 当前任务阶段。 |
| `available_artifacts` | 当前 case 已有产物，例如数据文件、wrfout、namelist、PALM 输入。 |
| `last_tool_result` | 上一步 tool 的结构化结果。 |

## 输出

输出必须是结构化 JSON，不能只返回自然语言。

信息不足时：

```json
{
  "status": "needs_clarification",
  "case_id": "chengdu_heat_202407",
  "intent": "wrf_to_palm_simulation",
  "current_stage": "planning",
  "missing_required_fields": [
    "time_range",
    "target_area",
    "palm_simulation_domain"
  ],
  "questions": [
    "请确认模拟起止时间。",
    "请确认 PALM 目标区域是成都中心城区，还是某个具体街区。"
  ],
  "proposed_plan": [
    {
      "stage": "data_preparation",
      "skill": "data-preparation",
      "status": "blocked",
      "blocked_by": ["time_range"]
    },
    {
      "stage": "wrf_namelist_generation",
      "skill": "wrf-namelist-generation",
      "status": "pending"
    },
    {
      "stage": "wrf_execution",
      "skill": "wrf-execution",
      "status": "pending"
    },
    {
      "stage": "palm_driver_generation",
      "skill": "palm-driver-generation",
      "status": "pending",
      "backend_chain": {
        "static_driver_backend": "palmpy-workflow",
        "dynamic_driver_backend": "wrf4palm-workflow"
      }
    },
    {
      "stage": "palmpy_workflow",
      "skill": "palmpy-workflow",
      "status": "backend_pending",
      "parent_stage": "palm_driver_generation"
    },
    {
      "stage": "wrf4palm_workflow",
      "skill": "wrf4palm-workflow",
      "status": "backend_pending",
      "parent_stage": "palm_driver_generation"
    },
    {
      "stage": "palm_namelist_generation",
      "skill": "palm-namelist-generation",
      "status": "pending"
    }
  ]
}
```

信息足够时：

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "intent": "wrf_to_palm_simulation",
  "current_stage": "planning",
  "next_stage": "data_preparation",
  "skills_to_load_next": [
    "data-preparation"
  ],
  "tool_groups_to_enable_next": [
    "case",
    "plan",
    "data",
    "knowledge",
    "artifact"
  ],
  "plan_id": "plan_chengdu_heat_202407"
}
```

## case 数据结构

目标 case 对象：

```json
{
  "case_id": "chengdu_heat_202407",
  "title": "成都 2024 年 7 月高温 WRF-PALM 模拟",
  "intent": "wrf_to_palm_simulation",
  "status": "planning",
  "created_at": "2026-06-18T00:00:00+08:00",
  "updated_at": "2026-06-18T00:00:00+08:00",
  "location": {
    "name": "成都",
    "center_lat": 30.67,
    "center_lon": 104.06,
    "target_area": "成都中心城区",
    "source": "inferred"
  },
  "target_area": {
    "id": "A",
    "description": "成都中心城区",
    "source": "user_or_inferred"
  },
  "time_range": {
    "start": null,
    "end": null,
    "timezone": "UTC",
    "source": "missing"
  },
  "target_time": {
    "id": "B",
    "start": null,
    "end": null,
    "timezone": "UTC",
    "source": "missing"
  },
  "simulation_domain": null,
  "simulation_time": null,
  "objectives": [
    {
      "name": "urban_heat",
      "source": "user"
    }
  ],
  "workflow": {
    "type": "wrf_to_palm",
    "stages": [
      "data_preparation",
      "wrf_namelist_generation",
      "wrf_execution",
      "wrf_output_validation",
      "palm_driver_generation",
      "palm_namelist_generation",
      "palm_execution",
      "palm_output_validation",
      "visualization",
      "experience_capture"
    ]
  },
  "resolution_goals": {
    "wrf_inner_dx_m": null,
    "palm_dx_m": null,
    "source": "missing"
  },
  "data_preferences": {
    "meteorology": null,
    "terrain": null,
    "landuse": null,
    "building": null
  },
  "resource_constraints": {
    "server": null,
    "max_runtime_hours": null,
    "max_storage_gb": null,
    "max_cores": null
  },
  "artifacts": [],
  "uncertainties": [
    "未确认模拟时间",
    "未确认 PALM 目标区域",
    "未确认计算资源限制"
  ],
  "provenance": {
    "user": [],
    "inferred": [],
    "knowledge": [],
    "default": [],
    "missing": []
  }
}
```

## 最少信息要求

进入后续阶段前，必须确认的信息：

| 字段 | 为什么必须确认 |
|---|---|
| `intent` | 决定是 WRF、PALM，还是 WRF-PALM 全流程。 |
| `location` | 决定区域、投影、数据裁剪和网格设计。 |
| `time_range` | 决定气象边界数据和模拟时长。 |
| `objectives` | 决定关注变量、配置策略和验证指标。 |

WRF-PALM 全流程还需要确认：

| 字段 | 为什么必须确认 |
|---|---|
| `target_area` / `palm_simulation_domain` | PALM 计算量强依赖区域大小，且计算区域必须覆盖用户目标区域。 |
| `palm_resolution_goal` | PALM 分辨率直接决定计算资源。 |
| `wrf_output_requirement` | 决定 WRF 输出频率和变量。 |

## 可自动推断的信息

以下信息可以自动推断，但必须记录来源：

| 信息 | 推断依据 |
|---|---|
| 城市中心经纬度 | 地名解析、知识库或地理配置。 |
| 默认 workflow | intent 类型。 |
| 默认关注变量 | objectives。 |
| 默认数据源候选 | workflow 和数据可用性。 |
| 默认后续 Skill | workflow。 |

自动推断的信息不能覆盖用户明确输入。

## 必须追问的情况

出现以下情况时，`simulation-planning` 应返回 `needs_clarification`：

- 模拟时间完全缺失。
- 模拟区域无法定位。
- 用户意图同时涉及 WRF 和 PALM，但是否执行全流程不明确。
- 用户要求 PALM，但 PALM 目标区域缺失。
- 用户要求高分辨率，但资源限制完全未知。
- 用户要求使用已有数据，但没有提供 artifact 或数据来源。

## 计划结构

`plan_control` 应维护阶段级计划，而不是把每个底层动作都展开成微步骤。

目标 plan：

```json
{
  "plan_id": "plan_chengdu_heat_202407",
  "case_id": "chengdu_heat_202407",
  "status": "active",
  "current_stage": "planning",
  "stages": [
    {
      "stage": "data_preparation",
      "skill": "data-preparation",
      "status": "pending",
      "required_inputs": ["location", "time_range", "data_preferences"]
    },
    {
      "stage": "wrf_namelist_generation",
      "skill": "wrf-namelist-generation",
      "status": "pending",
      "required_inputs": ["location", "time_range", "objectives", "resolution_goals"]
    },
    {
      "stage": "wrf_execution",
      "skill": "wrf-execution",
      "status": "pending",
      "required_inputs": ["wrf_namelist", "wrf_input_data", "remote_resource"]
    },
    {
      "stage": "wrf_output_validation",
      "skill": "wrf-output-validation",
      "status": "pending",
      "required_inputs": ["wrfout"]
    },
    {
      "stage": "palm_driver_generation",
      "skill": "palm-driver-generation",
      "status": "pending",
      "required_inputs": ["validated_wrfout", "target_area", "target_time", "palm_simulation_domain", "palm_simulation_time"],
      "backend_chain": {
        "static_driver_backend": "palmpy-workflow",
        "dynamic_driver_backend": "wrf4palm-workflow"
      },
      "backend_stages": [
        {
          "stage": "palmpy_workflow",
          "skill": "palmpy-workflow",
          "driver_type": "static_driver",
          "status": "backend_pending"
        },
        {
          "stage": "wrf4palm_workflow",
          "skill": "wrf4palm-workflow",
          "driver_type": "dynamic_driver",
          "status": "backend_pending"
        }
      ]
    },
    {
      "stage": "palm_namelist_generation",
      "skill": "palm-namelist-generation",
      "status": "pending",
      "required_inputs": ["palm_driver_generation_manifest", "palm_static_driver", "palm_dynamic_driver"]
    },
    {
      "stage": "visualization",
      "skill": "visualization-and-reporting",
      "status": "pending",
      "required_inputs": ["simulation_outputs"]
    },
    {
      "stage": "experience_capture",
      "skill": "experience-and-evolution",
      "status": "pending",
      "required_inputs": ["trace", "outputs", "diagnostics"]
    }
  ]
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/simulation_planning/
  __init__.py
  engine.py
  models.py
  request_parser.py
  case_builder.py
  missing_info_checker.py
  plan_builder.py
  feasibility_checker.py
  provenance_builder.py
  config/
    required_fields.yaml
    default_workflows.yaml
    objective_routes.yaml
    clarification_rules.yaml
  prompts/
    parse_simulation_request.md
    build_clarifying_questions.md
  schemas/
    simulation_planning_request.schema.json
    simulation_case.schema.json
    planning_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 串联解析、case 构建、缺失信息检查、计划生成。 |
| `models.py` | 定义 request、case、plan、result 等结构。 |
| `request_parser.py` | 把用户消息和上下文解析成结构化需求。 |
| `case_builder.py` | 创建或更新目标 case 对象。 |
| `missing_info_checker.py` | 判断缺失字段和必须追问项。 |
| `plan_builder.py` | 根据 intent 和 case 生成阶段计划。 |
| `feasibility_checker.py` | 做初步可行性判断，不执行重计算。 |
| `provenance_builder.py` | 记录用户输入、推断、默认值和缺失项来源。 |

## 配置文件职责

| 配置文件 | 内容 |
|---|---|
| `required_fields.yaml` | 不同 intent 和 stage 的必需字段。 |
| `default_workflows.yaml` | WRF、PALM、WRF-PALM 的默认阶段序列。 |
| `objective_routes.yaml` | 高温、降水、风场、污染扩散等目标对应的后续 Skill。 |
| `clarification_rules.yaml` | 何时必须追问用户。 |

## LLM 使用原则

`simulation-planning` 可以使用 LLM，但必须受 schema 约束。

适合 LLM 的任务：

- 解析用户自然语言意图。
- 抽取地点、时间、目标、精度要求。
- 生成简洁追问问题。
- 归纳用户目标为标准 objective。

不适合 LLM 的任务：

- 判断文件是否真实存在。
- 判断远程资源是否可用。
- 执行硬规则校验。
- 替代后续专业 Capability 生成配置。

LLM 输出必须通过 schema 校验。校验失败时应返回 `needs_clarification` 或 `planning_error`。

## Knowledge 使用原则

`simulation-planning` 可以调用 `knowledge_control`，但只获取摘要和结构化证据。

适合查询的内容：

- 地区历史案例摘要。
- 模拟目标对应推荐流程。
- WRF-PALM 全流程依赖关系。
- 数据源适用条件。
- PALM 目标区域和资源风险提示。

禁止在 planning 阶段加载长篇知识库全文。

## Tool 使用原则

`simulation-planning` 阶段只允许使用目标架构中的高层 tools：

```text
case_control
plan_control
knowledge_control
simulation_status
artifact_control
```

不在本文档中描述任何旧工具复用路径。

## 状态流转

`simulation-planning` 的状态：

```text
new_request
  ↓
parsed
  ↓
case_created 或 case_updated
  ↓
needs_clarification 或 ready
  ↓
planned
  ↓
handoff_to_next_stage
```

状态含义：

| 状态 | 含义 |
|---|---|
| `new_request` | 收到新用户任务。 |
| `parsed` | 已解析出结构化需求。 |
| `case_created` | 已创建新 case。 |
| `case_updated` | 已更新已有 case。 |
| `needs_clarification` | 缺少关键字段，需要追问用户。 |
| `ready` | 信息足够，可进入下一阶段。 |
| `planned` | 阶段计划已建立。 |
| `handoff_to_next_stage` | 已交给后续 Skill。 |

## 失败返回

规划失败时返回：

```json
{
  "status": "planning_error",
  "case_id": null,
  "error_type": "schema_validation_failed",
  "message": "无法将用户需求解析为有效 simulation case。",
  "questions": [
    "请重新说明模拟区域、时间和目标。"
  ]
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `schema_validation_failed` | LLM 或解析器输出不符合 schema。 |
| `ambiguous_intent` | Router 结果和用户内容冲突。 |
| `missing_core_context` | 缺少无法推断的核心上下文。 |
| `case_update_conflict` | 用户新需求与当前 case 冲突。 |

## 与后续 Skill 的交接

交接给后续 Skill 时，必须提供：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "data_preparation",
  "case_snapshot": {},
  "required_inputs": {},
  "known_uncertainties": [],
  "available_artifacts": []
}
```

后续 Skill 不应重新从对话全文里猜测需求，而应优先读取 case 和 plan。

## 当前阶段结论

`simulation-planning` 是 WRF-PALM 工作流的入口 Skill。它的成功标准不是“回答用户问题”，而是建立一个后续阶段都能复用的结构化 case 和阶段计划。

当前规划只定义目标架构，不表示已经实现。后续实现时应先完成 `SimulationIntentRouter`，再接入 `simulation-planning`。
