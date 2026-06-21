# palm-job-monitoring Skill 规划

## 当前定位

`palm-job-monitoring` 是 `palm-execution` 之后、`palm-output-collection` 之前的阶段。

它负责持续追踪 PALM 作业状态，读取关键日志，判断运行是否完成、失败、取消或未知。

## 类型定义

```text
Skill：palm-job-monitoring
Capability：palm_job_monitoring
主要 Tools：palm_control、remote_control、job_control、case_control、plan_control、artifact_control、simulation_status
核心 action：palm_control(action="check_job")
运行位置：palm-execution 之后，palm-output-collection 之前
```

## 目标

```text
对已提交 PALM 作业进行可恢复、可追踪的状态监控。
```

具体目标：

- 根据 job 和 run manifest 恢复上下文。
- 查询调度器状态。
- 检查 PALM 日志。
- 检测输出文件。
- 识别 failed / completed / running / unknown。
- 更新 case、plan、job 状态。
- 失败时交给 `palm-diagnosis-and-repair`。
- 完成时交给 `palm-output-collection`。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "palm_run_id": "palm_run_001_20260618T210000",
  "job": {
    "job_id": "job_palm_001",
    "remote_job_id": "78910",
    "remote_run_dir": "/remote/WPAgent/projects/project_chengdu/cases/chengdu_heat_202407/palm/runs/palm_run_001_20260618T210000"
  }
}
```

## Run Context 与 Issue Registry Precheck

`palm-job-monitoring` 必须通过以下字段恢复上下文：

```text
project_id
case_id
palm_run_id
job_id
remote_job_id
remote_run_dir
```

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-job-monitoring
```

用途：

- 将历史上确认过的 PALM 日志、driver、调度器、输出检测问题加入日志匹配重点。
- 对已知的非致命 warning 做解释，但不能把失败状态改成成功。
- registry 只辅助监控和诊断交接，不替代 scheduler、文件和日志检查。

## 输出

完成：

```json
{
  "status": "completed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_job_monitoring",
  "detected_artifacts": [
    {
      "type": "palm_output",
      "remote_path": "/remote/WPAgent/projects/project_chengdu/cases/chengdu_heat_202407/palm/runs/palm_run_001_20260618T210000/OUTPUT/"
    }
  ],
  "next_stage": "palm-output-collection"
}
```

失败：

```json
{
  "status": "failed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_job_monitoring",
  "error_summary": {
    "log_file": "palm.log",
    "excerpt": "PALM terminated with error ..."
  },
  "recommended_next_stage": "palm-diagnosis-and-repair"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_job_monitoring/
  __init__.py
  engine.py
  models.py
  job_context_loader.py
  scheduler_status_checker.py
  log_tail_reader.py
  output_detector.py
  failure_detector.py
  progress_reporter.py
  state_updater.py
  artifact_registrar.py
  recovery_loader.py
  config/
    monitoring_policy.yaml
    log_patterns.yaml
    scheduler_mappings.yaml
  schemas/
    palm_job_monitoring_request.schema.json
    palm_job_status.schema.json
    palm_monitoring_result.schema.json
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

默认不启用 `web_control`。

## 当前阶段结论

```text
palm-job-monitoring = 对已提交 PALM 作业进行可恢复、可追踪的状态监控。
```

当前规划只定义目标架构，不表示已经实现。
