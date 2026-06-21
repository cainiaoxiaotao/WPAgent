# palm-driver-generation Skill 规划

## 当前定位

`palm-driver-generation` 是 WRF 输出通过验证后、PALM namelist 生成前的上层编排阶段。

它不直接绑定某一个中间软件，而是负责选择和编排 PALM driver 生成 backend，统一 static driver artifact 和 dynamic driver artifact 的 contract，并确认两个 driver artifact 都满足后续 PALM 阶段要求。

## Skill 计数口径

WPAgent 目标架构的顶层 Skill 总数按 21 个统计。

`palmpy-workflow` 和 `wrf4palm-workflow` 不计入顶层 Skill 总数，它们是 `palm-driver-generation` 下的 backend 子类：

```text
palm-driver-generation
  ├─ palmpy-workflow      # static-driver-generation backend
  └─ wrf4palm-workflow    # dynamic-driver-generation backend
```

因此，虽然文档上保留独立 backend 文件以描述具体软件执行细节，但架构统计时应按：

```text
1 个顶层 Skill：palm-driver-generation
2 个 backend 子类：palmpy-workflow、wrf4palm-workflow
```

而不是把三者都计为顶层 Skill。

当前默认 backend chain：

```text
static-driver-generation  → palmpy-workflow
dynamic-driver-generation → wrf4palm-workflow
```

未来可以扩展为：

```text
static-driver-generation  → palmpy-workflow / sandypalm-static-workflow / custom-static-workflow
dynamic-driver-generation → wrf4palm-workflow / sandypalm-dynamic-workflow / custom-dynamic-workflow
```

## 类型定义

```text
顶层 Skill：palm-driver-generation
Capability：palm_driver_generation
主要 Tools：palm_control、artifact_control、case_control、plan_control、knowledge_control、simulation_status
核心 action：palm_control(action="generate_palm_drivers")
运行位置：wrf-output-validation 通过之后，palm-namelist-generation 之前
```

## 目标

```text
选择并编排 PALM driver backend，生成通过统一 contract 验证的 static driver artifact 和 dynamic driver artifact。
```

具体目标：

- 读取 case、plan、WRF output validation artifact、数据 artifact 和 backend 偏好。
- 判断本 case 是否需要 static driver artifact、dynamic driver artifact，或两者都需要。
- 选择 static driver backend 和 dynamic driver backend。
- 调用对应 backend workflow，例如 `palmpy-workflow`、`wrf4palm-workflow`、未来的 `sandypalm-workflow`。
- 要求 backend 输出统一 driver artifact contract。
- 校验 static driver artifact 和 dynamic driver artifact 的覆盖范围、时间范围、变量、provenance 和 validation 状态。
- 生成 driver generation manifest。
- 交接给 `palm-namelist-generation`。

## 不负责的内容

- 不直接实现 PALMPY、WRF4PALM 或 SandyPALM 的内部运行逻辑。
- 不生成 PALM namelist。
- 不运行 PALM。
- 不验证 PALM 最终输出。
- 不修改 WRF 输出。

具体软件执行由 backend Skill 负责。

## Backend 抽象

`palm-driver-generation` 将 WRF→PALM 中间软件抽象为 backend。

| 抽象能力 | 当前默认 backend | 未来可扩展 backend |
|---|---|---|
| `static-driver-generation` | `palmpy-workflow` | `sandypalm-static-workflow`、`custom-static-workflow` |
| `dynamic-driver-generation` | `wrf4palm-workflow` | `sandypalm-dynamic-workflow`、`custom-dynamic-workflow` |

backend 选择原则：

- 用户明确指定的软件优先。
- 软件可用性和环境检查必须通过。
- 输入数据必须满足 backend 要求。
- backend 必须声明自己能输出统一 contract。
- 如果多个 backend 可用，优先选择项目配置中的默认 backend。

示例 backend selection：

