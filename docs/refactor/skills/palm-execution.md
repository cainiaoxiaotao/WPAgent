# palm-execution Skill 规划

## 当前定位

`palm-execution` 是 `palm-namelist-validation` 之后、`palm-job-monitoring` 之前的阶段。

它负责基于通过校验的 PALM namelist 和 static / dynamic driver artifact，准备运行目录、提交 PALM 作业，并建立可恢复的 job 状态。

## 类型定义

```text
Skill：palm-execution
Capability：palm_execution
主要 Tools：palm_control、remote_control、job_control、case_control、plan_control、artifact_control、simulation_status
核心 action：palm_control(action="run")
运行位置：palm-namelist-validation 之后，palm-job-monitoring 之前
```

## 目标

```text
启动 PALM 作业并建立可恢复、可追踪的运行状态。
```

具体目标：

- 确认 validation artifact 已通过。
- 检查 PALM 远程或本地运行环境。
- 准备运行目录。
- 绑定 namelist、static driver artifact、dynamic driver artifact。
- 确认 driver artifact 已通过 `palm-namelist-validation` 的 contract 和一致性校验。
- 渲染提交脚本。
- 提交 PALM 作业。
- 创建并绑定 backend job / remote job。
- 记录 run manifest。
- 交接给 `palm-job-monitoring`。

## 不负责的内容

- 不生成 namelist。
- 不验证输出。
- 不诊断日志。
- 不自动重试。

## Run ID 与运行目录

`palm-execution` 必须在提交前创建或绑定本次运行的 `palm_run_id`。

推荐规则：

```text
palm_run_id = palm_run_{attempt_index}_{timestamp}
```

本地 run manifest、提交日志、输入快照和恢复状态统一保存到：

```text
data/projects/{project_id}/cases/{case_id}/palm/runs/{palm_run_id}/
```

远程运行目录也应包含 `case_id` 和 `palm_run_id`：

```text
/remote/WPAgent/projects/{project_id}/cases/{case_id}/palm/runs/{palm_run_id}/
```

`palm_run_id` 必须随交接对象传递给 `palm-job-monitoring`、`palm-output-collection`、`palm-output-validation`、`palm-diagnosis-and-repair` 和 `palm-retry-management`。

## Stage Issue Registry Precheck

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-execution
```

用途：

- 提前检查历史上出现过的 PALM 可执行文件、MPI、NetCDF、权限、队列脚本、driver 绑定问题。
- 将已确认问题转成 preflight 检查项或风险提示。
- registry 只用于预防，不替代真实远程环境检查和命令返回值。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "palm_namelist_validation": {"status": "passed"},
  "palm_namelist": {"status": "available"},
  "static_driver": {
    "driver_type": "static_driver",
    "contract_version": "palm_driver_contract_v1",
    "validation_status": "passed",
    "status": "available"
  },
  "dynamic_driver": {
    "driver_type": "dynamic_driver",
    "contract_version": "palm_driver_contract_v1",
    "validation_status": "passed",
    "status": "available"
  }
}
```

## 输出

```json
{
  "status": "submitted",
  "case_id": "chengdu_heat_202407",
  "palm_run_id": "palm_run_001_20260618T210000",
  "stage": "palm_execution",
  "job": {
    "job_id": "job_palm_001",
    "backend": "remote_slurm",
    "remote_job_id": "78910",
    "status": "running",
    "remote_run_dir": "/remote/WPAgent/projects/project_chengdu/cases/chengdu_heat_202407/palm/runs/palm_run_001_20260618T210000"
  },
  "next_stage": "palm-job-monitoring"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_execution/
  __init__.py
  engine.py
  models.py
  preflight_checker.py
  run_directory_builder.py
  input_binder.py
  script_builder.py
  job_submitter.py
  job_registry.py
  run_manifest_builder.py
  artifact_registrar.py
  recovery_snapshotter.py
  config/
    execution_policy.yaml
    remote_profiles.yaml
    required_executables.yaml
  templates/
    run_palm.sh.j2
    submit_slurm.sh.j2
  schemas/
    palm_execution_request.schema.json
    palm_run_manifest.schema.json
    palm_job.schema.json
    palm_execution_result.schema.json
```

## Tool 使用原则

```text
palm_control
remote_control
job_control
case_control
plan_control
artifact_control
simulation_status
```

默认不启用 `web_control`。外部查询由 `palm-diagnosis-and-repair` 负责。

## 当前阶段结论

```text
palm-execution = 基于通过校验的 PALM 配置和 driver artifact，提交 PALM 作业并建立可恢复 job 状态。
```

当前规划只定义目标架构，不表示已经实现。
