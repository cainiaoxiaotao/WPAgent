# palmpy-workflow Skill 规划

## 当前定位

`palmpy-workflow` 是 `palm-driver-generation` 下的 static driver backend 子类。

它负责基于 case、WRF 输出、地形、建筑、土地利用等数据，生成并运行 PALMPY 所需配置，产出符合统一 driver artifact contract 的 PALM static driver artifact。

它不是 WRF→PALM 中间过程的唯一固定阶段，而是当前默认的 `static-driver-generation` backend。未来可以被 `sandypalm-static-workflow` 或其它 backend 替换。

计数口径：`palmpy-workflow` 不计入 WPAgent 顶层 Skill 总数；顶层只计 `palm-driver-generation`。

## 类型定义

```text
Backend 子类：palmpy-workflow
父级顶层 Skill：palm-driver-generation
Capability：palmpy_workflow
主要 Tools：palm_control、data_control、artifact_control、case_control、plan_control、job_control、remote_control、knowledge_control、simulation_status
核心 action：palm_control(action="run_palmpy_workflow")
运行位置：由 palm-driver-generation 选择和调用
```

## 目标

```text
准备并运行 PALMPY，生成 PALM static driver artifact 所需输入和相关 artifact。
```

具体目标：

- 读取 case 中 PALM 目标区域和分辨率。
- 读取 WRF output validation artifact。
- 读取建筑、DEM、landuse 等数据 artifact。
- 生成 PALMPY 配置。
- 校验 PALMPY 输入数据。
- 运行 PALMPY。
- 收集 PALMPY 输出。
- 验证 PALMPY 生成的 static driver artifact。
- 登记符合统一 contract 的 PALM static driver artifact。
- 将结果返回给 `palm-driver-generation`。

## 不负责的内容

- 不生成 PALM namelist。
- 不运行 PALM。
- 不生成 dynamic driver artifact。
- 不验证 PALM 最终输出。
- 不决定是否进入 `wrf4palm-workflow` 或 `palm-namelist-generation`，该决定属于 `palm-driver-generation`。

## Target / Simulation 范围

`palmpy-workflow` 负责生成 PALM static driver artifact，因此必须明确：

| 字段 | 用途 |
|---|---|
| `target_area` A | 用户真正关心的城市/街区区域。 |
| `palm_simulation_domain` C_palm | static driver 实际覆盖区域，必须覆盖 A。 |

C_palm 可以大于 A，用于边界缓冲、建筑/地表连续性和 PALM 网格约束，但必须记录扩大原因和资源影响。不能为了简化数据而缩小 A。

static driver artifact 应保存到：

```text
data/projects/{project_id}/cases/{case_id}/palm/drivers/static/{artifact_id}/
```

并在 provenance 中记录：

```json
{
  "target_area": {},
  "palm_simulation_domain": {},
  "coverage_check": {
    "covers_target_area": true
  }
}
```

## Backend Run ID 与目录规则

每次 PALMPY backend 执行必须创建独立的 `static_driver_build_id`，用于区分同一 case 下多次 driver 构建尝试：

```text
data/projects/{project_id}/cases/{case_id}/palm/drivers/static/builds/{static_driver_build_id}/
```

建议目录结构：

```text
{static_driver_build_id}/
  config/
  inputs_snapshot/
  logs/
  outputs/
  manifests/
  reports/
```

目录用途：

- `config/` 保存 PALMPY 配置、运行脚本和 backend 参数快照。
- `inputs_snapshot/` 保存输入 artifact 引用、checksum、coverage 和版本信息，不复制不必要的大文件。
- `logs/` 保存本地进程日志、远程作业日志和 PALMPY 标准输出。
- `outputs/` 保存 PALMPY 原始输出。
- `manifests/` 保存 static driver artifact contract 和 provenance。
- `reports/` 保存 preflight、validation 和 failure report。

最终可交接 artifact 仍登记为：

```text
data/projects/{project_id}/cases/{case_id}/palm/drivers/static/{artifact_id}/
```

`static_driver_build_id` 是构建过程 ID，`artifact_id` 是通过验证后登记给下游使用的产物 ID，两者不能混用。

## Backend Contract

`palmpy-workflow` 必须声明自己实现：

```text
backend_name = palmpy
backend_role = static-driver-generation
driver_type = static_driver
output_contract = palm_driver_contract_v1
```

输出 artifact 必须满足 `palm-driver-generation` 定义的 Static Driver Contract。后续阶段不应依赖 PALMPY 私有输出格式，而应依赖统一 contract。

最小 contract 字段：

```json
{
  "contract_version": "palm_driver_contract_v1",
  "driver_type": "static_driver",
  "backend": "palmpy",
  "artifact_id": "palm_static_driver_v1",
  "status": "available",
  "validation_status": "passed",
  "coverage": {
    "covers_target_area": true
  },
  "provenance_artifact_id": "palm_static_driver_provenance_v1"
}
```

## 运行前硬门槛

PALMPY 运行前必须完成 preflight：