```json
{
  "static_driver_backend": {
    "name": "palmpy",
    "skill": "palmpy-workflow",
    "reason": "当前项目默认使用 PALMPY 生成 static driver artifact。"
  },
  "dynamic_driver_backend": {
    "name": "wrf4palm",
    "skill": "wrf4palm-workflow",
    "reason": "当前项目默认使用 WRF4PALM 从 WRF 输出生成 dynamic driver artifact。"
  }
}
```

## 统一 Driver Artifact Contract

后续 `palm-namelist-generation` 不应关心 driver 来自 PALMPY、WRF4PALM、SandyPALM 还是自定义软件，只应依赖统一 contract。

### Static Driver Contract

```json
{
  "contract_version": "palm_driver_contract_v1",
  "driver_type": "static_driver",
  "backend": "palmpy",
  "artifact_id": "palm_static_driver_v1",
  "status": "available",
  "validation_status": "passed",
  "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/drivers/static/palm_static_driver_v1/",
  "coverage": {
    "target_area_id": "A",
    "palm_simulation_domain_id": "C_palm",
    "covers_target_area": true
  },
  "grid": {
    "dx_m": 10,
    "dy_m": 10,
    "projection": "..."
  },
  "required_variables": {
    "buildings": "present",
    "terrain": "present",
    "landuse": "present"
  },
  "provenance_artifact_id": "palm_static_driver_provenance_v1"
}
```

### Dynamic Driver Contract

```json
{
  "contract_version": "palm_driver_contract_v1",
  "driver_type": "dynamic_driver",
  "backend": "wrf4palm",
  "artifact_id": "palm_dynamic_driver_v1",
  "status": "available",
  "validation_status": "passed",
  "source_wrf_run_id": "wrf_run_001_20260618T183000",
  "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/drivers/dynamic/palm_dynamic_driver_v1/",
  "coverage": {
    "target_area_id": "A",
    "target_time_id": "B",
    "palm_simulation_domain_id": "C_palm",
    "palm_simulation_time_id": "D_palm",
    "covers_target_area": true,
    "covers_target_time": true
  },
  "required_variables": {
    "wind": "present",
    "temperature": "present",
    "humidity": "present",
    "pressure": "present"
  },
  "provenance_artifact_id": "palm_dynamic_driver_provenance_v1"
}
```

## Target / Simulation 范围

本阶段继承全局 A / B / C / D 规则：

| 字段 | 含义 |
|---|---|
| `target_area` A | 用户真正关心的 PALM 分析区域。 |
| `target_time` B | 用户真正关心的 PALM 分析时间。 |
| `palm_simulation_domain` C_palm | PALM driver 实际覆盖区域，必须覆盖 A。 |
| `palm_simulation_time` D_palm | dynamic driver 实际覆盖时间，必须覆盖 B。 |

规则：

- static driver 必须覆盖 C_palm，且 C_palm 覆盖 A。
- dynamic driver artifact 必须覆盖 C_palm 和 D_palm，且 D_palm 覆盖 B。
- 如果任何 backend 不能满足覆盖要求，本阶段不能进入 `palm-namelist-generation`。
- 扩大 C_palm 或延长 D_palm 必须由上游 planning 或 diagnosis 给出原因，本阶段只负责执行和校验。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "palm_driver_generation",
  "wrf_output_validation": {
    "artifact_id": "wrf_output_validation_v1",
    "status": "passed"
  },
  "wrf_output_artifacts": [
    {
      "artifact_id": "wrfout_d03_v1",
      "type": "wrfout",
      "status": "available"
    }
  ],
  "data_artifacts": [
    {
      "type": "building",
      "status": "available"
    },
    {
      "type": "landuse",
      "status": "available"
    },
    {
      "type": "geography",
      "status": "available"
    }
  ],
  "backend_preferences": {
    "static_driver_backend": "palmpy",
    "dynamic_driver_backend": "wrf4palm"
  }
}
```

## Stage Issue Registry Precheck

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-driver-generation
```

