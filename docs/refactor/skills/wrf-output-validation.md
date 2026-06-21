# wrf-output-validation Skill 规划

## 当前定位

`wrf-output-validation` 是 `wrf-output-collection` 之后的 WRF 输出质量检查阶段。

它负责确认 WRF 输出是否完整、可读、变量齐全、时间维度正确，并进行基础物理合理性检查和交叉验证。它决定 WRF 结果是否可以进入 PALM 流程，还是需要诊断和重试。

目标架构应继承当前项目已经形成的 L1 / L2 / L3 分级验证体系：

```text
L1：数据完整性验证
L2：物理合理性验证
L3：交叉验证
```

WRF 输出必须通过 L1、L2、L3 三层 gate 后，才能进入 `palm-driver-generation`。这是 WRF→PALM 链路的核心质量门。

## 类型定义

```text
Skill：wrf-output-validation
Capability：wrf_output_validation
主要 Tools：wrf_control、artifact_control、case_control、plan_control、knowledge_control、simulation_status
核心 action：wrf_control(action="validate_output")
运行位置：wrf-output-collection 之后，palm-driver-generation 或 wrf-diagnosis-and-repair 之前
```

## 目标

```text
确认 WRF 输出 artifact 在文件完整性、变量、时间、空间和基础物理值上满足后续使用要求。
```

具体目标：

- 读取 WRF output artifact。
- 检查 NetCDF 文件可打开。
- 检查时间维度、domain、变量清单。
- 检查 T2、U10、V10、PBLH、RH、RAIN 等基础变量范围。
- 执行 L1 数据完整性验证。
- 执行 L2 物理合理性验证。
- 执行 L3 交叉验证。
- 检查输出时间覆盖 case 要求。
- 检查 PALM 后续所需变量是否存在。
- 生成 validation artifact。
- 决定进入 `palm-driver-generation`，或进入 `wrf-diagnosis-and-repair`。

## 不负责的内容

- 不下载输出。
- 不修改 namelist。
- 不重跑 WRF。
- 不生成 PALM driver。
- 不绘最终图。

## L1 / L2 / L3 分级验证

`wrf-output-validation` 必须显式包含三层验证。

### L1：数据完整性验证

目标：

```text
确认 WRF 输出文件存在、非空、结构有效、维度稳定，并且日志中没有明显异常信号。
```

L1 分为 remote 和 local 两类检查。

Remote L1 检查发生在远程或运行目录侧，适合在大文件下载前执行：

| 检查项 | 含义 |
|---|---|
| `files_exist` | 检查 `wrfout_d0*_*` 等关键文件是否存在。 |
| `files_not_empty` | 检查文件非空。 |
| `size_consistency` | 检查同域或同类文件大小是否明显异常。 |
| `netcdf_structure` | 使用 `ncdump -h` 或等价方式检查 NetCDF 结构。 |
| `netcdf_dims_stable` | 检查不同时间步或同类文件维度是否稳定。 |
| `wrf_log_signal` | 检查 `rsl.error.0000`、`rsl.out.0000` 中的 CFL、NaN、FATAL 等异常信号。 |

Local L1 检查发生在文件下载并登记为 artifact 之后：

| 检查项 | 含义 |
|---|---|
| `xarray_open` | 本地可以用 xarray 打开 NetCDF。 |
| `vars_present` | 关键变量存在。 |
| `no_nan` | 关键变量无 NaN / Inf。 |
| `not_all_zero` | 关键变量不应全零，避免静默崩溃。 |

L1 门控规则：

```text
L1 remote 不通过：不应下载大文件，应进入 wrf-diagnosis-and-repair。
L1 local 不通过：不应进入 L2，应进入 wrf-diagnosis-and-repair。
```

### L2：物理合理性验证

目标：

```text
确认已下载 WRF 输出在基础物理规律上合理。
```

L2 在本地执行，读取已下载的 NetCDF artifact。

检查项：

| 检查项 | 含义 |
|---|---|
| `profiles` | 垂直剖面检查，例如温度递减率、位温梯度、风速剖面。 |
| `fluxes` | 地表通量方向和量级检查，例如 HFX。 |
| `turbulence` | 湍流量级检查，例如 TKE 或相关字段。 |

L2 结果分三级：

