# wrf4palm-workflow Skill 规划

## 当前定位

`wrf4palm-workflow` 是 `palm-driver-generation` 下的 dynamic driver backend 子类。

它负责根据通过验证的 WRF 输出和 PALM 目标设置，生成并运行 WRF4PALM 配置，产出符合统一 driver artifact contract 的 PALM dynamic driver artifact。

它不是 WRF→PALM 中间过程的唯一固定阶段，而是当前默认的 `dynamic-driver-generation` backend。未来可以被 `sandypalm-dynamic-workflow` 或其它 backend 替换。

计数口径：`wrf4palm-workflow` 不计入 WPAgent 顶层 Skill 总数；顶层只计 `palm-driver-generation`。

## 类型定义

```text
Backend 子类：wrf4palm-workflow
父级顶层 Skill：palm-driver-generation
Capability：wrf4palm_workflow
主要 Tools：palm_control、artifact_control、case_control、plan_control、job_control、remote_control、knowledge_control、simulation_status
核心 action：palm_control(action="run_wrf4palm_workflow")
运行位置：由 palm-driver-generation 选择和调用
```

## 目标

```text
将 WRF 输出转换为 PALM 可用的 dynamic driver artifact，并登记为 case artifact。
```

具体目标：

- 读取 WRF output artifact。
- 读取 static driver artifact。
- 读取 PALM 目标域、时间范围和分辨率。
- 生成 WRF4PALM 配置。
- 校验 WRF4PALM 所需变量和时间覆盖。
- 运行 WRF4PALM。
- 收集 dynamic driver artifact。
- 登记 WRF4PALM 配置、日志和 dynamic driver artifact。
- 将结果返回给 `palm-driver-generation`。

## 不负责的内容

- 不运行 PALM。
- 不生成 static driver artifact。
- 不验证 PALM 输出。
- 不修改 WRF 输出。
- 不决定是否进入 `palm-namelist-generation`，该决定属于 `palm-driver-generation`。

## Target / Simulation 范围

`wrf4palm-workflow` 负责从通过验证的 WRF 输出生成 PALM dynamic driver artifact，因此必须明确：

| 字段 | 用途 |
|---|---|
| `target_area` A | 用户真正关心的 PALM 分析区域。 |
| `target_time` B | 用户真正关心的 PALM 分析时间。 |
| `palm_simulation_domain` C_palm | dynamic driver 实际覆盖区域，必须覆盖 A。 |
| `palm_simulation_time` D_palm | dynamic driver 实际覆盖时间，必须覆盖 B。 |

C_palm / D_palm 可以大于 A / B，用于边界缓冲、spin-up 和 driver 过渡，但必须记录原因。

dynamic driver artifact 应保存到：

```text
data/projects/{project_id}/cases/{case_id}/palm/drivers/dynamic/{artifact_id}/
```

并在 provenance 中记录：

```json
{
  "source_wrf_run_id": "wrf_run_001_20260618T183000",
  "target_area": {},
  "target_time": {},
  "palm_simulation_domain": {},
  "palm_simulation_time": {},
  "coverage_check": {
    "covers_target_area": true,
    "covers_target_time": true
  }
}
```

如果 WRF 输出没有覆盖 C_palm / D_palm，不能强行生成 driver，应返回 `wrf-output-validation` 或 `wrf-diagnosis-and-repair`。

## Backend Run ID 与目录规则

每次 WRF4PALM backend 执行必须创建独立的 `dynamic_driver_build_id`，用于区分同一 case 下多次 dynamic driver 构建尝试：

```text
data/projects/{project_id}/cases/{case_id}/palm/drivers/dynamic/builds/{dynamic_driver_build_id}/
```

建议目录结构：

```text
{dynamic_driver_build_id}/
  config/
  inputs_snapshot/
  logs/
  outputs/
  manifests/
  reports/
```

目录用途：

- `config/` 保存 WRF4PALM 配置、运行脚本和 backend 参数快照。
- `inputs_snapshot/` 保存 WRF output artifact、static driver artifact、时间范围、checksum 和 coverage 引用。
- `logs/` 保存本地进程日志、远程作业日志和 WRF4PALM 标准输出。
- `outputs/` 保存 WRF4PALM 原始输出。
- `manifests/` 保存 dynamic driver artifact contract 和 provenance。
- `reports/` 保存 preflight、validation 和 failure report。

最终可交接 artifact 仍登记为：

```text
data/projects/{project_id}/cases/{case_id}/palm/drivers/dynamic/{artifact_id}/
```

`dynamic_driver_build_id` 是构建过程 ID，`artifact_id` 是通过验证后登记给下游使用的产物 ID，两者不能混用。

## Backend Contract

`wrf4palm-workflow` 必须声明自己实现：

```text
backend_name = wrf4palm
backend_role = dynamic-driver-generation
driver_type = dynamic_driver
output_contract = palm_driver_contract_v1
```

输出 artifact 必须满足 `palm-driver-generation` 定义的 Dynamic Driver Contract。后续阶段不应依赖 WRF4PALM 私有输出格式，而应依赖统一 contract。

最小 contract 字段：

```json
{
  "contract_version": "palm_driver_contract_v1",
  "driver_type": "dynamic_driver",
  "backend": "wrf4palm",
  "artifact_id": "palm_dynamic_driver_v1",
  "status": "available",
  "validation_status": "passed",
  "coverage": {
    "covers_target_area": true,
    "covers_target_time": true
  },
  "provenance_artifact_id": "palm_dynamic_driver_provenance_v1"
}
```

## 运行前硬门槛

