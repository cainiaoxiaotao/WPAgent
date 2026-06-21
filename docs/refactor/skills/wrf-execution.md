# wrf-execution Skill 规划

## 当前定位

`wrf-execution` 是 `wrf-namelist-validation` 之后、`wrf-job-monitoring` 之前的阶段。

它负责真正把已经通过校验的 WRF 配置运行起来。它不是简单调用一次运行命令，而是完成运行前确认、运行目录准备、作业提交、状态登记和断线恢复准备。

## 类型定义

```text
Skill：wrf-execution
Capability：wrf_execution
主要 Tools：wrf_control、remote_control、job_control、case_control、plan_control、artifact_control、simulation_status
核心 action：wrf_control(action="run")
运行位置：wrf-namelist-validation 之后，wrf-job-monitoring 之前
```

其中：

- `wrf-execution` Skill 指导 Agent 如何启动 WRF 作业、处理运行前检查和提交失败。
- `wrf_execution` Capability 负责环境预检查、运行目录准备、输入绑定、脚本渲染、作业提交、job 登记和 recovery snapshot。
- `wrf_control` 负责 WRF 运行相关动作。
- `remote_control` 负责远程连接、环境检查、文件上传和命令执行。
- `job_control` 负责后台 job 创建、远程 job 绑定、恢复和取消。
- `case_control` 负责更新 case 运行状态。
- `plan_control` 负责更新阶段计划。
- `artifact_control` 负责登记 run manifest、submission log 等产物。
- `simulation_status` 负责读取当前 case、plan、job 和 artifact 状态。

## 上游与下游

上游：

```text
wrf-namelist-validation
  ↓
wrf-execution
```

下游：

```text
wrf-execution
  ↓
wrf-job-monitoring
```

## 目标

`wrf-execution` 的目标是：

```text
基于通过校验的 namelist artifact 和数据 artifact，在远程或本地环境中启动 WRF 作业，并建立可恢复、可追踪的运行状态。
```

具体目标：

- 读取 case、plan、namelist artifact、validation artifact 和 data artifact。
- 确认 validation 已通过，禁止跳过校验直接运行。
- 检查运行环境是否满足 WRF 运行要求。
- 准备本地或远程运行目录。
- 上传或绑定 namelist、input 数据和运行脚本。
- 提交 geogrid、ungrib、metgrid、real、wrf 流程。
- 创建 backend job。
- 记录远程 job id、运行目录、日志路径。
- 更新 case artifact 和 plan 状态。
- 支持页面刷新或网络断开后的恢复。

## 边界

`wrf-execution` 负责启动和登记运行。

`wrf-job-monitoring` 负责持续检查作业进度和结果。

两者分开的原因：

```text
execution 是“提交作业”。
monitoring 是“查看作业跑到哪了”。
```

它们的状态、错误类型和 UI 展示不同，应作为两个阶段处理。

## 不负责的内容

`wrf-execution` 不负责：

- 生成 namelist。
- 校验 namelist。
- 分析 wrfout。
- 诊断 rsl 日志。
- 自动修改配置。
- 生成 PALM 输入。

这些内容应由其它 Skill 和 Capability 负责。

## 输入

来自 `wrf-namelist-validation` 的交接对象：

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
  "data_artifacts": [
    {
      "type": "meteorology",
      "purpose": "wrf_boundary",
      "status": "available"
    }
  ],
  "approved_warnings": []
}
```

## Run ID 与运行目录

`wrf-execution` 必须在提交前创建或绑定本次运行的 `wrf_run_id`。

推荐规则：

```text
wrf_run_id = wrf_run_{attempt_index}_{timestamp}
```

本地 run manifest、提交日志、输入快照和恢复状态统一保存到：

```text
data/projects/{project_id}/cases/{case_id}/wrf/runs/{wrf_run_id}/
```

远程运行目录也应包含 `case_id` 和 `wrf_run_id`，避免同一 case 多次重试互相覆盖：

```text
/remote/WPAgent/projects/{project_id}/cases/{case_id}/wrf/runs/{wrf_run_id}/
```

`wrf_run_id` 必须随交接对象传递给 `wrf-job-monitoring`、`wrf-output-collection`、`wrf-output-validation`、`wrf-diagnosis-and-repair` 和 `wrf-retry-management`。

## Stage Issue Registry Precheck

阶段开始前应读取 WRF issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes wrf-execution
```

用途：