| 结果 | 含义 | 是否阻断 |
|---|---|---|
| `plausible` | 符合物理预期 | 不阻断 |
| `questionable` | 存在偏离，但可能有合理原因 | 需要 warning 或用户确认 |
| `implausible` | 违反基本物理规律 | 阻断 |

L2 门控规则：

```text
L2 全部 plausible：可以进入 L3。
L2 有 questionable：可进入 needs_confirmation 或带 warning 继续。
L2 有 implausible：不能进入 L3，应进入 wrf-diagnosis-and-repair。
```

### L3：交叉验证

目标：

```text
将 WRF 输出与独立参考数据对比，确认模拟结果不是只在文件层面可读，而是在关键变量上可信。
```

L3 在本地执行，依赖已下载 WRF 输出和外部参考数据 artifact。

检查类型：

| 类型 | 含义 |
|---|---|
| `era5` | WRF 与 ERA5 再分析资料对比。 |
| `radar` | WRF 与雷达观测，例如 CDWL 风廓线对比。 |
| `custom` | 用户自定义验证数据或脚本结果。 |

WRF 默认 L3 应至少支持：

| 检查项 | 含义 |
|---|---|
| `surface_temperature` | `T2` vs ERA5 `t2m`，计算 MAE、RMSE、bias、correlation。 |
| `surface_wind` | `U10` / `V10` vs ERA5 `u10` / `v10`，检查风速风向误差。 |
| `wind_profiles` | WRF 风廓线 vs ERA5 压力层风或雷达风廓线。 |
| `radar_wind` | WRF vs 雷达观测风速、风向、u、v 分量。 |

L3 门控规则：

```text
L3 通过：允许进入 palm-driver-generation。
L3 缺少必要参考数据：应返回 needs_reference_data，不应假装通过。
L3 不通过：进入 wrf-diagnosis-and-repair 或 wrf-retry-management。
```

对于 WRF→PALM，L3 是强制 gate。没有通过 L3 的 WRF 输出不能进入 `palm-driver-generation`，也不能调用其下的任何 driver backend。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_output_validation",
  "wrf_output_artifacts": [
    {
      "artifact_id": "wrfout_d03_v1",
      "type": "wrfout",
      "domain": "d03",
      "status": "available"
    }
  ],
  "reference_artifacts": [
    {
      "artifact_id": "era5_surface_v1",
      "type": "era5_surface",
      "status": "available"
    },
    {
      "artifact_id": "era5_pressure_v1",
      "type": "era5_pressure_level",
      "status": "available"
    }
  ]
}
```

## 输出

通过：

```json
{
  "status": "passed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_output_validation",
  "validation_artifact": {
    "artifact_id": "wrf_output_validation_v1",
    "type": "wrf_output_validation",
    "status": "available"
  },
  "metrics_summary": {
    "time_steps": 49,
    "domains": ["d01", "d02", "d03"],
    "required_variables_present": true,
    "l1": "passed",
    "l2": "plausible",
    "l3": "passed"
  },
  "validation_levels": {
    "l1": {
      "status": "passed",
      "checks": ["files_exist", "netcdf_structure", "xarray_open", "vars_present"]
    },
    "l2": {
      "status": "passed",
      "plausibility": "plausible",
      "checks": ["profiles", "fluxes", "turbulence"]
    },
    "l3": {
      "status": "passed",
      "check_type": "era5",
      "checks": ["surface_temperature", "surface_wind", "wind_profiles"]
    }
  },
  "warnings": [],
  "next_stage": "palm-driver-generation"
}
```

不合格：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_output_validation",
  "errors": [
    {
      "code": "MISSING_REQUIRED_VARIABLE",
      "field": "PBLH",
      "message": "PALM 后续流程需要 PBLH，但 wrfout 中未找到该变量。"
    }
  ],
  "failed_level": "L1",
  "recommended_next_stage": "wrf-diagnosis-and-repair"
}
```

缺少 L3 参考数据：

