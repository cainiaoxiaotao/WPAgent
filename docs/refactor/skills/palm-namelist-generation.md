# palm-namelist-generation Skill 规划

## 当前定位

`palm-namelist-generation` 是 `palm-driver-generation` 之后、`palm-namelist-validation` 之前的阶段。

它负责根据 case、`palm-driver-generation` 交付的 static / dynamic driver artifact、PALM 目标区域和用户目标，生成可解释、可追踪、可校验的 PALM namelist。

在模块化 WRF→PALM 设计中，本阶段不应直接依赖 PALMPY 或 WRF4PALM 的私有输出格式，而应依赖 `palm-driver-generation` 交付的统一 driver artifact contract。

## 类型定义

```text
Skill：palm-namelist-generation
Capability：palm_namelist_generation
主要 Tools：palm_control、case_control、plan_control、knowledge_control、artifact_control、simulation_status
核心 action：palm_control(action="generate_namelist")
运行位置：palm-driver-generation 之后，palm-namelist-validation 之前
```

## 目标

```text
生成符合 PALM 输入、网格、时间、物理过程和输出要求的 namelist 配置，并记录参数来源。
```

具体目标：

- 读取 case 中 PALM 目标、分辨率、输出需求。
- 读取通过 `palm-driver-generation` contract validation 的 static driver artifact 和 dynamic driver artifact。
- 检查 driver contract version、backend、coverage、validation_status 和 provenance。
- 推荐 PALM 网格、运行时间、输出变量和物理开关。
- 应用 PALM 固定格式和硬规则。
- 查询本地知识和历史案例。
- 生成 PALM namelist。
- 写入 parameter provenance。
- 登记 namelist artifact。
- 交接给 `palm-namelist-validation`。

## 不负责的内容

- 不运行 PALM。
- 不运行任何 WRF→PALM driver backend，例如 PALMPY、WRF4PALM、SandyPALM 或 custom backend。
- 不验证 PALM 输出。
- 不诊断 PALM 日志。

## Target / Simulation 范围

本阶段必须区分：

| 字段 | 含义 |
|---|---|
| `target_area` A | 用户真正关心的 PALM 分析区域。 |
| `target_time` B | 用户真正关心的 PALM 分析时间。 |
| `palm_simulation_domain` C_palm | PALM 实际计算区域，必须覆盖 A。 |
| `palm_simulation_time` D_palm | PALM 实际运行时间，必须覆盖 B。 |

PALM 的计算域和运行时长可以因为 driver 边界、spin-up 或数值稳定性而大于用户目标，但不能小于 A / B。

如果需要扩大 C_palm 或延长 D_palm，本阶段只能根据上游计划、driver 约束或诊断建议执行；不能为了“看起来更稳”自行扩大计算量。

## Stage Issue Registry Precheck

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-namelist-generation
```

用途：

- 将历史上确认过的网格、driver、时间、输出变量、边界条件和资源问题提前转成生成约束。
- 对不稳定配置生成 warning / forbidden / suggested_fix。
- registry 只提供预防证据，不替代本阶段的规则引擎、模板渲染和 schema 校验。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "driver_generation_manifest": {
    "artifact_id": "palm_driver_generation_manifest_v1",
    "status": "available"
  },
  "static_driver": {
    "type": "palm_static_driver",
    "driver_type": "static_driver",
    "backend": "palmpy",
    "contract_version": "palm_driver_contract_v1",
    "validation_status": "passed",
    "status": "available"
  },
  "dynamic_driver": {
    "type": "palm_dynamic_driver",
    "driver_type": "dynamic_driver",
    "backend": "wrf4palm",
    "contract_version": "palm_driver_contract_v1",
    "validation_status": "passed",
    "status": "available"
  },
  "palm_target": {
    "dx_m": 10,
    "duration_hours": 24,
    "objectives": ["urban_heat", "wind_field"]
  }
}
```

## Driver Contract 使用原则

`palm-namelist-generation` 只接受满足以下条件的 driver：

```text
contract_version == palm_driver_contract_v1
status == available
validation_status == passed
coverage.covers_target_area == true
dynamic_driver.coverage.covers_target_time == true
```

如果 static driver artifact 或 dynamic driver artifact 不满足 contract，不能自行修补，也不能直接读取 backend 私有文件猜测参数，应返回：

```json
{
  "status": "blocked",
  "error_type": "driver_contract_not_passed",
  "recommended_next_stage": "palm-driver-generation"
}
```

这样未来从 PALMPY / WRF4PALM 切换到 SandyPALM 或其它 backend 时，本阶段不需要改变主逻辑。

## 输出

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_namelist_generation",
  "artifacts": [
    {
      "artifact_id": "palm_namelist_v1",
      "type": "palm_namelist",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/config/v1/",
      "status": "available"
    }
  ],
  "parameter_provenance": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/config/v1/parameter_provenance.json",
  "next_stage": "palm-namelist-validation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_namelist_generation/
  __init__.py
  engine.py
  models.py
  context_reader.py
  knowledge_retriever.py
  case_memory_retriever.py
  grid_recommender.py
  physics_recommender.py
  output_recommender.py
  rule_engine.py
  resource_estimator.py
  reflection_checker.py
  template_renderer.py
  artifact_registrar.py
  provenance_builder.py
  config/
    default_values.yaml
    generation_policy.yaml
    confidence_policy.yaml
  rules/
    grid_rules.yaml
    time_rules.yaml
    driver_contract_rules.yaml
    output_rules.yaml
    physics_rules.yaml
  strategies/
    urban_heat.yaml
    wind_field.yaml
    boundary_layer.yaml
  prompts/
    recommend_parameters.md
    reflect_config.md
    explain_decisions.md
  templates/
    palm_namelist.j2
  schemas/
    palm_namelist_request.schema.json
    palm_namelist_config.schema.json
    palm_namelist_result.schema.json
```

## Tool 使用原则

```text
palm_control
case_control
plan_control
knowledge_control
artifact_control
simulation_status
```

默认不启用 `web_control`。

## 当前阶段结论

```text
palm-namelist-generation = 根据 case、PALM drivers、知识、规则和经验生成可追踪 PALM namelist。
```

当前规划只定义目标架构，不表示已经实现。
