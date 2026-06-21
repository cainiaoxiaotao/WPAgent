# data-preparation Skill 规划

## 当前定位

`data-preparation` 是 `simulation-planning` 之后、`wrf-namelist-generation` 之前的阶段。

它负责把 case 中定义的区域、时间、目标、workflow 和数据偏好，转换为后续 WRF/PALM 可使用的数据需求、数据来源、数据动作和数据 artifact。

`data-preparation` 不等同于“下载 ERA5”。它是一个数据需求管理和数据可用性确认阶段。

## 类型定义

```text
Skill：data-preparation
Capability：data_preparation
主要 Tools：data_control、artifact_control、case_control、plan_control、knowledge_control、simulation_status
运行位置：simulation-planning 之后，wrf-namelist-generation 之前
```

其中：

- `data-preparation` Skill 指导 Agent 如何判断数据需求、选择数据源、处理缺失数据和交接后续阶段。
- `data_preparation` Capability 负责生成数据需求清单、检查数据可用性、规划数据获取动作、验证数据完整性和登记 artifact。
- `data_control` 负责数据检查、下载请求、上传登记、数据验证和面向阶段的数据准备。
- `artifact_control` 负责登记和查询数据产物。
- `case_control` 负责更新 case 中的数据偏好、数据状态和不确定项。
- `plan_control` 负责更新 data-preparation 阶段状态。
- `knowledge_control` 负责查询数据源、数据格式和模式输入要求的摘要知识。
- `simulation_status` 负责读取当前 case、plan、job 和 artifact 状态。

## 上游与下游

上游：

```text
simulation-planning
  ↓
data-preparation
```

下游：