- `project_id`、`case_id`、`static_driver_build_id` 已创建并登记。
- `target_area` A 和 `palm_simulation_domain` C_palm 已存在，且 C_palm 覆盖 A。
- 建筑、地形、landuse、坐标系和网格分辨率满足 static driver artifact 要求。
- 如果 backend policy 要求参考 WRF 输出或 WRF validation artifact，必须确认其状态为 passed。
- PALMPY 环境、依赖、版本、许可证或容器镜像可用。
- 输出路径、远程工作目录、日志目录可写。
- Stage Issue Registry Precheck 中与 `palmpy-workflow` 相关的 confirmed 风险已转化为 preflight warning 或 blocking error。

preflight 不通过时，不应生成半成品 artifact，只返回 failure report 给 `palm-driver-generation`。

## Backend 执行、监控与恢复

PALMPY 可以在本地或远程执行，但必须建立统一的 job/process binding：

```json
{
  "static_driver_build_id": "static_build_001_20260621T103000",
  "backend": "palmpy",
  "local_process_id": "pid_or_null",
  "remote_job_id": "slurm_12345_or_null",
  "workdir": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/drivers/static/builds/static_build_001_20260621T103000/",
  "status": "running"
}
```

执行期间需要持续记录：

- backend 命令、环境变量、配置文件路径和输入 artifact id。
- 本地或远程作业状态。
- stdout、stderr、PALMPY 专用日志和关键进度事件。
- 中断、页面刷新或网络断联后的 resume 信息。

恢复规则：

- 如果 job 仍在运行，重新绑定 job/process 并继续监控。
- 如果 job 已结束但 outputs 未收集，进入 `outputs_collected` 前的收集流程。
- 如果 outputs 已收集但 contract 未生成，继续执行 backend validation 和 contract builder。
- 如果输入 artifact、C_palm 或配置 fingerprint 改变，旧 build 不能继续，只能新建 `static_driver_build_id`。

## 输出收集与 Backend Validation

PALMPY 结束后，必须先执行 backend 内部验证，再返回上层：

- L1 artifact integrity：输出文件存在、可读、大小合理、checksum 可计算、manifest 可生成。
- L2 spatial/grid consistency：输出覆盖 C_palm，C_palm 覆盖 A，坐标系、网格、建筑、地形和 landuse 对齐。
- L3 backend-specific checks：PALMPY 输出变量、文件命名、版本字段和 PALM 兼容性满足当前项目规则。
- Contract builder：将 PALMPY 私有输出转换为 `palm_driver_contract_v1` 的 static driver artifact contract。

只有 backend validation 通过后，才能登记 `palm_static_driver` artifact。否则返回 `static_driver_validation_failed` 或 `contract_build_failed`。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "wrf_validation_artifact": {"status": "passed"},
  "data_artifacts": [
    {"type": "building", "status": "available"},
    {"type": "landuse", "status": "available"},
    {"type": "geography", "status": "available"}
  ],
  "palm_target": {
    "area": "成都中心城区",
    "dx_m": 10
  }
}
```

## 输出

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "palmpy_workflow",
  "backend_role": "static-driver-generation",
  "artifacts": [
    {
      "artifact_id": "palm_static_driver_v1",
      "type": "palm_static_driver",
      "backend": "palmpy",
      "contract_version": "palm_driver_contract_v1",
      "validation_status": "passed",
      "status": "available"
    },
    {
      "artifact_id": "palmpy_config_v1",
      "type": "palmpy_config",
      "status": "available"
    }
  ],
  "return_to_stage": "palm-driver-generation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palmpy_workflow/
  __init__.py
  engine.py
  models.py
  context_reader.py
  preflight_checker.py
  run_directory_builder.py
  input_validator.py
  config_generator.py
  script_builder.py
  runner.py
  job_registry.py
  log_reader.py
  output_collector.py
  static_driver_validator.py
  contract_builder.py
  backend_recovery.py
  artifact_registrar.py
  config/
    palmpy_defaults.yaml
    required_inputs.yaml
    validation_rules.yaml
  templates/
    palmpy_config.yaml.j2
    run_palmpy.sh.j2
  schemas/
    palmpy_request.schema.json
    palmpy_config.schema.json
    palm_static_driver_contract.schema.json
    palmpy_result.schema.json
```

## Tool 使用原则

```text
palm_control
data_control
artifact_control
case_control
plan_control
job_control
remote_control
knowledge_control
simulation_status
```

默认不启用 `web_control`。

## 状态流转

```text
new_stage
  ↓
context_loaded
  ↓
preflight_checked
  ↓
run_directory_prepared
  ↓
inputs_validated
  ↓
config_generated
  ↓
job_registered
  ↓
palmpy_submitted_or_run
  ↓
logs_checked
  ↓
outputs_collected
  ↓
static_driver_validated
  ↓
contract_built
  ↓
artifacts_registered
  ↓
return_to_palm-driver-generation
```

失败状态：

```text
missing_input
environment_not_ready
config_generation_failed
run_failed
output_missing
static_driver_validation_failed
contract_build_failed
artifact_registration_failed
```

在上层编排设计中，最终状态应理解为：

```text
return_to_palm-driver-generation
```

## 当前阶段结论

```text
palmpy-workflow = static-driver-generation 的 PALMPY backend，负责产出符合统一 contract 的 PALM static driver artifact。
```

当前规划只定义目标架构，不表示已经实现。
