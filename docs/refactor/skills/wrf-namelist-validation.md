# wrf-namelist-validation Skill 规划

## 当前定位

`wrf-namelist-validation` 是 `wrf-namelist-generation` 之后、`wrf-execution` 之前的阶段。

它是 WRF 运行前的严格 gate。它不重新生成配置，也不让 LLM 直接判断是否可运行，而是对已经生成的 namelist artifact 做程序化、规则化、可追踪的校验。

## 类型定义

```text
Skill：wrf-namelist-validation
Capability：wrf_namelist_validation
主要 Tools：wrf_control、case_control、plan_control、artifact_control、knowledge_control、web_control、simulation_status
核心 action：wrf_control(action="validate_namelist")
运行位置：wrf-namelist-generation 之后，wrf-execution 之前
```

其中：

- `wrf-namelist-validation` Skill 指导 Agent 如何处理 WRF namelist 校验、解释错误、处理 warning 和决定是否进入运行阶段。
- `wrf_namelist_validation` Capability 负责读取 artifact、解析 namelist、执行 schema 校验、规则校验、数据一致性校验、资源风险检查和报告生成。
- `wrf_control` 负责 WRF 相关执行动作。
- `case_control` 负责读取和更新 case。
- `plan_control` 负责更新阶段计划。
- `artifact_control` 负责读取 namelist artifact 和登记 validation artifact。
- `knowledge_control` 负责查询本地知识库、项目知识和历史经验。
- `web_control` 负责通过浏览器或网络查询外部网页资料。
- `simulation_status` 负责读取当前 case、plan、job 和 artifact 状态。

## 上游与下游

上游：

```text
wrf-namelist-generation
  ↓
wrf-namelist-validation
```

下游：

```text
wrf-namelist-validation
  ↓
wrf-execution
```

校验失败时可能返回：

```text
wrf-namelist-generation
wrf-diagnosis-and-repair
```

## 目标

`wrf-namelist-validation` 的目标是：

```text
确认 namelist.wps 和 namelist.input 在格式、参数、规则、资源风险和 workflow 要求上满足运行 WRF 的最低条件。
```

具体目标：

- 读取 namelist artifact。
- 解析 `namelist.wps` 和 `namelist.input`。
- 校验模板是否完整渲染。
- 校验必需字段是否存在。
- 校验 `max_dom`、`dx`、`dy`、`e_we`、`e_sn` 等数组长度一致。
- 校验嵌套网格公式和 `parent_grid_ratio`。
- 校验 `time_step` 稳定性。
- 校验起止时间、运行时长和 `interval_seconds`。
- 校验物理参数组合。
- 校验 FDDA、`io_form`、`history_interval` 等特殊配置。
- 校验 data artifact 与 namelist 是否一致。
- 估算资源风险。
- 输出 error、warning、suggestion。
- 决定是否允许进入 `wrf-execution`。

## 不负责的内容

`wrf-namelist-validation` 不负责：

- 推荐新的完整配置。
- 重新生成 namelist。
- 下载数据。
- 运行 WRF。
- 诊断运行日志。
- 直接修改 namelist 文件。

如果校验失败，它应返回结构化错误和修复建议，但不直接改文件。真正修改配置应回到 `wrf-namelist-generation` 或后续 `wrf-diagnosis-and-repair`。

## 输入

来自 `wrf-namelist-generation` 的交接对象：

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
  "data_artifacts": [
    {
      "type": "meteorology",
      "purpose": "wrf_boundary",
      "source": "ERA5",
      "status": "available",
      "time_range": {}
    }
  ],
  "warnings": [
    "1km 内层计算量较大，建议在运行前确认资源。"
  ]
}
```

## 输出

校验通过：

```json
{
  "status": "passed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_namelist_validation",
  "validation_artifact": {
    "artifact_id": "wrf_namelist_validation_v1",
    "type": "wrf_namelist_validation",
    "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/validation/wrf_namelist_v1.json",
    "status": "available"
  },
  "errors": [],
  "warnings": [
    {
      "code": "RESOURCE_HIGH",
      "message": "1km 内层配置计算量较高。",
      "severity": "warning"
    }
  ],
  "suggestions": [
    {
      "code": "CONFIRM_RESOURCE",
      "message": "运行前建议确认可用核心数和预计运行时间。"
    }
  ],
  "allowed_next_stage": "wrf-execution"
}
```

校验失败：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_namelist_validation",
  "errors": [
    {
      "code": "TIME_STEP_TOO_LARGE",
      "message": "time_step=180 对 dx=1000m 过大。",
      "field": "time_step",
      "current_value": 180,
      "suggested_fix": {
        "time_step": 6
      },
      "severity": "error"
    }
  ],
  "warnings": [],
  "allowed_next_stage": null,
  "recommended_next_stage": "wrf-namelist-generation"
}
```

