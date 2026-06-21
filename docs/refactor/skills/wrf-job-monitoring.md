# wrf-job-monitoring Skill 规划

## 当前定位

`wrf-job-monitoring` 是 `wrf-execution` 之后、`wrf-output-collection` 之前的阶段。

它不再提交作业，只负责持续追踪已经提交的 WRF 作业，判断它是排队、运行、完成、失败、取消、状态未知，还是需要恢复上下文。

## 类型定义

```text
Skill：wrf-job-monitoring
Capability：wrf_job_monitoring
主要 Tools：wrf_control、remote_control、job_control、case_control、plan_control、artifact_control、simulation_status
核心 action：wrf_control(action="check_job")
运行位置：wrf-execution 之后，wrf-output-collection 之前
```

其中：

- `wrf-job-monitoring` Skill 指导 Agent 如何追踪已提交作业、解释状态、处理状态未知和决定是否进入结果收集或诊断修复。
- `wrf_job_monitoring` Capability 负责恢复作业上下文、查询调度器状态、检测阶段进度、读取关键日志、识别输出和更新状态。
- `wrf_control` 负责 WRF 作业检查相关动作。
- `remote_control` 负责远程调度器查询、目录检查和日志读取。
- `job_control` 负责读取、恢复和更新 job 状态。
- `case_control` 负责更新 case 运行状态。
- `plan_control` 负责更新阶段计划。
- `artifact_control` 负责登记日志摘要、输出检测结果等 artifact。
- `simulation_status` 负责读取当前 case、plan、job 和 artifact 状态。

## 上游与下游

上游：

```text
wrf-execution
  ↓
wrf-job-monitoring
```

下游成功：

```text
wrf-job-monitoring
  ↓
wrf-output-collection
```

下游失败：

```text
wrf-job-monitoring
  ↓
wrf-diagnosis-and-repair
```

## 目标

`wrf-job-monitoring` 的目标是：

```text
持续追踪 WRF 作业状态，读取关键日志，判断运行是否完成，并把作业状态稳定地写回 case、plan 和 job。
```

具体目标：

- 根据 `job_id`、`remote_job_id`、`remote_run_dir` 恢复作业上下文。
- 查询远程调度器状态，例如 Slurm、PBS 或本地 backend。
- 检查 geogrid、ungrib、metgrid、real、wrf 各阶段是否完成。
- 读取关键日志文件，例如 `rsl.error.0000`、`rsl.out.0000`、submission log。
- 判断作业状态：`queued`、`running`、`completed`、`failed`、`cancelled`、`unknown`。
- 检查是否生成 wrfout 文件。
- 记录进度、日志摘要和错误片段。
- 更新 job、case、plan 状态。
- 支持断线或页面刷新后继续检查。
- 发现失败时交接给 `wrf-diagnosis-and-repair`。

## 不负责的内容

`wrf-job-monitoring` 不负责：

- 提交新作业。
- 修改 namelist。
- 下载完整 wrfout。
- 做输出物理合理性验证。
- 自动修复错误。

完整结果下载属于 `wrf-output-collection`。

日志诊断和修复属于 `wrf-diagnosis-and-repair`。

## 输入

来自 `wrf-execution` 的交接对象：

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

## Run Context 与 Issue Registry Precheck

`wrf-job-monitoring` 必须通过以下字段恢复上下文：

```text
project_id
case_id
wrf_run_id
job_id
remote_job_id
remote_run_dir
```

阶段开始前应读取 WRF issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes wrf-job-monitoring
```

用途：

- 将历史上确认过的 rsl、real、metgrid、调度器和输出检测问题加入日志匹配重点。
- 对已知的非致命 warning 做解释，但不能把失败状态改成成功。
- registry 只辅助监控和诊断交接，不替代 scheduler、文件和日志检查。

## 输出

仍在运行：

```json
{
  "status": "running",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_job_monitoring",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "remote_job_id": "123456",
    "scheduler_state": "RUNNING",
    "progress": {
      "current_phase": "wrf",
      "last_log_time": "2026-06-18T19:10:00+08:00",
      "detected_outputs": ["wrfout_d01_2024-07-10_00:00:00"]
    }
  },
  "next_check_after_seconds": 60
}
```

完成：

```json
{
  "status": "completed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_job_monitoring",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "remote_job_id": "123456",
    "scheduler_state": "COMPLETED"
  },
  "detected_artifacts": [
    {
      "type": "wrfout",
      "domain": "d01",
      "remote_path": "/home/user/WPAgent/runs/chengdu_heat_202407/wrf_001/wrfout_d01_2024-07-10_00:00:00"
    }
  ],
  "next_stage": "wrf-output-collection"
}
```

失败：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_job_monitoring",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "remote_job_id": "123456",
    "scheduler_state": "FAILED"
  },
  "error_summary": {
    "phase": "real",
    "log_file": "rsl.error.0000",
    "excerpt": "FATAL CALLED FROM FILE ..."
  },
  "log_artifacts": [
    {
      "type": "rsl_log_excerpt",
      "status": "available"
    }
  ],
  "recommended_next_stage": "wrf-diagnosis-and-repair"
}
```