```text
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

`data-preparation` 的目标是：

```text
根据 case 判断需要什么数据，确认数据从哪里来，获取或登记数据，并把可用数据交给后续模式配置阶段。
```

具体目标：

- 根据 workflow 生成数据需求清单。
- 根据区域、时间和模拟目标选择候选数据源。
- 检查 case artifact、本地和远程是否已有可用数据。
- 判断每类数据需要下载、上传、裁剪、转换、复用还是等待用户提供。
- 获取或登记 WRF/PALM 所需输入数据。
- 做基本完整性检查。
- 将数据登记为 case artifact。
- 给 `wrf-namelist-generation` 或后续 PALM 阶段提供稳定数据清单。

## 不负责的内容

`data-preparation` 不负责：

- 设计 WRF domain。
- 生成 WRF namelist。
- 运行 geogrid、ungrib、metgrid。
- 运行 WRF。
- 检查 WRF 输出物理合理性。
- 生成 PALM namelist。
- 运行 PALMPY、WRF4PALM 或 PALM。
- 验证 PALM 模拟结果。

这些内容应由后续 Skill 和 Capability 负责。

## 数据类型

`data-preparation` 至少覆盖以下数据类型：

| 类型 | 用途 |
|---|---|
| `meteorology` | WRF 边界数据，例如 ERA5、GFS、本地气象数据。 |
| `geography` | WRF 静态地理数据，例如 DEM、landuse、soil、geogrid 相关数据。 |
| `building` | PALM static driver artifact 所需建筑数据，例如 OSM、本地建筑矢量。 |
| `landuse` | PALM 或 WRF 静态下垫面数据。 |
| `observation` | FDDA 或验证所需观测数据，例如雷达、站点资料。 |
| `existing_outputs` | 已有 wrfout、met_em、PALM driver 等可复用产物。 |

统一数据需求结构：

```json
{
  "data_requirements": [
    {
      "type": "meteorology",
      "purpose": "wrf_boundary",
      "preferred_source": "ERA5",
      "time_range": {
        "start": "2024-07-10T00:00:00",
        "end": "2024-07-12T00:00:00"
      },
      "spatial_extent": "case_domain",
      "status": "missing"
    },
    {
      "type": "building",
      "purpose": "palm_static_driver_input",
      "preferred_source": "OSM",
      "spatial_extent": "palm_simulation_domain",
      "target_extent": "target_area",
      "status": "missing"
    }
  ]
}
```

## Target / Simulation 数据范围

`data-preparation` 必须区分用户目标范围和实际计算范围：

| 字段 | 含义 | 数据准备用途 |
|---|---|---|
| `target_area` A | 用户真正关心的目标区域。 | 用于验证重点、报告裁剪、参考数据选择。 |
| `target_time` B | 用户真正关心的目标时间。 | 用于验证重点、报告时间窗、目标事件覆盖。 |
| `simulation_domain` C | WRF / PALM 实际计算区域。 | 用于气象边界、地理数据、driver 数据覆盖。 |
| `simulation_time` D | WRF / PALM 实际计算时间。 | 用于边界场、spin-up、driver 时间覆盖。 |

规则：

- C 必须覆盖 A，D 必须覆盖 B。
- 如果 C / D 在当前阶段尚未确定，`data-preparation` 应先准备目标范围元数据和最小数据需求，并把依赖 C / D 的下载标记为 `pending_simulation_extent`。
- 如果后续 `wrf-diagnosis-and-repair` 或 `palm-diagnosis-and-repair` 提议扩大 C 或延长 D，本阶段可以被重新进入，用于补齐扩大后的气象、地理、driver 或参考数据。
- 不允许为了节省数据量而缩小 A 或缩短 B。

本地数据路径应挂在 project / case 下：

```text
data/projects/{project_id}/cases/{case_id}/data/
```

具体数据 artifact 可按用途继续分层：

```text
data/projects/{project_id}/cases/{case_id}/data/wrf_boundary/{artifact_id}/
data/projects/{project_id}/cases/{case_id}/data/wrf_static/{artifact_id}/
data/projects/{project_id}/cases/{case_id}/data/palm_static/{artifact_id}/
data/projects/{project_id}/cases/{case_id}/data/reference/{artifact_id}/
```

## 模拟输入数据与验证参考数据

`data-preparation` 不只服务模式运行，也要服务后续 L1 / L2 / L3 验证。

两类数据要分开登记：

| 类别 | 示例 | 主要消费者 |
|---|---|---|
| `simulation_input` | ERA5 / GFS 边界、geog、DEM、landuse、building、FDDA 观测。 | WRF / PALM 配置、运行、driver 生成。 |
| `validation_reference` | ERA5 surface、ERA5 pressure-level、雷达、站点资料、用户上传参考数据。 | `wrf-output-validation`、`palm-output-validation` 的 L3 交叉验证。 |

示例：

```json
{
  "type": "meteorology",
  "purpose": "wrf_boundary",
  "artifact_role": "simulation_input",
  "coverage_basis": "simulation_domain",
  "time_basis": "simulation_time",
  "status": "available"
}
```

```json
{
  "type": "meteorology",
  "purpose": "wrf_l3_validation",
  "artifact_role": "validation_reference",
  "coverage_basis": "target_area",
  "time_basis": "target_time",
  "preferred_source": "ERA5",
  "status": "missing"
}
```

当 `wrf-output-validation` 或 `palm-output-validation` 返回 `needs_reference_data` 时，应回到 `data-preparation`，只补齐缺失的 reference artifact，不重新规划整个模拟。

## 输入

来自 `simulation-planning` 的交接对象：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "data_preparation",
  "case_snapshot": {
    "location": {},
    "time_range": {},
    "objectives": [],
    "workflow": {
      "type": "wrf_to_palm"
    },
    "data_preferences": {},
    "available_artifacts": []
  },
  "known_uncertainties": []
}
```

## 输出