- 提前检查历史上出现过的远程环境、MPI、NetCDF、磁盘、权限、队列脚本问题。
- 将已确认问题转成 preflight 检查项或风险提示。
- registry 只用于预防，不替代真实远程环境检查和命令返回值。

## 输出

提交成功：

```json
{
  "status": "submitted",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_execution",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "backend": "remote_slurm",
    "remote_job_id": "123456",
    "status": "running",
    "remote_run_dir": "/remote/WPAgent/projects/project_chengdu/cases/chengdu_heat_202407/wrf/runs/wrf_run_001_20260618T183000",
    "submitted_at": "2026-06-18T18:30:00+08:00"
  },
  "artifacts": [
    {
      "artifact_id": "wrf_run_manifest_001",
      "type": "wrf_run_manifest",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/runs/wrf_run_001_20260618T183000/manifest.json",
      "status": "available"
    }
  ],
  "next_stage": "wrf-job-monitoring"
}
```

环境不满足：

```json
{
  "status": "blocked",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_execution",
  "error_type": "environment_not_ready",
  "checks": [
    {
      "name": "wrf_executable",
      "status": "failed",
      "message": "远程服务器未找到 wrf.exe。"
    }
  ],
  "recommended_next_stage": "environment-setup"
}
```

提交失败：

```json
{
  "status": "submission_failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_execution",
  "error_type": "remote_submission_failed",
  "message": "作业提交命令返回非零状态。",
  "log_artifact": {
    "type": "submission_log",
    "status": "available"
  },
  "recommended_next_stage": "wrf-diagnosis-and-repair"
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/wrf_execution/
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
    script_templates.yaml
    required_executables.yaml
  templates/
    run_geogrid.sh.j2
    run_ungrib.sh.j2
    run_metgrid.sh.j2
    run_real.sh.j2
    run_wrf.sh.j2
    submit_slurm.sh.j2
  schemas/
    wrf_execution_request.schema.json
    wrf_run_manifest.schema.json
    wrf_job.schema.json
    wrf_execution_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 串联预检查、目录准备、输入绑定、脚本渲染、作业提交和状态登记。 |
| `models.py` | 定义 request、run manifest、job、result 等结构。 |
| `preflight_checker.py` | 检查 validation artifact、data artifact、远程环境、磁盘和可执行文件。 |
| `run_directory_builder.py` | 创建本地或远程运行目录结构。 |
| `input_binder.py` | 绑定 namelist、met 数据、geog 数据和运行脚本。 |
| `script_builder.py` | 根据环境生成运行脚本。 |
| `job_submitter.py` | 提交本地或远程 WRF 作业。 |
| `job_registry.py` | 登记 backend job 和 remote job。 |
| `run_manifest_builder.py` | 记录 run 目录、输入、脚本、命令和时间。 |
| `artifact_registrar.py` | 登记 run manifest、submission log 等 artifact。 |
| `recovery_snapshotter.py` | 保存断线恢复所需状态。 |

## 运行前硬门槛

必须确认：

- `validation_artifact.status == passed`。
- `namelist_artifact.status == available`。
- meteorology data artifact 可用。
- 远程连接可用。
- WRF 可执行文件存在。
- 必要运行目录可写。
- 磁盘空间满足最低要求。

如果 validation 没通过：

```json
{
  "status": "blocked",
  "error_type": "validation_not_passed",
  "recommended_next_stage": "wrf-namelist-validation"
}
```

## wrf_control 目标动作

`wrf-execution` 阶段主要调用 `wrf_control`。

目标 action：

```text
preflight_run
prepare_run_directory
submit_run
cancel_run
```

其中：

- `preflight_run`：执行运行前检查。
- `prepare_run_directory`：准备运行目录和输入文件。
- `submit_run`：提交 WRF 运行。
- `cancel_run`：取消尚未完成的运行。

## remote_control 目标动作

```text
check_connection
check_environment
upload_run_inputs
execute_command
read_remote_file
```

## job_control 目标动作

```text
create_job
bind_remote_job
get_job
resume_job
cancel_job
```

## Tool 使用原则

`wrf-execution` 阶段只使用目标架构中的高层 tools：

```text
wrf_control
remote_control
job_control
case_control
plan_control
artifact_control
simulation_status
```

默认不启用 `web_control`。外部网页查询应在诊断阶段按需启用。

本文档不描述任何旧工具复用路径。

## LLM 使用原则

`wrf-execution` 阶段很少需要 LLM。

LLM 可以用于：

- 解释环境检查失败原因。
- 总结提交结果。
- 把远程错误转成用户可理解说明。

LLM 不应该用于：

- 判断命令是否成功。
- 伪造 job id。
- 判断文件是否存在。
- 跳过 validation。
- 生成未经模板校验的 shell 脚本。

Shell 脚本必须来自固定模板，不应由 LLM 自由生成。

## Knowledge 使用原则

`wrf-execution` 少量使用 `knowledge_control`。

适合查询：

- 远程环境配置说明。
- WRF 运行顺序说明。
- Slurm / PBS 作业提交规范。
- 常见环境错误。
- 本项目服务器配置经验。

execution 阶段主要依赖结构化配置和实际环境检查，不依赖知识库全文。

## web_control 使用原则

`wrf-execution` 默认不使用 `web_control`。

以下情况可在后续诊断阶段启用：

- 远程环境错误涉及软件版本兼容性。
- WRF 编译、MPI、NetCDF 错误需要查官方或社区资料。
- 用户明确要求查询外部资料。

`web_control` 只能作为补充外部证据，不直接执行命令。

## 与 job 恢复的关系

`wrf-execution` 必须和 `job_control` 强绑定。

提交 WRF 后，必须保存：

```text
case_id
plan_id
job_id
remote_job_id
remote_run_dir
remote_scheduler
submitted_at
namelist_artifact_id
validation_artifact_id
data_artifact_ids
log_paths
recovery_state
```

页面刷新、网络断开后，应可以通过：

```text
simulation_status
job_control(action="resume_job")
```

恢复当前状态。

## 状态流转

`wrf-execution` 的状态：

```text
new_stage
  ↓