需要用户确认：

```json
{
  "status": "needs_confirmation",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_namelist_validation",
  "warnings": [
    {
      "code": "HIGH_RESOURCE_RISK",
      "message": "当前 domain 配置可能产生较高计算量。"
    }
  ],
  "questions": [
    "是否仍然使用该高分辨率配置继续运行 WRF？"
  ],
  "allowed_next_stage": null
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/wrf_namelist_validation/
  __init__.py
  engine.py
  models.py
  artifact_reader.py
  namelist_parser.py
  schema_validator.py
  rule_validator.py
  data_consistency_validator.py
  resource_risk_checker.py
  web_evidence_retriever.py
  validation_reporter.py
  artifact_registrar.py
  config/
    validation_policy.yaml
    severity_policy.yaml
    web_query_policy.yaml
  rules/
    required_fields.yaml
    nesting_rules.yaml
    stability_rules.yaml
    physics_rules.yaml
    fdda_rules.yaml
    io_rules.yaml
    data_consistency_rules.yaml
  schemas/
    wrf_namelist_validation_request.schema.json
    parsed_namelist.schema.json
    validation_issue.schema.json
    validation_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 串联 artifact 读取、解析、规则校验、证据查询、报告生成和 artifact 登记。 |
| `models.py` | 定义 request、parsed namelist、issue、evidence、result 等结构。 |
| `artifact_reader.py` | 读取 namelist artifact、data artifact 和 provenance。 |
| `namelist_parser.py` | 把 `namelist.wps` 和 `namelist.input` 解析为结构化对象。 |
| `schema_validator.py` | 校验结构字段和类型。 |
| `rule_validator.py` | 校验 WRF 硬规则和物理组合。 |
| `data_consistency_validator.py` | 校验 namelist 与 data artifact 是否一致。 |
| `resource_risk_checker.py` | 估算资源风险。 |
| `web_evidence_retriever.py` | 在需要时通过 `web_control` 查询外部网页证据。 |
| `validation_reporter.py` | 输出 error、warning、suggestion 和解释摘要。 |
| `artifact_registrar.py` | 登记 validation artifact。 |

## 校验规则

必须包含：

## Stage Issue Registry Precheck

阶段开始前应读取 WRF issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes wrf-namelist-validation
```

用途：

- 对历史上反复出现的模板、domain、时间、物理、FDDA、IO、数据一致性问题提前加入校验重点。
- 对已确认的严重问题生成 `warning` 或 `error` 候选，但最终 severity 仍由本阶段结构化规则决定。
- registry 不能覆盖本地硬规则，也不能把 error 降级为 warning。

### 格式完整性

- namelist 文件存在。
- 文件可解析。
- 没有未渲染占位符。
- section 名称正确。
- 必需字段存在。

### domain 规则

- `max_dom` 合法。
- `dx` / `dy` 数组长度匹配。
- `e_we` / `e_sn` 数组长度匹配。
- `parent_id` / `parent_grid_ratio` 长度匹配。
- `i_parent_start` / `j_parent_start` 合法。
- `e_we` / `e_sn` 满足 WRF 嵌套约束。

### 时间规则

- `start` / `end` 时间完整。
- `end` 晚于 `start`。
- `run_days` / `run_hours` 与 `start` / `end` 一致。
- `interval_seconds` 与数据 artifact 时间间隔一致。

### 稳定性规则

- `time_step` 与最粗层 `dx` 合理。
- `parent_time_step_ratio` 与 `parent_grid_ratio` 一致或合理。

### 物理规则

