# palm-output-collection Skill 规划

## 当前定位

`palm-output-collection` 是 `palm-job-monitoring` 之后、`palm-output-validation` 之前的阶段。

它负责在 PALM 作业完成后收集、下载和登记 PALM 输出、日志、配置、driver 和 run manifest。

## 类型定义

```text
Skill：palm-output-collection
Capability：palm_output_collection
主要 Tools：palm_control、remote_control、artifact_control、case_control、plan_control、job_control、simulation_status
核心 action：palm_control(action="collect_outputs")
运行位置：palm-job-monitoring 之后，palm-output-validation 之前
```

## 目标

```text
将已完成 PALM 作业的输出产物收集为可追踪 case artifact。
```

具体目标：

- 读取 completed PALM job。
- 枚举输出目录、日志、配置和 driver。
- 下载或登记输出。
- 做基本完整性检查。
- 登记 PALM output artifact。
- 交接给 `palm-output-validation`。

## 本地保存与远程清理

PALM 输出下载后应保存到本地 project / case / run 目录：

```text
data/projects/{project_id}/cases/{case_id}/palm/runs/{palm_run_id}/
```

建议子目录：

```text
outputs/
logs/
config/
drivers/
manifests/
reports/
```

必须随附说明信息：

| 文件 | 内容 |
|---|---|
| `manifest.json` | project、case、session、palm_run_id、job、远程路径、本地路径、输入 artifact、输出 artifact。 |
| `collection_report.json` | 下载清单、校验结果、失败文件、清理结果。 |
| `README.md` | 给用户看的输出说明、变量说明和后续验证状态。 |

远程服务器只作为计算资源。确认本地下载、checksum / size 校验和 artifact 登记完成后，应清理远程大文件，例如：

```text
OUTPUT/
MONITORING/
RESTART/
大的 NetCDF 输出
临时 driver 副本
```

清理必须有保护条件：

- 只清理当前 `palm_run_id` 对应目录。
- 不能删除共享输入数据、软件安装目录或其他 case 的输出。
- 清理前必须确认本地 manifest 已写入，且必需 artifact 状态为 `available`。
- 清理失败不应影响已完成的本地归档，但应返回 warning。

## Stage Issue Registry Precheck

阶段开始前应读取 PALM issue-resolution registry 中满足以下条件的记录：

```text
status = confirmed
applies_to_stages includes palm-output-collection
```

用途：

- 提前识别历史上出现过的 PALM 输出路径差异、传输中断、文件过大、变量文件遗漏和清理误删风险。
- 生成 collection preflight 检查项和 cleanup guard。
- registry 不能替代 checksum、文件大小、NetCDF 可读性和 artifact 登记检查。

## 输出

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_output_collection",
  "artifacts": [
    {
      "artifact_id": "palm_output_v1",
      "type": "palm_output",
      "path": "data/projects/project_chengdu/cases/chengdu_heat_202407/palm/runs/palm_run_001_20260618T210000/outputs/",
      "status": "available"
    }
  ],
  "next_stage": "palm-output-validation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_output_collection/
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
  schemas/
    palm_output_collection_request.schema.json
    palm_output_artifact.schema.json
    palm_output_collection_result.schema.json
```

## Tool 使用原则

```text
palm_control
remote_control
artifact_control
case_control
plan_control
job_control
simulation_status
```

默认不启用 `web_control`。

## 当前阶段结论

```text
palm-output-collection = 收集并登记已完成 PALM 作业的输出产物。
```

当前规划只定义目标架构，不表示已经实现。