数据准备完成时：

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "data_preparation",
  "artifacts": [
    {
      "artifact_id": "era5_20240710_20240712_chengdu",
      "type": "meteorology",
      "purpose": "wrf_boundary",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/data/wrf_boundary/era5_20240710_20240712_chengdu/",
      "source": "ERA5",
      "status": "available"
    },
    {
      "artifact_id": "osm_building_chengdu_center",
      "type": "building",
      "purpose": "palm_static_driver",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/data/palm_static/osm_building_chengdu_center/",
      "source": "OSM",
      "status": "available"
    }
  ],
  "next_stage": "wrf_namelist_generation"
}
```

存在缺失数据时：

```json
{
  "status": "needs_data_action",
  "case_id": "chengdu_heat_202407",
  "stage": "data_preparation",
  "missing_data": [
    {
      "type": "meteorology",
      "purpose": "wrf_boundary",
      "recommended_action": "download",
      "recommended_source": "ERA5"
    }
  ],
  "questions": [
    "是否使用 ERA5 作为 WRF 边界数据？"
  ]
}
```

需要用户上传数据时：

```json
{
  "status": "needs_user_upload",
  "case_id": "chengdu_heat_202407",
  "required_uploads": [
    {
      "type": "observation",
      "purpose": "fdda",
      "description": "请提供雷达或站点观测数据。"
    }
  ]
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/data_preparation/
  __init__.py
  engine.py
  models.py
  requirement_builder.py
  source_selector.py
  availability_checker.py
  data_acquisition_planner.py
  data_validator.py
  artifact_registrar.py
  provenance_builder.py
  config/
    data_requirements.yaml
    source_priority.yaml
    source_capabilities.yaml
    validation_rules.yaml
  prompts/
    infer_data_preferences.md
    explain_data_choices.md
  schemas/
    data_preparation_request.schema.json
    data_requirement.schema.json
    data_artifact.schema.json
    data_preparation_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 串联数据需求生成、数据源选择、可用性检查、获取规划、验证和登记。 |
| `models.py` | 定义 request、requirement、artifact、result 等结构。 |
| `requirement_builder.py` | 根据 case 和 workflow 生成数据需求清单。 |
| `source_selector.py` | 根据数据类型、时间、区域和偏好选择数据源。 |
| `availability_checker.py` | 检查 case artifact、本地和远程是否已有数据。 |
| `data_acquisition_planner.py` | 决定下载、上传、裁剪、转换或复用。 |
| `data_validator.py` | 做基本完整性检查。 |
| `artifact_registrar.py` | 将数据登记为 case artifact。 |
| `provenance_builder.py` | 记录数据来源、时间范围、空间范围和处理步骤。 |

## 配置文件职责

| 配置文件 | 内容 |
|---|---|
| `data_requirements.yaml` | 不同 workflow 对数据类型和用途的要求。 |
| `source_priority.yaml` | 不同数据类型的默认数据源优先级。 |
| `source_capabilities.yaml` | 每个数据源支持的时间范围、空间范围、变量和格式。 |
| `validation_rules.yaml` | 数据完整性、时间覆盖、空间覆盖、格式检查规则。 |

示例：

```yaml
workflows:
  wrf:
    required:
      - type: meteorology
        purpose: wrf_boundary
      - type: geography
        purpose: wrf_static

  wrf_to_palm:
    required:
      - type: meteorology
        purpose: wrf_boundary
      - type: geography
        purpose: wrf_static
      - type: building
        purpose: palm_static_driver
      - type: landuse
        purpose: palm_static_driver
```

```yaml
meteorology:
  default:
    - ERA5
    - GFS
    - local_upload

building:
  default:
    - local_upload
    - OSM

landuse:
  default:
    - ESRI
    - local_upload
```

## data_control 目标动作

`data_control` 是 data-preparation 阶段的主要执行 tool。

目标 action：

```text
inspect_requirement
check_availability
select_source
request_download
check_download_status
register_upload
validate_data
prepare_for_stage
```

示例：

```json
{
  "action": "inspect_requirement",
  "case_id": "chengdu_heat_202407"
}
```

```json
{
  "action": "request_download",
  "case_id": "chengdu_heat_202407",
  "data_type": "meteorology",
  "source": "ERA5",
  "time_range": {
    "start": "2024-07-10T00:00:00",
    "end": "2024-07-12T00:00:00"
  }
}
```

## LLM 使用原则

`data-preparation` 可以使用 LLM，但必须限制在解释和偏好推断上。

适合 LLM 的任务：

- 从用户表达里推断数据偏好。
- 解释为什么选择 ERA5、GFS、OSM 或本地上传。
- 把数据缺失情况转成用户能理解的问题。
- 对多个候选数据源做自然语言比较。

不适合 LLM 的任务：

- 判断文件是否真实存在。
- 判断数据是否完整。
- 决定真实下载是否成功。
- 解析 NetCDF 维度。
- 验证空间范围。
- 替代程序做数据格式检查。

LLM 输出必须通过 schema 校验，不能直接改变 artifact 状态。

## Knowledge 使用原则

`data-preparation` 可调用 `knowledge_control` 获取摘要和结构化证据。

适合查询的内容：

- 数据源适用范围。
- ERA5 / GFS 时间分辨率。
- WRF 边界数据要求。
- PALM static driver artifact 数据要求。
- FDDA 观测数据要求。
- 本项目历史数据源经验。

禁止在 data-preparation 阶段加载长篇知识库全文。

## Tool 使用原则

`data-preparation` 阶段只使用目标架构中的高层 tools：

```text
data_control
artifact_control
case_control
plan_control
knowledge_control
simulation_status
```

本文档不描述任何旧工具复用路径。

## 与后续阶段的交接

交给 `wrf-namelist-generation` 时，需要提供：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_namelist_generation",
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
    "ERA5 边界间隔为 1 小时",
    "建筑数据来自 OSM，后续 static-driver-generation backend 需要进一步裁剪"
  ]
}
```

后续 Skill 不应重新猜测数据来源，应优先读取 case artifact 和 data-preparation 交接对象。

## 状态流转

`data-preparation` 的状态：

```text
new_stage
  ↓
