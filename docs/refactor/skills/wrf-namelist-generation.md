# wrf-namelist-generation Skill 规划

## 当前定位

`wrf-namelist-generation` 是 `data-preparation` 之后、`wrf-namelist-validation` 之前的阶段。

它对应旧系统中“生成 WRF namelist”的能力，但在目标架构中不应只是模板写文件，而应成为 WRF 配置生成的专业能力入口。

## 类型定义

```text
Skill：wrf-namelist-generation
Capability：wrf_namelist_generation
主要 Tools：wrf_control、case_control、plan_control、knowledge_control、artifact_control、simulation_status
核心 action：wrf_control(action="generate_namelist")
运行位置：data-preparation 之后，wrf-namelist-validation 之前
```

其中：

- `wrf-namelist-generation` Skill 指导 Agent 如何理解 WRF 配置生成阶段、何时追问用户、何时查询知识和如何交接后续校验。
- `wrf_namelist_generation` Capability 负责需求读取、知识检索、历史案例检索、参数推荐、规则检查、模板渲染、provenance 和 artifact 登记。
- `wrf_control` 负责 WRF 相关执行动作。
- `case_control` 负责读取和更新 case。
- `plan_control` 负责更新阶段计划。
- `knowledge_control` 负责查询 WRF 参数、规则、物理方案和历史案例摘要。
- `artifact_control` 负责登记生成的 namelist 文件和 provenance。
- `simulation_status` 负责读取当前 case、plan、job 和 artifact 状态。

## 上游与下游

上游：

```text
data-preparation
  ↓
wrf-namelist-generation
```

下游：

```text
wrf-namelist-generation
  ↓
wrf-namelist-validation
  ↓
wrf-execution
```

## 目标

`wrf-namelist-generation` 的目标是：

```text
根据 case、数据 artifact、用户目标、固定规则、知识库和历史经验，
生成可解释、可追踪、可校验的 WRF namelist 配置文件。
```

具体目标：

- 读取 case 中的区域、时间、目标、workflow 和分辨率需求。
- 读取 `data-preparation` 产出的数据 artifact。
- 判断 WRF 配置所需关键参数。
- 推荐 domain、dx、dy、e_we、e_sn、max_dom、time_step。
- 推荐物理参数组合。
- 应用 WRF 固定格式和硬规则。
- 查询知识库和历史经验。
- 对不确定参数做风险提示。
- 使用固定模板生成 `namelist.wps` 和 `namelist.input`。
- 写入 parameter provenance。
- 登记 namelist artifact。
- 交接给 `wrf-namelist-validation`。

## 不负责的内容

`wrf-namelist-generation` 不负责：

- 下载气象或地理数据。
- 运行 geogrid、ungrib、metgrid。
- 运行 WRF。
- 检查 wrfout。
- 诊断 rsl 日志。
- 修复运行失败后的配置。

失败后的配置修正属于后续 `wrf-diagnosis-and-repair`。

## 输入

来自 `data-preparation` 的交接对象：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_namelist_generation",
  "case_snapshot": {
    "location": {
      "name": "成都",
      "center_lat": 30.67,
      "center_lon": 104.06,
      "target_area": "成都中心城区"
    },
    "time_range": {
      "start": "2024-07-10T00:00:00",
      "end": "2024-07-12T00:00:00"
    },
    "objectives": ["urban_heat"],
    "workflow": {
      "type": "wrf_to_palm"
    },
    "resolution_goals": {
      "wrf_inner_dx_m": 1000
    }
  },
  "data_artifacts": [
    {
      "type": "meteorology",
      "purpose": "wrf_boundary",
      "source": "ERA5",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/data/wrf_boundary/era5_20240710_20240712_chengdu/",
      "time_range": {},
      "spatial_extent": {},
      "status": "available"
    }
  ],
  "known_constraints": [
    "ERA5 边界间隔为 1 小时"
  ]
}
```

## 输出

成功时：

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_namelist_generation",
  "artifacts": [
    {
      "artifact_id": "wrf_namelist_chengdu_heat_202407_v1",
      "type": "wrf_namelist",
      "files": [
        "namelist.wps",
        "namelist.input"
      ],
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/config/v1/",
      "status": "available"
    }
  ],
  "parameter_provenance": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/config/v1/parameter_provenance.json",
  "key_decisions": [
    "使用三层嵌套，最内层 1km，用于城市高温模拟。",
    "time_step 按分辨率稳定性规则设置。",
    "物理方案参考城市高温和历史成都案例。"
  ],
  "warnings": [
    "1km 内层计算量较大，建议在运行前确认资源。"
  ],
  "next_stage": "wrf_namelist_validation"
}
```

需要确认时：

```json
{
  "status": "needs_confirmation",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_namelist_generation",
  "questions": [
    "用户要求 WRF 最内层 1km，但当前 case 没有计算资源限制。是否允许生成三层嵌套 1km 配置？"
  ],
  "pending_decisions": [
    {
      "field": "max_dom",
      "options": [
        {
          "value": 3,
          "reason": "满足城市尺度模拟，计算量较低。"
        },
        {
          "value": 4,
          "reason": "更适合精细嵌套，但计算量更高。"
        }
      ]
    }
  ]
}
```