用途：

- 在 backend 选择前识别已知的软件版本、环境依赖、输入数据和 contract 失败模式。
- 对 static driver artifact、dynamic driver artifact 的常见覆盖错误、变量缺失、坐标不一致和时间不连续问题生成 precheck warning。
- 将 confirmed 经验传递给 backend 子类，例如 `palmpy-workflow` 或 `wrf4palm-workflow` 的 preflight 阶段。
- registry 只能提供风险提示和修复建议，不能替代 backend 可用性检查、输入文件读取和 driver contract validator。

## 输出

成功：

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_driver_generation",
  "backend_chain": {
    "static_driver_backend": "palmpy",
    "dynamic_driver_backend": "wrf4palm"
  },
  "driver_artifacts": [
    {
      "artifact_id": "palm_static_driver_v1",
      "driver_type": "static_driver",
      "backend": "palmpy",
      "validation_status": "passed"
    },
    {
      "artifact_id": "palm_dynamic_driver_v1",
      "driver_type": "dynamic_driver",
      "backend": "wrf4palm",
      "validation_status": "passed"
    }
  ],
  "manifest_artifact": {
    "artifact_id": "palm_driver_generation_manifest_v1",
    "type": "palm_driver_generation_manifest",
    "status": "available"
  },
  "next_stage": "palm-namelist-generation"
}
```

部分成功：

```json
{
  "status": "partial_success",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_driver_generation",
  "completed_driver_artifacts": [
    {
      "artifact_id": "palm_static_driver_v1",
      "driver_type": "static_driver",
      "backend": "palmpy",
      "validation_status": "passed"
    }
  ],
  "failed_driver_type": "dynamic_driver",
  "failed_backend": "wrf4palm",
  "retry_policy": {
    "rerun_completed_drivers": false,
    "retry_from_backend": "wrf4palm-workflow"
  },
  "recommended_next_stage": "palm-diagnosis-and-repair"
}
```

部分成功不等于可进入 `palm-namelist-generation`。只有 static driver artifact 和 dynamic driver artifact 的必需 contract 全部通过后，才能向下游交接。

backend 不可用：

```json
{
  "status": "blocked",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_driver_generation",
  "error_type": "backend_unavailable",
  "backend": "sandypalm",
  "message": "用户指定 SandyPALM，但当前环境未配置该 backend。",
  "available_backends": ["palmpy", "wrf4palm"],
  "recommended_action": "select_available_backend_or_configure_backend"
}
```

driver contract 不通过：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_driver_generation",
  "error_type": "driver_contract_validation_failed",
  "failed_driver_type": "static_driver",
  "backend": "palmpy",
  "message": "static driver 未覆盖 target_area A。",
  "recommended_next_stage": "palm-diagnosis-and-repair"
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/palm_driver_generation/
  __init__.py
  engine.py
  models.py
  backend_selector.py
  backend_registry.py
  contract_validator.py
  partial_result_manager.py
  driver_manifest_builder.py
  artifact_registrar.py
  state_updater.py
  config/
    backend_registry.yaml
    default_backend_chain.yaml
    driver_contract.yaml
    validation_policy.yaml
  schemas/
    palm_driver_generation_request.schema.json
    palm_driver_backend.schema.json
    palm_driver_contract.schema.json
    palm_driver_generation_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 编排 backend 选择、backend workflow 调用、contract 校验和结果交接。 |
| `backend_selector.py` | 根据用户偏好、项目配置、软件可用性和输入条件选择 backend。 |
| `backend_registry.py` | 维护 PALMPY、WRF4PALM、SandyPALM 等 backend 元数据。 |
| `contract_validator.py` | 校验 backend 输出是否满足统一 driver artifact contract。 |
| `partial_result_manager.py` | 记录已成功的 driver artifact，判断 retry 时是否可以复用，避免无意义重跑。 |
| `driver_manifest_builder.py` | 汇总 static / dynamic driver artifact、backend、provenance、coverage 和 validation 状态。 |
| `artifact_registrar.py` | 登记 driver generation manifest。 |
| `state_updater.py` | 更新 case 和 plan 的 driver generation 状态。 |

## Backend Registry

backend registry 应声明每个 backend 的能力，而不是让后续阶段猜测。

示例：

```yaml
backends:
  palmpy:
    skill: palmpy-workflow
    driver_types:
      - static_driver
    status: available
    required_inputs:
      - building
      - landuse
      - geography
    output_contract: palm_driver_contract_v1

  wrf4palm:
    skill: wrf4palm-workflow
    driver_types:
      - dynamic_driver
    status: available
    required_inputs:
      - validated_wrfout
      - static_driver
    output_contract: palm_driver_contract_v1

  sandypalm:
    skill: sandypalm-workflow
    driver_types:
      - static_driver
      - dynamic_driver
    status: future
    required_inputs:
      - validated_wrfout
      - building
      - landuse
      - geography
    output_contract: palm_driver_contract_v1