requirements_built
  ↓
sources_selected
  ↓
availability_checked
  ↓
needs_data_action 或 needs_user_upload 或 data_available
  ↓
validated
  ↓
artifacts_registered
  ↓
handoff_to_wrf_namelist_generation
```

状态含义：

| 状态 | 含义 |
|---|---|
| `new_stage` | 已进入 data-preparation 阶段。 |
| `requirements_built` | 已生成数据需求清单。 |
| `sources_selected` | 已选择候选数据源。 |
| `availability_checked` | 已检查现有数据可用性。 |
| `needs_data_action` | 需要执行下载、裁剪、转换等数据动作。 |
| `needs_user_upload` | 需要用户上传数据。 |
| `data_available` | 所需数据已可用。 |
| `validated` | 基本完整性检查通过。 |
| `artifacts_registered` | 数据已登记为 case artifact。 |
| `handoff_to_wrf_namelist_generation` | 已交接给 WRF namelist 生成阶段。 |

## 失败返回

数据准备失败时返回：

```json
{
  "status": "data_preparation_error",
  "case_id": "chengdu_heat_202407",
  "error_type": "data_source_unavailable",
  "message": "目标时间范围内没有可用的气象边界数据源。",
  "suggested_actions": [
    "更换数据源",
    "缩短时间范围",
    "上传本地气象边界数据"
  ]
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `data_source_unavailable` | 没有可用数据源。 |
| `download_failed` | 数据下载失败。 |
| `upload_missing` | 用户需要上传但尚未提供。 |
| `validation_failed` | 数据基本完整性检查失败。 |
| `artifact_registration_failed` | 数据 artifact 登记失败。 |

## 当前阶段结论

`data-preparation` 是 WRF-PALM 工作流的数据入口阶段。它的成功标准不是完成某一个下载动作，而是明确后续模拟需要哪些数据、这些数据从哪里来、当前是否可用，并把可用数据登记为可追踪的 case artifact。

当前规划只定义目标架构，不表示已经实现。