失败时：

```json
{
  "status": "wrf_namelist_generation_error",
  "case_id": "chengdu_heat_202407",
  "error_type": "missing_required_context",
  "message": "缺少模拟时间，无法生成 WRF namelist。",
  "questions": [
    "请提供模拟起止时间。"
  ]
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/wrf_namelist_generation/
  __init__.py
  engine.py
  models.py
  requirement_reader.py
  knowledge_retriever.py
  case_memory_retriever.py
  domain_recommender.py
  physics_recommender.py
  timestep_recommender.py
  rule_engine.py
  resource_estimator.py
  reflection_checker.py
  template_renderer.py
  artifact_registrar.py
  provenance_builder.py
  config/
    default_values.yaml
    source_priority.yaml
    confidence_policy.yaml
    generation_policy.yaml
  rules/
    nesting_rules.yaml
    stability_rules.yaml
    physics_compatibility.yaml
    fdda_rules.yaml
    io_rules.yaml
  strategies/
    urban_heat.yaml
    heavy_rain.yaml
    wind_field.yaml
    boundary_layer.yaml
    general_region.yaml
  prompts/
    recommend_parameters.md
    reflect_config.md
    explain_decisions.md
  templates/
    namelist.wps.j2
    namelist.input.j2
  schemas/
    wrf_namelist_request.schema.json
    wrf_namelist_config.schema.json
    recommendation.schema.json
    provenance.schema.json
    wrf_namelist_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 串联需求读取、知识检索、参数推荐、规则校验、模板渲染和 artifact 登记。 |
| `models.py` | 定义 request、config、recommendation、provenance、result 等结构。 |
| `requirement_reader.py` | 从 case 和 data artifact 中读取生成 namelist 所需上下文。 |
| `knowledge_retriever.py` | 查询 WRF namelist、物理方案、嵌套规则等知识摘要。 |
| `case_memory_retriever.py` | 检索历史成功和失败案例。 |
| `domain_recommender.py` | 推荐 max_dom、dx、dy、e_we、e_sn、parent_grid_ratio。 |
| `physics_recommender.py` | 推荐微物理、长短波辐射、PBL、陆面等物理方案。 |
| `timestep_recommender.py` | 根据 dx、稳定性规则和经验推荐 time_step。 |
| `rule_engine.py` | 执行 WRF 硬规则和格式约束。 |
| `resource_estimator.py` | 估算计算量、输出大小和资源风险。 |
| `reflection_checker.py` | 检查不确定参数、低置信度参数和风险组合。 |
| `template_renderer.py` | 使用固定模板渲染 `namelist.wps` 和 `namelist.input`。 |
| `artifact_registrar.py` | 将生成文件登记为 case artifact。 |
| `provenance_builder.py` | 记录每个参数的来源、理由、证据和置信度。 |

## 参数来源优先级

建议优先级：

```text
用户明确指定
  >
人工确认结果
  >
固定规则推导
  >
历史成功案例
  >
知识库建议
  >
目标策略文件
  >
系统默认值
```

失败案例不直接提供参数值，但应作为风险约束：

```text
历史失败案例 → warning / forbidden / suggested_fix
```

## Stage Issue Registry Precheck

阶段开始前应读取 WRF issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes wrf-namelist-generation
```

这些记录用于生成预防性约束：

- 已知不稳定的 domain / time_step / physics 组合应进入 warning 或 forbidden。
- 已知数据源、城市下垫面、FDDA、嵌套网格问题应作为生成前约束。
- registry 只提供预防证据，不替代本阶段的规则引擎、模板渲染和 schema 校验。

输出中应增加：

```json
{
  "preventive_warnings": [],
  "registry_constraints": []
}
```

## Knowledge 使用原则

`wrf-namelist-generation` 需要知识库，但不能全文加载。

应按需查询：

- WRF namelist 参数说明。
- 嵌套网格约束。
- `time_step` 稳定性经验。
- 物理参数组合。
- 城市高温、降水、风场等目标策略。
- FDDA 配置要求。
- 历史成功案例。
- 历史失败案例。

查询结果应结构化进入 provenance：

```json
{
  "parameter": "bl_pbl_physics",
  "source": "knowledge",
  "evidence": "knowledge/physics/bl_pbl_physics.md",
  "reason": "城市边界层模拟需要合适 PBL 方案。",
  "confidence": 0.72
}
```

## 模板原则

固定模板必须保留：

```text
namelist.wps.j2
namelist.input.j2
```

LLM 不允许直接自由生成完整 namelist 文件。

模板渲染要求：

- 只接收通过 schema 和规则检查的参数对象。
- 未解析占位符视为 error。
- 渲染后重新解析 namelist，确认格式可读。
- 模板只负责格式，不负责参数推荐。

## 规则原则

`rule_engine` 应覆盖：