preflight_checked
  ↓
run_directory_prepared
  ↓
inputs_bound
  ↓
scripts_rendered
  ↓
submitted
  ↓
job_registered
  ↓
handoff_to_wrf-job-monitoring
```

失败状态：

```text
blocked
submission_failed
environment_not_ready
validation_not_passed
```

状态含义：

| 状态 | 含义 |
|---|---|
| `new_stage` | 已进入 WRF 运行提交阶段。 |
| `preflight_checked` | 已完成运行前检查。 |
| `run_directory_prepared` | 已准备运行目录。 |
| `inputs_bound` | 已绑定 namelist、数据和脚本。 |
| `scripts_rendered` | 已从模板生成运行脚本。 |
| `submitted` | 已提交 WRF 作业。 |
| `job_registered` | 已登记 backend job 和 remote job。 |
| `handoff_to_wrf-job-monitoring` | 已交接给 WRF 作业监控阶段。 |

## 失败返回

环境不满足：

```json
{
  "status": "blocked",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_execution",
  "error_type": "environment_not_ready",
  "checks": [
    {
      "name": "wrf_executable",
      "status": "failed",
      "message": "远程服务器未找到 wrf.exe。"
    }
  ],
  "recommended_next_stage": "environment-setup"
}
```

提交失败：

```json
{
  "status": "submission_failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_execution",
  "error_type": "remote_submission_failed",
  "message": "作业提交命令返回非零状态。",
  "log_artifact": {
    "type": "submission_log",
    "status": "available"
  },
  "recommended_next_stage": "wrf-diagnosis-and-repair"
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `validation_not_passed` | 缺少通过状态的 validation artifact。 |
| `environment_not_ready` | 运行环境不满足要求。 |
| `run_directory_failed` | 运行目录创建失败。 |
| `input_binding_failed` | 输入文件绑定失败。 |
| `script_render_failed` | 运行脚本生成失败。 |
| `remote_submission_failed` | 远程作业提交失败。 |
| `job_registration_failed` | job 状态登记失败。 |

## 与后续阶段的交接

交给 `wrf-job-monitoring` 时，需要提供：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_job_monitoring",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "backend": "remote_slurm",
    "remote_job_id": "123456",
    "status": "running",
    "remote_run_dir": "/home/user/WPAgent/runs/chengdu_heat_202407/wrf_001"
  },
  "run_manifest": {
    "artifact_id": "wrf_run_manifest_001",
    "status": "available"
  }
}
```

后续 `wrf-job-monitoring` 不应重新提交作业，应基于 job 和 run manifest 继续检查状态。

## 当前阶段结论

`wrf-execution` 是 WRF 运行启动阶段，不是结果检查阶段。

一句话定义：

```text
wrf-execution = 基于通过校验的 WRF 配置和数据 artifact，准备运行目录、提交 WRF 作业，并建立可恢复的 job 状态。
```

当前规划只定义目标架构，不表示已经实现。