```json
{
  "status": "needs_reference_data",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_output_validation",
  "missing_reference_data": [
    {
      "type": "era5_pressure_level",
      "purpose": "wind_profiles",
      "message": "L3 风廓线交叉验证需要 ERA5 3D 气压层风场。"
    }
  ],
  "allowed_next_stage": null,
  "recommended_next_stage": "data-preparation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/wrf_output_validation/
  __init__.py
  engine.py
  models.py
  artifact_reader.py
  netcdf_inspector.py
  l1_integrity_validator.py
  l2_physics_validator.py
  l3_cross_validator.py
  variable_validator.py
  time_coverage_validator.py
  physical_range_checker.py
  reference_data_resolver.py
  palm_requirement_checker.py
  validation_reporter.py
  artifact_registrar.py
  config/
    l1_checks.yaml
    l2_checks.yaml
    l3_checks.yaml
    required_variables.yaml
    physical_ranges.yaml
    cross_validation_thresholds.yaml
    palm_requirements.yaml
    validation_policy.yaml
  schemas/
    wrf_output_validation_request.schema.json
    wrf_l1_validation.schema.json
    wrf_l2_validation.schema.json
    wrf_l3_validation.schema.json
    wrf_output_metrics.schema.json
    wrf_output_validation_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `l1_integrity_validator.py` | 执行 remote / local 数据完整性验证。 |
| `l2_physics_validator.py` | 执行 profiles、fluxes、turbulence 等物理合理性验证。 |
| `l3_cross_validator.py` | 执行 WRF vs ERA5、WRF vs radar、custom 等交叉验证。 |
| `reference_data_resolver.py` | 解析 L3 所需 ERA5、雷达或自定义参考数据 artifact。 |
| `validation_reporter.py` | 汇总 L1 / L2 / L3 结果，生成最终 gate 判定。 |

## Tool 使用原则

```text
wrf_control
artifact_control
case_control
plan_control
knowledge_control
simulation_status
```

目标 action：

```text
wrf_control: validate_output、validate_output_l1、validate_output_l2、validate_output_l3、inspect_wrfout、extract_output_metrics
artifact_control: read_artifact、register_artifact
```

默认不启用 `web_control`。

## Stage Issue Registry Precheck

阶段开始前应读取 WRF issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes wrf-output-validation
```

用途：

- 将历史上确认过的 L1 / L2 / L3 失败模式加入检查重点。
- 对特定区域、季节、变量或参考数据源的已知问题生成 validation warning。
- registry 不能替代 NetCDF 读取、数值检查、覆盖检查和 L3 交叉验证。

`wrf_control(action="validate_output")` 应作为总入口，内部按门控顺序执行：

```text
L1 remote
  ↓
L1 local
  ↓
L2 physics
  ↓
L3 cross validation
```

必要时也可以暴露细分 action 供 UI 或调试使用，但最终 gate 应以总 validation result 为准。

## LLM 使用原则

LLM 可以解释 validation issue 和 warning，但不能判断文件是否可读、变量是否存在、数值是否合理，也不能把 L1 / L2 / L3 的失败结果改成通过。

## Reference Data 使用原则

L3 交叉验证依赖参考数据 artifact。

WRF 默认参考数据：

| 参考数据 | 用途 |
|---|---|
| ERA5 2D surface | T2、U10、V10 等近地面变量交叉验证。 |
| ERA5 3D pressure level | 风廓线交叉验证。 |
| Radar / CDWL | 站点风廓线、风速、风向、u/v 分量验证。 |
| Custom reference | 用户自定义验证。 |

缺少 L3 必需参考数据时，不能跳过 L3 直接进入 PALM，应返回 `needs_reference_data`，并推荐回到 `data-preparation` 获取参考数据。

## 状态流转

```text
new_stage
  ↓
artifacts_loaded
  ↓
l1_remote_checked
  ↓
l1_local_checked
  ↓
l2_physics_checked
  ↓
l3_reference_resolved
  ↓
l3_cross_checked
  ↓
palm_requirements_checked
  ↓
passed / failed / needs_confirmation
```

门控流转：

```text
L1 failed → wrf-diagnosis-and-repair
L2 implausible → wrf-diagnosis-and-repair
L2 questionable → needs_confirmation 或 warning
L3 missing reference → data-preparation
L3 failed → wrf-diagnosis-and-repair
L1 + L2 + L3 passed → palm-driver-generation
```

## 当前阶段结论

```text
wrf-output-validation = 判断 WRF 输出是否足够完整和可信，能否进入 PALM 衔接流程。
```

当前规划只定义目标架构，不表示已经实现。