- `mp_physics`、`ra_lw_physics`、`ra_sw_physics`、`bl_pbl_physics`、`sf_sfclay_physics`、`sf_surface_physics` 合法。
- PBL 和 surface layer 组合不冲突。
- `cu_physics` 在高分辨率内层是否关闭或合理。

### FDDA 规则

- `obs_nudge_opt`、`grid_fdda`、`fdda_end`、obsproc 数据要求一致。
- 启用 FDDA 时必须有对应 observation artifact。

### IO 规则

- `io_form_*` 合法。
- `history_interval` 不导致明显文件爆炸。
- `frames_per_outfile` 合理。

### 数据一致性

- namelist 时间范围被气象数据覆盖。
- `max_dom` 和数据预处理目标一致。
- 使用的 geog 数据、met 数据、观测数据 artifact 存在。

## 规则结果分级

```text
error：禁止进入 wrf-execution
warning：可以进入下一阶段，但必须提示
suggestion：不阻止，只提供优化建议
```

示例：

```json
{
  "code": "UNRESOLVED_TEMPLATE_PLACEHOLDER",
  "severity": "error",
  "field": "namelist.input",
  "message": "namelist.input 中存在未替换模板占位符。",
  "suggested_fix": "返回 wrf-namelist-generation 重新渲染。"
}
```

## web_control 使用原则

`web_control` 是独立工具，不归入 `knowledge_control`。

边界：

```text
knowledge_control：查本地知识库、项目知识、历史经验。
web_control：通过浏览器或网络查询外部网页资料。
```

`web_control` 可以用于：

- 本地知识库没有相关规则说明。
- 用户明确要求查询最新资料。
- 参数含义或推荐范围不确定。
- validation warning 需要外部资料解释。
- WRF 版本相关行为可能变化。

`web_control` 不可以用于：

- 每次 validation 都自动联网。
- 用网页结果覆盖本地硬规则。
- 把不可靠网页当成确定依据。
- 因网页说“可能可行”就放行 error。

建议 `web_control` 支持的 action：

```text
search
open_page
extract_evidence
summarize_page
cite_source
```

示例：

```json
{
  "action": "search",
  "query": "WRF User Guide time_step dx recommendation",
  "preferred_sources": [
    "official_docs",
    "ucar",
    "wrf_users_guide",
    "peer_reviewed"
  ]
}
```

证据返回结构：

```json
{
  "source_type": "web",
  "url": "https://www2.mmm.ucar.edu/wrf/users/",
  "title": "WRF Users Guide",
  "retrieved_at": "2026-06-18T18:00:00+08:00",
  "topic": "WRF time_step stability",
  "summary": "网页资料说明 time_step 设置需要与网格分辨率保持稳定性约束。",
  "related_fields": ["time_step", "dx"],
  "source_quality": "official",
  "confidence": 0.8
}
```

如果网页证据和本地结构化规则冲突，不能直接覆盖规则，应返回：

```json
{
  "status": "needs_rule_review",
  "conflict": {
    "local_rule": "...",
    "web_evidence": "...",
    "recommendation": "需要人工审查是否更新 rules YAML。"
  }
}
```

## 知识来源优先级

校验依据优先级：

```text
结构化 rules
  >
本地 knowledge_control / case memory
  >
web_control 外部网页证据
  >
LLM explanation
```

其中：

- `rules` 决定硬性 pass / fail。
- `knowledge_control` 提供本地规则解释和历史经验。
- `web_control` 提供外部补充证据。
- LLM 只负责解释和总结。

## Tool 使用原则

`wrf-namelist-validation` 阶段只使用目标架构中的高层 tools：

```text
wrf_control
case_control
plan_control
artifact_control
knowledge_control
web_control
simulation_status
```

`wrf_control` 目标 action：

```text
validate_namelist
explain_namelist_validation
approve_validation_warning
```

其中：

- `validate_namelist`：执行严格校验。
- `explain_namelist_validation`：把校验结果解释给用户。
- `approve_validation_warning`：用户确认 warning 后允许继续。

本文档不描述任何旧工具复用路径。

## LLM 使用原则

LLM 可以：

- 把错误解释给用户。
- 根据 validation issue 生成修复说明。
- 总结 warning 的实际影响。
- 帮助用户理解是否需要回到 generation 阶段。

