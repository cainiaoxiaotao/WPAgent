# wrf-output-collection Skill 规划

## 当前定位

`wrf-output-collection` 是 `wrf-job-monitoring` 之后、`wrf-output-validation` 之前的阶段。

它负责在 WRF 作业完成后，从远程或本地运行目录收集、下载、登记 WRF 输出产物。它不判断结果是否物理合理，只确认产物是否被稳定收集并纳入 case artifact。

## 类型定义

```text
Skill：wrf-output-collection
Capability：wrf_output_collection
主要 Tools：wrf_control、remote_control、artifact_control、case_control、plan_control、job_control、simulation_status
核心 action：wrf_control(action="collect_outputs")
运行位置：wrf-job-monitoring 之后，wrf-output-validation 之前
```

## 目标

```text
将已完成 WRF 作业的输出、日志、配置、manifest 等产物收集到 case，并建立后续验证和 PALM 输入所需的 artifact 索引。
```

具体目标：

- 读取 completed job 和 run manifest。
- 确认远程运行目录仍可访问。
- 枚举 `wrfout`、`wrfrst`、`rsl.*`、namelist、提交脚本和运行日志。
- 下载或登记远程输出。
- 校验下载文件大小和基本完整性。
- 登记 WRF output artifact、log artifact 和 run archive artifact。
- 更新 case、plan、job 状态。
- 交接给 `wrf-output-validation`。

## 不负责的内容

- 不诊断 WRF 失败原因。
- 不检查物理合理性。
- 不修改 namelist。
- 不生成 PALM 输入。
- 不绘图。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_output_collection",
  "job": {
    "job_id": "job_wrf_001",
    "status": "completed",
    "remote_run_dir": "/remote/runs/chengdu_heat_202407/wrf_001"
  },
  "detected_artifacts": [
    {
      "type": "wrfout",
      "domain": "d01",
      "remote_path": "/remote/runs/chengdu_heat_202407/wrf_001/wrfout_d01_2024-07-10_00:00:00"
    }
  ]
}
```

## 输出

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_output_collection",
  "artifacts": [
    {
      "artifact_id": "wrfout_d01_v1",
      "type": "wrfout",
      "domain": "d01",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/runs/wrf_run_001/outputs/d01/wrfout_d01_2024-07-10_00:00:00",
      "status": "available"
    },
    {
      "artifact_id": "wrf_rsl_logs_v1",
      "type": "wrf_log",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/runs/wrf_run_001/logs/",
      "status": "available"
    }
  ],
  "next_stage": "wrf-output-validation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/wrf_output_collection/
  __init__.py
  engine.py
  models.py
  run_context_loader.py
  remote_output_lister.py
  transfer_planner.py
  output_downloader.py
  integrity_checker.py
  artifact_registrar.py
  state_updater.py
  config/
    collection_policy.yaml
    output_patterns.yaml
    transfer_policy.yaml
  schemas/
    wrf_output_collection_request.schema.json
    wrf_output_artifact.schema.json
    wrf_output_collection_result.schema.json
```

## 本地保存规则

远程服务器的定位是计算资源，不是长期存储资源。WRF 作业完成后，`wrf-output-collection` 必须把需要保留的输出下载到本地 project / case artifact 目录，并在确认本地完整保存后清理远程大文件。

本地保存目录应由稳定 ID 生成，不能依赖用户自然语言或临时路径。

旧系统中已经存在 `project_id`、`session_id`、`caseId` / `case_id`，但 `case_id` 还不是严格的一等 Case 对象。目标架构中应明确：

| ID | 含义 | 是否作为默认路径层级 |
|---|---|---|
| `project_id` | 项目 / 工作空间隔离层 | 是 |
| `case_id` | 一个模拟案例，由 `case_control` 正式创建和管理 | 是 |
| `session_id` | 一次前端对话或交互会话 | 否，写入 manifest |
| `wrf_run_id` | 一次 WRF 运行尝试 | 是 |
| `job_id` | 后台任务 ID | 否，写入 manifest |
| `remote_job_id` | 远程调度器任务 ID | 否，写入 manifest |
| `artifact_id` | 单个产物索引 | 否，由 `artifact_control` 管理 |

推荐路径结构：

```text
data/projects/{project_id}/cases/{case_id}/wrf/runs/{wrf_run_id}/
  manifest.json
  README.md
  config/
    namelist.wps
    namelist.input
    parameter_provenance.json
  logs/
    rsl.error.0000
    rsl.out.0000
    submission.log
  outputs/
    d01/
      wrfout_d01_...
    d02/
      wrfout_d02_...
    d03/
      wrfout_d03_...
  restart/
    wrfrst_...
  diagnostics/
    collection_report.json
```

其中：

| 字段 | 含义 |
|---|---|
| `project_id` | 项目 / 工作空间 ID，作为最高层隔离目录。 |
| `case_id` | 由 `case_control` 创建的稳定 case 标识。 |
| `wrf_run_id` | 本次 WRF 运行标识，建议由 `case_id`、递增序号和时间戳生成。 |
| `artifact_id` | 每个下载产物的唯一标识，由 `artifact_control` 管理。 |
| `session_id` | 触发或更新本次 run 的会话 ID，写入 manifest，不作为默认路径层级。 |

示例：

```text
data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/runs/wrf_run_001/
```