状态未知：

```json
{
  "status": "unknown",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_job_monitoring",
  "reason": "远程调度器未返回该 job，运行目录仍存在。",
  "recommended_action": "inspect_remote_run_dir"
}
```

## Capability 内部模块

建议目标目录：

```text
code/V4/app/capabilities/wrf_job_monitoring/
  __init__.py
  engine.py
  models.py
  job_context_loader.py
  scheduler_status_checker.py
  phase_detector.py
  log_tail_reader.py
  output_detector.py
  failure_detector.py
  progress_reporter.py
  state_updater.py
  artifact_registrar.py
  recovery_loader.py
  config/
    monitoring_policy.yaml
    phase_patterns.yaml
    log_patterns.yaml
    scheduler_mappings.yaml
  schemas/
    wrf_job_monitoring_request.schema.json
    wrf_job_status.schema.json
    wrf_progress.schema.json
    wrf_monitoring_result.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `engine.py` | 串联上下文加载、调度器查询、阶段识别、日志检查、输出检测和状态更新。 |
| `models.py` | 定义 request、job status、progress、result 等结构。 |
| `job_context_loader.py` | 根据 job_id、case_id、run manifest 恢复上下文。 |
| `scheduler_status_checker.py` | 查询 Slurm、PBS 或 local backend 状态。 |
| `phase_detector.py` | 判断 geogrid、ungrib、metgrid、real、wrf 当前阶段。 |
| `log_tail_reader.py` | 读取关键日志尾部。 |
| `output_detector.py` | 检测 wrfout、met_em、wrfbdy、wrfinput 是否生成。 |
| `failure_detector.py` | 根据调度器状态和日志模式识别失败。 |
| `progress_reporter.py` | 生成结构化进度摘要。 |
| `state_updater.py` | 更新 job、case、plan 状态。 |
| `artifact_registrar.py` | 登记日志摘要、检测到的输出 artifact。 |
| `recovery_loader.py` | 支持断线恢复和状态重建。 |

## wrf_control 目标动作

`wrf-job-monitoring` 阶段主要调用 `wrf_control`。

目标 action：

```text
check_job
inspect_run_phase
detect_outputs
collect_log_excerpt
```

其中：

- `check_job`：查询 WRF job 当前状态。
- `inspect_run_phase`：识别当前运行阶段。
- `detect_outputs`：检测已生成的输出文件。
- `collect_log_excerpt`：收集关键日志摘要。

## remote_control 目标动作

```text
check_scheduler_job
list_remote_dir
tail_remote_file
read_remote_file
```

## job_control 目标动作

```text
get_job
resume_job
update_job_status
mark_job_completed
mark_job_failed
```

## Tool 使用原则

`wrf-job-monitoring` 阶段只使用目标架构中的高层 tools：

```text
wrf_control
remote_control
job_control
case_control
plan_control
artifact_control
simulation_status
```

默认不启用 `web_control`。未知错误应交给 `wrf-diagnosis-and-repair` 后再按需查询外部资料。

本文档不描述任何旧工具复用路径。

## 监控策略

建议配置：

```yaml
polling:
  default_interval_seconds: 60
  long_running_interval_seconds: 300
  max_unknown_checks: 3

log_tail:
  max_lines: 200
  files:
    - rsl.error.0000
    - rsl.out.0000
    - geogrid.log
    - ungrib.log
    - metgrid.log
    - real.log
```

阶段识别：

```yaml
phases:
  geogrid:
    success_patterns:
      - "Successful completion of geogrid"
  ungrib:
    success_patterns:
      - "Successful completion of ungrib"
  metgrid:
    success_patterns:
      - "Successful completion of metgrid"
  real:
    success_patterns:
      - "SUCCESS COMPLETE REAL_EM INIT"
  wrf:
    success_patterns:
      - "SUCCESS COMPLETE WRF"