- `max_dom` 与数组长度一致。
- `parent_grid_ratio` 合理。
- `parent_time_step_ratio` 合理。
- `i_parent_start` / `j_parent_start` 合法。
- `e_we` / `e_sn` 满足嵌套公式。
- `dx` / `dy` / `time_step` 满足稳定性规则。
- 起止时间和 `interval_seconds` 一致。
- 物理参数组合不明显冲突。
- FDDA 参数完整。
- 输出频率不会导致文件过大。

规则结果分级：

```text
error：阻止生成或阻止进入下一阶段
warning：允许生成，但必须提示风险
suggestion：可选优化建议
```

## LLM 使用原则

LLM 可以用于：

- 根据用户目标解释参数选择。
- 在多个合理配置之间做候选推荐。
- 根据知识摘要和案例摘要形成推荐理由。
- 生成用户可读的 `key_decisions`。

LLM 不应该用于：

- 直接写 namelist 文件。
- 替代规则引擎计算公式。
- 判断文件是否存在。
- 覆盖用户明确参数。
- 绕过 schema 校验。

LLM 输出必须通过 schema 校验，并进入 provenance。

## wrf_control 目标动作

`wrf-namelist-generation` 阶段主要调用 `wrf_control`。

目标 action：

```text
generate_namelist
preview_namelist_decisions
confirm_namelist_decisions
render_namelist
```

其中：

- `generate_namelist`：完整生成动作。
- `preview_namelist_decisions`：用于高风险配置前先输出候选方案和需要确认的问题。
- `confirm_namelist_decisions`：用于记录用户确认结果。
- `render_namelist`：用于把已经确认和校验过的参数渲染成文件。

## Tool 使用原则

`wrf-namelist-generation` 阶段只使用目标架构中的高层 tools：

```text
wrf_control
case_control
plan_control
knowledge_control
artifact_control
simulation_status
```

本文档不描述任何旧工具复用路径。

## 与 wrf-namelist-validation 的关系

建议：

```text
wrf-namelist-generation 内部做基础规则校验。
wrf-namelist-validation 作为独立后续阶段做最终严格校验。
```

原因：

- generation 阶段需要边生成边校验，避免输出明显错误配置。
- validation 阶段需要作为运行前的独立 gate，确保没有绕过校验。

生成成功不等于可以运行 WRF，只表示：

```text
namelist 文件已生成，并准备进入 validation 阶段。
```

## 状态流转

`wrf-namelist-generation` 的状态：

```text
new_stage
  ↓
context_loaded
  ↓
knowledge_retrieved
  ↓
candidate_config_built
  ↓
rules_checked
  ↓
needs_confirmation 或 ready_to_render
  ↓
rendered
  ↓
artifacts_registered
  ↓
handoff_to_wrf_namelist_validation
```

状态含义：

| 状态 | 含义 |
|---|---|
| `new_stage` | 已进入 WRF namelist 生成阶段。 |
| `context_loaded` | 已读取 case、plan 和 data artifact。 |
| `knowledge_retrieved` | 已获取必要知识摘要和历史案例摘要。 |
| `candidate_config_built` | 已生成候选配置。 |
| `rules_checked` | 已执行基础规则检查。 |
| `needs_confirmation` | 存在高风险或低置信度决策，需要用户确认。 |
| `ready_to_render` | 参数可用于模板渲染。 |
| `rendered` | namelist 文件已生成。 |
| `artifacts_registered` | namelist 和 provenance 已登记为 artifact。 |
| `handoff_to_wrf_namelist_validation` | 已交接给 WRF namelist 校验阶段。 |

## 失败返回

生成失败时返回：

```json
{
  "status": "wrf_namelist_generation_error",
  "case_id": "chengdu_heat_202407",
  "error_type": "missing_required_context",
  "message": "缺少模拟时间，无法生成 WRF namelist。",
  "questions": [
    "请提供模拟起止时间。"
  ]
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `missing_required_context` | 缺少生成配置必需上下文。 |
| `no_valid_candidate_config` | 无法生成通过基础规则检查的候选配置。 |
| `needs_confirmation` | 高风险决策需要用户确认，不应直接生成。 |
| `template_render_failed` | 模板渲染失败。 |
| `unresolved_template_placeholder` | 渲染后仍有未解析占位符。 |
| `artifact_registration_failed` | namelist artifact 登记失败。 |

## 与后续阶段的交接

交给 `wrf-namelist-validation` 时，需要提供：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_namelist_validation",
  "namelist_artifact": {
    "artifact_id": "wrf_namelist_chengdu_heat_202407_v1",
    "type": "wrf_namelist",
    "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/config/v1/",
    "files": [
      "namelist.wps",
      "namelist.input",
      "parameter_provenance.json"
    ],
    "status": "available"
  },
  "warnings": [
    "1km 内层计算量较大，建议在运行前确认资源。"
  ],
  "key_decisions": [
    "使用三层嵌套，最内层 1km。"
  ]
}
```

后续阶段不应重新生成配置，应基于该 artifact 做严格校验。

## 当前阶段结论

`wrf-namelist-generation` 是 WRF 配置生成的专业能力入口。

一句话定义：

```text
wrf-namelist-generation = 根据 case、数据、知识、规则和经验，生成可解释、可追踪、可校验的 WRF namelist 配置。
```

当前规划只定义目标架构，不表示已经实现。