```

## Tool 使用原则

```text
palm_control
artifact_control
case_control
plan_control
knowledge_control
simulation_status
```

目标 action：

```text
palm_control: generate_palm_drivers、select_driver_backend、validate_driver_contract
artifact_control: read_artifact、register_artifact、verify_artifact
plan_control: update_stage、create_child_stage、mark_backend_completed
```

默认不启用 `web_control`。未知 backend 行为、版本兼容和外部资料查询应交给 `palm-diagnosis-and-repair`。

## 状态流转

```text
new_stage
  ↓
context_loaded
  ↓
backend_selected
  ↓
static_backend_completed
  ↓
dynamic_backend_completed
  ↓
driver_contracts_validated
  ↓
manifest_registered
  ↓
handoff_to_palm-namelist-generation
```

失败状态：

```text
backend_unavailable
backend_failed
partial_success
static_backend_failed
dynamic_backend_failed
driver_contract_validation_failed
missing_required_driver
```

## Retry 边界

`palm-driver-generation` 可以在一次任务内部重试 backend，但重试范围必须严格受限：

- 已完成且 contract 通过的 driver artifact 默认复用，不因另一个 backend 失败而重跑。
- 如果 `palm_simulation_domain` C_palm、网格、建筑、地形或 landuse 数据改变，static driver artifact 必须失效并重建。
- 如果 WRF 输出、`source_wrf_run_id`、C_palm、`palm_simulation_time` D_palm 或 static driver artifact 改变，dynamic driver artifact 必须失效并重建。
- 替换 backend 后，必须重新执行统一 driver artifact contract validation。
- 本阶段不能重新规划用户目标 A / B，也不能自行扩大 C_palm / D_palm；这类改变只能来自 `simulation-planning` 或 `palm-diagnosis-and-repair` 的明确修复决策。

## 与 backend Skill 的关系

`palm-driver-generation` 是上层 Skill，`palmpy-workflow`、`wrf4palm-workflow` 和未来的 `sandypalm-workflow` 是 backend Skill。

边界：

- 上层负责选择 backend、定义 contract、校验最终 driver 是否可交接。
- backend 负责具体软件的配置、运行、输出收集和 backend 内部验证。
- backend 不直接决定是否进入 `palm-namelist-generation`，只返回自己的 driver artifact 和 validation result。
- 只有上层确认所有必需 driver contract 通过后，才允许进入 `palm-namelist-generation`。

## 当前阶段结论

```text
palm-driver-generation = WRF→PALM 中间软件的上层编排和统一 contract 层。
```

当前默认采用 `palmpy-workflow` 生成 static driver artifact，`wrf4palm-workflow` 生成 dynamic driver artifact。未来新增 SandyPALM 或其它中间软件时，应实现同一 backend registry 和 driver artifact contract。

当前规划只定义目标架构，不表示已经实现。
