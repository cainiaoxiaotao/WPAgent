# palm-namelist-validation Skill 规划

## 当前定位

`palm-namelist-validation` 是 `palm-namelist-generation` 之后、`palm-execution` 之前的阶段。

它是 PALM 运行前的严格 gate，负责校验 PALM namelist 与 `palm-driver-generation` 交付的 static / dynamic driver artifact 是否满足统一 contract、网格、时间和输出一致性要求。

## 类型定义

```text
Skill：palm-namelist-validation
Capability：palm_namelist_validation
主要 Tools：palm_control、case_control、plan_control、artifact_control、knowledge_control、web_control、simulation_status
核心 action：palm_control(action="validate_namelist")
运行位置：palm-namelist-generation 之后，palm-execution 之前
```

## 目标

```text
确认 PALM namelist 和通过 contract validation 的 driver artifact 满足运行 PALM 的最低条件。
```

具体目标：

- 读取 PALM namelist artifact。
- 读取 static driver artifact 和 dynamic driver artifact。
- 校验两个 driver artifact 的 `contract_version`、`driver_type`、`backend`、`validation_status`、coverage 和 provenance。
- 校验文件存在、可读、格式正确。
- 校验网格维度、时间范围、边界条件一致。
- 校验输出变量和输出频率。
- 校验资源风险。
- 生成 validation artifact。
- 决定是否允许进入 `palm-execution`。

## 不负责的内容

- 不重新生成 namelist。
- 不运行 PALM。
- 不诊断运行日志。
- 不修改 driver artifact。
- 不直接读取 backend 私有文件绕过 driver contract。

## Stage Issue Registry Precheck

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-namelist-validation
```

用途：

- 对历史上反复出现的 namelist、driver contract、static / dynamic driver artifact、时间、网格和输出配置问题提前加入校验重点。
- 对已确认的严重问题生成 `warning` 或 `error` 候选，但最终 severity 仍由本阶段结构化规则决定。
- registry 不能覆盖本地硬规则，也不能把 error 降级为 warning。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "palm_namelist": {"artifact_id": "palm_namelist_v1", "status": "available"},
  "driver_generation_manifest": {
    "artifact_id": "palm_driver_generation_manifest_v1",
    "status": "available"
  },
  "static_driver": {
    "artifact_id": "palm_static_driver_v1",
    "driver_type": "static_driver",
    "contract_version": "palm_driver_contract_v1",
    "validation_status": "passed",
    "status": "available"
  },
  "dynamic_driver": {
    "artifact_id": "palm_dynamic_driver_v1",
    "driver_type": "dynamic_driver",
    "contract_version": "palm_driver_contract_v1",
    "validation_status": "passed",
    "status": "available"
  }
}
```

## Driver Contract 校验

`palm-namelist-validation` 必须把 driver contract 作为运行前硬 gate。

必须检查：

```text
static_driver.contract_version == palm_driver_contract_v1
static_driver.driver_type == static_driver
static_driver.validation_status == passed
static_driver.coverage.covers_target_area == true

dynamic_driver.contract_version == palm_driver_contract_v1
dynamic_driver.driver_type == dynamic_driver
dynamic_driver.validation_status == passed
dynamic_driver.coverage.covers_target_area == true
dynamic_driver.coverage.covers_target_time == true
```

如果 contract 不通过，应返回：

```json
{
  "status": "failed",
  "error_type": "driver_contract_invalid",
  "recommended_next_stage": "palm-driver-generation"
}
```

本阶段不应因为当前 backend 是 PALMPY 或 WRF4PALM 就使用 backend 私有字段放行。所有 backend 输出都必须先被归一化为统一 driver artifact contract。

## 输出

```json
{
  "status": "passed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_namelist_validation",
  "validation_artifact": {
    "artifact_id": "palm_namelist_validation_v1",
    "type": "palm_namelist_validation",
    "status": "available"
  },
  "allowed_next_stage": "palm-execution"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_namelist_validation/
  __init__.py
  engine.py
  models.py
  artifact_reader.py
  namelist_parser.py
  driver_inspector.py
  schema_validator.py
  rule_validator.py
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
    grid_rules.yaml
    driver_contract_rules.yaml
    driver_consistency_rules.yaml
    time_rules.yaml
    output_rules.yaml
  schemas/
    palm_namelist_validation_request.schema.json
    palm_validation_issue.schema.json
    palm_validation_result.schema.json
```

## web_control 使用原则

`web_control` 是独立工具，用于本地知识不足、版本相关行为不确定或用户要求外部资料时查询网页证据。它不直接决定 pass / fail。

校验依据优先级：

```text
结构化 rules > knowledge_control / case memory > web_control > LLM explanation
```

## Tool 使用原则

```text
palm_control
case_control
plan_control
artifact_control
knowledge_control
web_control
simulation_status
```

## 当前阶段结论

```text
palm-namelist-validation = 对 PALM namelist 和通过统一 contract 的 driver artifact 执行运行前严格校验。
```

当前规划只定义目标架构，不表示已经实现。