WRF4PALM 运行前必须完成 preflight：

- `project_id`、`case_id`、`dynamic_driver_build_id` 已创建并登记。
- WRF output validation artifact 状态为 passed。
- WRF output artifact 可读，且覆盖 C_palm 和 D_palm。
- static driver artifact 存在，contract version 正确，validation_status 为 passed。
- `source_wrf_run_id`、WRF domain、PALM grid、C_palm、D_palm 与计划一致。
- WRF4PALM 环境、依赖、版本、许可证或容器镜像可用。
- 输出路径、远程工作目录、日志目录可写。
- Stage Issue Registry Precheck 中与 `wrf4palm-workflow` 相关的 confirmed 风险已转化为 preflight warning 或 blocking error。

preflight 不通过时，不应生成半成品 artifact，只返回 failure report 给 `palm-driver-generation`。

## Backend 执行、监控与恢复

WRF4PALM 可以在本地或远程执行，但必须建立统一的 job/process binding：

```json
{
  "dynamic_driver_build_id": "dynamic_build_001_20260621T110000",
  "backend": "wrf4palm",
  "source_wrf_run_id": "wrf_run_001_20260618T183000",
  "static_driver_artifact_id": "palm_static_driver_v1",
  "local_process_id": "pid_or_null",
  "remote_job_id": "slurm_23456_or_null",
  "workdir": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/drivers/dynamic/builds/dynamic_build_001_20260621T110000/",
  "status": "running"
}
```

执行期间需要持续记录：

- backend 命令、环境变量、配置文件路径和输入 artifact id。
- 本地或远程作业状态。
- stdout、stderr、WRF4PALM 专用日志和关键进度事件。
- 中断、页面刷新或网络断联后的 resume 信息。

恢复规则：

- 如果 job 仍在运行，重新绑定 job/process 并继续监控。
- 如果 job 已结束但 outputs 未收集，进入 `outputs_collected` 前的收集流程。
- 如果 outputs 已收集但 contract 未生成，继续执行 backend validation 和 contract builder。
- 如果 WRF output、`source_wrf_run_id`、static driver artifact、C_palm、D_palm 或配置 fingerprint 改变，旧 build 不能继续，只能新建 `dynamic_driver_build_id`。

## 输出收集与 Backend Validation

WRF4PALM 结束后，必须先执行 backend 内部验证，再返回上层：

- L1 artifact integrity：输出文件存在、可读、大小合理、checksum 可计算、manifest 可生成。
- L2 coverage consistency：dynamic driver artifact 覆盖 C_palm 和 D_palm，且 C_palm 覆盖 A、D_palm 覆盖 B。
- L3 source consistency：dynamic driver artifact 的 `source_wrf_run_id`、WRF domain、时间轴、变量、static driver 依赖与输入 artifact 一致。
- Contract builder：将 WRF4PALM 私有输出转换为 `palm_driver_contract_v1` 的 dynamic driver artifact contract。

只有 backend validation 通过后，才能登记 `palm_dynamic_driver` artifact。否则返回 `dynamic_driver_validation_failed` 或 `contract_build_failed`。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "wrf_output_artifacts": [
    {"type": "wrfout", "domain": "d03", "status": "available"}
  ],
  "palm_static_artifact": {
    "type": "palm_static_driver",
    "status": "available"
  }
}
```

## 输出

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf4palm_workflow",
  "backend_role": "dynamic-driver-generation",
  "artifacts": [
    {
      "artifact_id": "palm_dynamic_driver_v1",
      "type": "palm_dynamic_driver",
      "backend": "wrf4palm",
      "contract_version": "palm_driver_contract_v1",
      "validation_status": "passed",
      "status": "available"
    },
    {
      "artifact_id": "wrf4palm_config_v1",
      "type": "wrf4palm_config",
      "status": "available"
    }
  ],
  "return_to_stage": "palm-driver-generation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/wrf4palm_workflow/
  __init__.py
  engine.py
  models.py
  context_reader.py
  preflight_checker.py
  run_directory_builder.py
  wrf_output_checker.py
  config_generator.py
  script_builder.py
  runner.py
  job_registry.py
  log_reader.py
  output_collector.py
  dynamic_driver_validator.py
  contract_builder.py
  backend_recovery.py
  artifact_registrar.py
  config/
    wrf4palm_defaults.yaml
    required_variables.yaml
    validation_rules.yaml
  templates/
    wrf4palm_config.yaml.j2
    run_wrf4palm.sh.j2
  schemas/
    wrf4palm_request.schema.json
    wrf4palm_config.schema.json
    palm_dynamic_driver_contract.schema.json
    wrf4palm_result.schema.json
```

## Tool 使用原则

```text
palm_control
artifact_control
case_control
plan_control
job_control
remote_control
knowledge_control
simulation_status
```

默认不启用 `web_control`。未知 WRF4PALM 错误可交给 `palm-diagnosis-and-repair`。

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
wrf_outputs_checked
  ↓
config_generated
  ↓
job_registered
  ↓
wrf4palm_run
  ↓
logs_checked
  ↓
outputs_collected
  ↓
dynamic_driver_validated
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
dynamic_driver_validation_failed
contract_build_failed
artifact_registration_failed
```

在上层编排设计中，最终状态应理解为：

```text
return_to_palm-driver-generation
```

## 当前阶段结论

```text
wrf4palm-workflow = dynamic-driver-generation 的 WRF4PALM backend，负责产出符合统一 contract 的 PALM dynamic driver artifact。
```

当前规划只定义目标架构，不表示已经实现。
