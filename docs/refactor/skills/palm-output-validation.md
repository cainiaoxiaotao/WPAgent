# palm-output-validation Skill 规划

## 当前定位

`palm-output-validation` 是 `palm-output-collection` 之后的 PALM 结果质量检查阶段。

它负责检查 PALM 输出完整性、变量、时间维度、建筑和风场等关键结果是否满足用户目标。如果不合适，应进入 `palm-diagnosis-and-repair`。

## 类型定义

```text
Skill：palm-output-validation
Capability：palm_output_validation
主要 Tools：palm_control、artifact_control、case_control、plan_control、knowledge_control、simulation_status
核心 action：palm_control(action="validate_output")
运行位置：palm-output-collection 之后，visualization-and-reporting 或 palm-diagnosis-and-repair 之前
```

## 目标

```text
确认 PALM 输出 artifact 在完整性、变量、时间、空间和基础物理合理性上满足用户目标。
```

具体目标：

- 检查 PALM 输出文件可读。
- 检查时间维度和变量。
- 检查建筑、地表、风场、温度等关键字段。
- 检查输出是否覆盖用户目标区域和时间。
- 生成 validation artifact。
- 决定进入可视化，或进入诊断修复。

## L1 / L2 / L3 分级验证

PALM 输出验证应和 WRF 一样采用 L1 / L2 / L3 gate。

### L1：数据完整性验证

检查内容：

- PALM 输出目录和 manifest 存在。
- 必需 NetCDF 文件可读。
- `RUN_CONTROL`、`palm_stdout.log`、错误日志等关键日志存在。
- 输出变量、维度、时间轴、坐标轴存在。
- 文件大小、checksum、下载状态和 artifact 登记一致。
- 关键变量不存在全 NaN、全 0 或明显缺测。

L1 不通过时，不进入 L2，直接进入 `palm-diagnosis-and-repair`。

### L2：物理合理性验证

检查内容：

- 风速、风向、温度、湍流量、通量、地表变量在合理范围内。
- 近地层廓线、边界层高度、城市热环境指标没有明显非物理跳变。
- 建筑区、地表类型、边界条件对结果的影响没有明显错位。
- 输出覆盖 `target_area` A 和 `target_time` B。

L2 结果分为：

```text
plausible
questionable
implausible
```

`implausible` 不能进入可视化，应进入 `palm-diagnosis-and-repair`。

### L3：交叉验证

PALM 默认 L3 至少支持：

| 类型 | 含义 |
|---|---|
| `palm_vs_wrf` | PALM 边界、背景风场、温度场与通过验证的 WRF 输出对比。 |
| `palm_vs_observation` | 与站点、雷达、风廓线或用户上传观测对比。 |
| `palm_vs_custom_reference` | 与用户指定参考数据对比。 |

缺少必要参考数据时，应返回：

```text
needs_reference_data
```

并推荐回到 `data-preparation` 获取 reference artifact。

PALM 输出只有通过 L1、L2、L3 后，才能进入 `visualization-and-reporting`。

## Driver Lineage Validation

PALM 输出验证必须检查结果与上游 driver artifact 的 lineage 是否一致。否则即使 NetCDF 文件本身完整，也不能判定为可信结果。

检查内容：

- PALM output manifest 必须引用 `palm_driver_generation_manifest_id`。
- `static_driver_artifact_id` 和 `dynamic_driver_artifact_id` 必须存在，且 contract version 为 `palm_driver_contract_v1`。
- static driver artifact 和 dynamic driver artifact 的 `validation_status` 必须为 passed。
- dynamic driver artifact 的 `source_wrf_run_id` 必须对应已通过 `wrf-output-validation` 的 WRF run。
- PALM namelist artifact 引用的 driver artifact id 必须与 PALM output manifest 中记录的一致。
- PALM 输出覆盖范围和时间范围必须与 driver contract 中的 C_palm / D_palm 一致，并覆盖用户目标 A / B。
- 如果存在多个 retry attempt，必须确认输出来自当前有效 attempt，而不是旧 attempt 的残留文件。

lineage 不通过时，返回：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_output_validation",
  "error_type": "driver_lineage_mismatch",
  "message": "PALM output 引用的 dynamic driver artifact 与当前 PALM namelist 不一致。",
  "recommended_next_stage": "palm-diagnosis-and-repair"
}
```

## Stage Issue Registry Precheck

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-output-validation
```

用途：

- 将历史上确认过的 L1 / L2 / L3 失败模式加入检查重点。
- 对特定 PALM 变量、区域、driver、输出频率或参考数据源的已知问题生成 validation warning。
- registry 不能替代 NetCDF 读取、数值检查、覆盖检查和 L3 交叉验证。

## 输出

```json
{
  "status": "passed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_output_validation",
  "validation_artifact": {
    "artifact_id": "palm_output_validation_v1",
    "status": "available"
  },
  "next_stage": "visualization-and-reporting"
}
```

不合格：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_output_validation",
  "errors": [
    {
      "code": "WIND_FIELD_ABNORMAL",
      "message": "目标区域风速场存在异常缺测或非物理值。"
    }
  ],
  "recommended_next_stage": "palm-diagnosis-and-repair"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_output_validation/
  __init__.py
  engine.py
  models.py
  artifact_reader.py
  netcdf_inspector.py
  variable_validator.py
  time_coverage_validator.py
  spatial_consistency_checker.py
  driver_lineage_validator.py
  physical_range_checker.py
  objective_checker.py
  validation_reporter.py
  artifact_registrar.py
  config/
    required_variables.yaml
    driver_lineage_rules.yaml
    physical_ranges.yaml
    objective_requirements.yaml
  schemas/
    palm_output_validation_request.schema.json
    palm_output_metrics.schema.json
    palm_output_validation_result.schema.json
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

默认不启用 `web_control`。

## 当前阶段结论

```text
palm-output-validation = 判断 PALM 输出是否完整、可信，并决定进入可视化还是修复重试。
```

当前规划只定义目标架构，不表示已经实现。