LLM 不可以：

- 判定 hard rule 是否通过。
- 忽略 error。
- 把 error 降级成 warning。
- 直接修改 namelist。
- 用网页资料覆盖本地结构化规则。

## Knowledge 使用原则

`knowledge_control` 只负责本地知识库、项目知识和历史经验。

适合查询：

- WRF 嵌套约束说明。
- `time_step` 稳定性经验。
- 物理参数组合说明。
- FDDA 配置说明。
- `io_form` 和 `history_interval` 经验。
- 本项目历史成功和失败案例。

禁止在 validation 阶段加载长篇知识库全文。

## 与 generation 的关系

边界：

```text
generation：生成候选配置和文件。
validation：检查文件是否可运行。
```

失败后不在 validation 阶段直接改文件，而是返回：

```text
recommended_next_stage = wrf-namelist-generation
```

或者如果是运行后问题：

```text
recommended_next_stage = wrf-diagnosis-and-repair
```

## 状态流转

`wrf-namelist-validation` 的状态：

```text
new_stage
  ↓
artifact_loaded
  ↓
namelist_parsed
  ↓
schema_validated
  ↓
rules_validated
  ↓
data_consistency_checked
  ↓
resource_risk_checked
  ↓
web_evidence_checked_if_needed
  ↓
passed / failed / needs_confirmation
  ↓
handoff_to_wrf-execution 或 return_to_generation
```

状态含义：

| 状态 | 含义 |
|---|---|
| `new_stage` | 已进入 WRF namelist 校验阶段。 |
| `artifact_loaded` | 已读取 namelist artifact。 |
| `namelist_parsed` | 已解析 namelist 文件。 |
| `schema_validated` | 已完成结构字段校验。 |
| `rules_validated` | 已完成硬规则校验。 |
| `data_consistency_checked` | 已完成数据一致性校验。 |
| `resource_risk_checked` | 已完成资源风险检查。 |
| `web_evidence_checked_if_needed` | 已按需查询外部网页证据。 |
| `passed` | 校验通过。 |
| `failed` | 存在 error，禁止进入运行阶段。 |
| `needs_confirmation` | 仅存在需要用户确认的 warning。 |
| `handoff_to_wrf-execution` | 已交接给 WRF 运行阶段。 |
| `return_to_generation` | 返回 namelist 生成阶段修正。 |

## 失败返回

校验失败时返回：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_namelist_validation",
  "errors": [
    {
      "code": "TIME_STEP_TOO_LARGE",
      "message": "time_step=180 对 dx=1000m 过大。",
      "field": "time_step",
      "current_value": 180,
      "suggested_fix": {
        "time_step": 6
      },
      "severity": "error"
    }
  ],
  "allowed_next_stage": null,
  "recommended_next_stage": "wrf-namelist-generation"
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `artifact_missing` | namelist artifact 不存在或不完整。 |
| `parse_failed` | namelist 文件无法解析。 |
| `schema_validation_failed` | 结构字段或类型不合法。 |
| `rule_validation_failed` | 违反 WRF 硬规则。 |
| `data_consistency_failed` | namelist 与数据 artifact 不一致。 |
| `resource_risk_needs_confirmation` | 资源风险需要用户确认。 |
| `web_evidence_conflict` | 外部网页证据与本地规则存在冲突，需要人工审查。 |

## 与后续阶段的交接

交给 `wrf-execution` 时，需要提供：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_execution",
  "namelist_artifact": {
    "artifact_id": "wrf_namelist_chengdu_heat_202407_v1",
    "type": "wrf_namelist",
    "status": "available"
  },
  "validation_artifact": {
    "artifact_id": "wrf_namelist_validation_v1",
    "type": "wrf_namelist_validation",
    "status": "passed"
  },
  "warnings": [],
  "approved_warnings": []
}
```

后续 `wrf-execution` 不应跳过 validation artifact。

## 当前阶段结论

`wrf-namelist-validation` 是 WRF 运行前的硬 gate。

一句话定义：

```text
wrf-namelist-validation = 对已生成的 WRF namelist artifact 执行程序化、规则化、可追踪的运行前校验。
```

当前规划只定义目标架构，不表示已经实现。