```

## LLM 使用原则

`wrf-job-monitoring` 少量使用 LLM。

LLM 可以用于：

- 把日志摘要解释给用户。
- 总结当前进度。
- 将错误片段转成简短说明。

LLM 不应该用于：

- 判断作业是否完成。
- 伪造调度器状态。
- 猜测远程文件是否存在。
- 把 failed 改成 running。

状态判断必须由调度器查询、文件检测和日志模式完成。

## Knowledge 使用原则

`wrf-job-monitoring` 少量使用 `knowledge_control`。

适合查询：

- WRF 各阶段成功日志特征。
- 常见失败关键词。
- 调度器状态解释。
- 本项目历史运行阶段经验。

禁止加载知识库全文。

## web_control 使用原则

`wrf-job-monitoring` 默认不使用 `web_control`。

如果日志出现未知错误，应交给：

```text
wrf-diagnosis-and-repair
```

由诊断阶段决定是否启用 `web_control` 查询外部资料。

## 与断线恢复的关系

断线恢复是 `wrf-job-monitoring` 的核心职责之一。

恢复时应通过：

```text
simulation_status
job_control(action="resume_job")
wrf_control(action="check_job")
```

重建：

```text
case_id
plan_id
job_id
remote_job_id
remote_run_dir
scheduler_state
last_known_phase
detected_outputs
last_log_excerpt
```

这样即使前端刷新或网络断开，任务也不会消失。

## 状态流转

`wrf-job-monitoring` 的状态：

```text
new_stage
  ↓
job_context_loaded
  ↓
scheduler_checked
  ↓
remote_run_dir_checked
  ↓
logs_checked
  ↓
outputs_checked
  ↓
queued / running / completed / failed / cancelled / unknown
```

状态含义：

| 状态 | 含义 |
|---|---|
| `new_stage` | 已进入作业监控阶段。 |
| `job_context_loaded` | 已恢复 job、case 和 run manifest 上下文。 |
| `scheduler_checked` | 已查询远程调度器状态。 |
| `remote_run_dir_checked` | 已检查远程运行目录。 |
| `logs_checked` | 已读取关键日志摘要。 |
| `outputs_checked` | 已检测输出文件。 |
| `queued` | 作业仍在排队。 |
| `running` | 作业正在运行。 |
| `completed` | 作业完成。 |
| `failed` | 作业失败。 |
| `cancelled` | 作业已取消。 |
| `unknown` | 状态不明确，需要进一步检查。 |

## 失败返回

作业失败：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_job_monitoring",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "remote_job_id": "123456",
    "scheduler_state": "FAILED"
  },
  "error_summary": {
    "phase": "real",
    "log_file": "rsl.error.0000",
    "excerpt": "FATAL CALLED FROM FILE ..."
  },
  "recommended_next_stage": "wrf-diagnosis-and-repair"
}
```

状态未知：

```json
{
  "status": "unknown",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_job_monitoring",
  "reason": "远程调度器未返回该 job，运行目录仍存在。",
  "recommended_action": "inspect_remote_run_dir"
}
```

失败类型：

| 类型 | 含义 |
|---|---|
| `job_context_missing` | 无法恢复 job 上下文。 |
| `scheduler_unavailable` | 调度器查询失败。 |
| `remote_run_dir_missing` | 远程运行目录不存在。 |
| `log_read_failed` | 日志读取失败。 |
| `job_failed` | 调度器或日志判定作业失败。 |
| `job_unknown` | 调度器和文件状态无法给出确定判断。 |

## 与后续阶段的交接

作业完成后交给 `wrf-output-collection`：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_output_collection",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "status": "completed",
    "remote_run_dir": "/home/user/WPAgent/runs/chengdu_heat_202407/wrf_001"
  },
  "detected_artifacts": [
    {
      "type": "wrfout",
      "domain": "d01",
      "remote_path": "/home/user/WPAgent/runs/chengdu_heat_202407/wrf_001/wrfout_d01_2024-07-10_00:00:00"
    }
  ]
}
```

作业失败后交给 `wrf-diagnosis-and-repair`：

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "next_stage": "wrf_diagnosis_and_repair",
  "job": {
    "job_id": "job_wrf_202407_chengdu_001",
    "status": "failed"
  },
  "error_summary": {
    "phase": "real",
    "log_file": "rsl.error.0000",
    "excerpt": "FATAL CALLED FROM FILE ..."
  }
}
```

## 当前阶段结论

`wrf-job-monitoring` 是状态追踪阶段，不是执行阶段。

一句话定义：

```text
wrf-job-monitoring = 对已提交的 WRF 作业进行可恢复、可追踪的状态监控，并决定进入结果收集还是诊断修复。
```

当前规划只定义目标架构，不表示已经实现。