同一个 case 多次重试时，不允许覆盖旧目录，应创建新的 `wrf_run_id`：

```text
wrf_run_001
wrf_run_002
wrf_run_003
```

## 随附说明信息

每次 WRF 输出收集都必须生成说明信息，至少包括：

```text
manifest.json
README.md
collection_report.json
```

`manifest.json` 应记录：

```json
{
  "project_id": "project_chengdu",
  "session_id": "session_20260619_abc123",
  "created_session_id": "session_20260619_abc123",
  "last_session_id": "session_20260619_abc123",
  "case_id": "chengdu_heat_202407",
  "wrf_run_id": "wrf_run_001",
  "job_id": "job_wrf_001",
  "remote_job_id": "123456",
  "remote_run_dir": "/remote/runs/chengdu_heat_202407/wrf_001",
  "local_run_dir": "data/projects/project_chengdu/cases/chengdu_heat_202407/wrf/runs/wrf_run_001",
  "namelist_artifact_id": "wrf_namelist_v1",
  "validation_artifact_id": "wrf_namelist_validation_v1",
  "downloaded_files": [
    {
      "type": "wrfout",
      "domain": "d03",
      "remote_path": "/remote/runs/.../wrfout_d03_2024-07-10_00:00:00",
      "local_path": "outputs/d03/wrfout_d03_2024-07-10_00:00:00",
      "size_bytes": 123456789,
      "checksum": "sha256:..."
    }
  ],
  "remote_cleanup": {
    "status": "pending",
    "policy": "delete_large_outputs_after_verified_download"
  }
}
```

`README.md` 应提供用户可读说明：

- 本次 WRF run 对应的 project、case、session、job、远程目录和本地目录。
- 下载了哪些 domain、哪些时间段、哪些日志。
- 哪些文件是大文件，是否已从远程清理。
- 后续应该进入哪个阶段。

`collection_report.json` 应记录下载、校验和清理过程：

- 远程文件枚举结果。
- 下载成功 / 失败列表。
- checksum 或 size 校验结果。
- 远程清理结果。
- 未清理文件及原因。

## 远程大文件清理策略

WRF 输出完成本地归档后，应清理远程大文件，避免远程计算服务器被长期存储占满。

允许清理的远程文件类型：

```text
wrfout_*
wrfrst_*
met_em.d*
large intermediate files
large temporary archives
```

建议保留或延迟清理的远程文件：

```text
小型日志文件
提交脚本
关键 namelist
manifest 副本
最近一次失败诊断所需日志
```

清理必须满足前置条件：

- 文件已成功下载到本地。
- 本地文件通过 size 或 checksum 校验。
- artifact 已成功登记。
- `collection_report.json` 已写入。
- 清理策略允许删除该类型文件。

清理动作必须记录到 manifest 和 collection report。

远程清理结果示例：

```json
{
  "remote_cleanup": {
    "status": "completed",
    "deleted_files": [
      "/remote/runs/chengdu_heat_202407/wrf_001/wrfout_d03_2024-07-10_00:00:00"
    ],
    "kept_files": [
      "/remote/runs/chengdu_heat_202407/wrf_001/rsl.error.0000"
    ],
    "failed_deletes": []
  }
}
```

如果清理失败，不应影响已完成的本地归档，但应返回 warning，并允许后续通过 `remote_control` 或 `artifact_control` 继续清理。

## Tool 使用原则

```text
wrf_control
remote_control
artifact_control
case_control
plan_control
job_control
simulation_status
```

目标 action：

```text
wrf_control: collect_outputs、list_outputs、verify_collected_outputs、cleanup_remote_outputs
remote_control: list_remote_dir、download_remote_files、read_remote_file、delete_remote_files
artifact_control: register_artifact、list_artifacts、verify_artifact、write_manifest
```

默认不启用 `web_control`。

## Stage Issue Registry Precheck

阶段开始前应读取 WRF issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes wrf-output-collection
```

用途：

- 提前识别历史上出现过的传输中断、远程路径错误、文件过大、校验失败和清理误删风险。
- 生成 collection preflight 检查项和 cleanup guard。
- registry 不能替代 checksum、文件大小、NetCDF 可读性和 artifact 登记检查。

## 状态流转

```text
new_stage
  ↓
run_context_loaded
  ↓
remote_outputs_listed
  ↓
transfer_planned
  ↓
outputs_collected
  ↓
integrity_checked
  ↓
artifacts_registered
  ↓
handoff_to_wrf-output-validation
```

## 失败返回

```json
{
  "status": "wrf_output_collection_error",
  "case_id": "chengdu_heat_202407",
  "error_type": "remote_output_missing",
  "message": "远程运行目录中未找到预期 wrfout 文件。",
  "recommended_next_stage": "wrf-diagnosis-and-repair"
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `remote_run_dir_missing` | 远程运行目录不存在。 |
| `remote_output_missing` | 预期输出文件不存在。 |
| `download_failed` | 文件下载失败。 |
| `integrity_check_failed` | 下载后完整性检查失败。 |
| `artifact_registration_failed` | artifact 登记失败。 |

## 当前阶段结论

```text
wrf-output-collection = 收集并登记已完成 WRF 作业的输出产物，为验证和 PALM 输入准备稳定 artifact。
```

当前规划只定义目标架构，不表示已经实现。
