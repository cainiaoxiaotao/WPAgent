---
name: palm-job-monitoring
description: PALM SoftwareRun 监控 — 软件运行状态追踪、日志检查
requires_skills:
  - lifecycle-management
tool_groups:
  - palm
  - remote
---

## 职责

持续追踪已提交的 PALM `SoftwareRun` 状态，读取输出日志判断进度和异常，决定进入输出收集、诊断修复或继续等待。

## 进入条件

`palm-execution` 已创建或提交一次 PALM `SoftwareRun`，且尚未进入 `palm-output-collection`。

## 执行流程

1. **查询软件运行状态**：使用 `check_palm_job` 按 `software_run_id` 检查远程状态。
   - 排队中：周期性检查。
   - 运行中：检查进度日志。
   - 完成：进入 `palm-output-collection`。
   - 失败：加载 `recovery-management` 进行恢复路由。
2. **检查关键日志**：
   - `MONITORING/wpagent_palmrun.log`：palmrun 启动、结束和错误信息。
   - `MONITORING/{software_run_id}_rc*`：PALM RUN_CONTROL 进度。
   - 错误日志：如有。
3. **判断完成状态**：
   - PALM 正常结束。
   - 输出文件生成且大小合理。
4. **登记监控结果**：
   - 更新 `SoftwareRun.lifecycle_status`。
   - 必要时更新当前 `WorkflowStep.lifecycle_status`。
   - 将日志、远程调度器编号或输出文件登记为 `Artifact` / `ExternalRef`。

## 关键工具

- `check_palm_job`：查询 PALM SoftwareRun 状态并更新运行记录。
- 远程文件读取工具：读取 PALM 日志和输出目录。
- 始终使用 `software_run_id` 定位运行记录。

不要再要求使用旧作业记录工具或旧计划工具。

## 注意事项

- PALM 运行时间可能很长，设置合理的轮询间隔。
- 运行失败后先诊断再重试。
- 网络断开后通过 `software_run_id`、`ExternalRef` 或远程调度器编号恢复上下文。
- 不使用 `trial_001` 或共享 PALM 目录猜测进程和日志；监控目录只能来自当前 SoftwareRun。
- 监控 smoke test 时，重点看是否进入 `time-stepping`、是否出现 `left` 进度、是否完成归档输出。不要因 `OUTPUT` 目录在运行过程中暂时为空而判定失败；PALM 常先写临时目录，结束后由 `palmrun` 归档到 `JOBS/{software_run_id}/OUTPUT`。
- 如果本地 SoftwareRun 状态已经被标记为 failed，但远程 `mpirun ./palm` 仍在运行，说明本地同步或超时处理脱节。此时优先以远程进程和 `JOBS/{software_run_id}/MONITORING/wpagent_palmrun.log` 为准，恢复监控，不要重复启动同一配置。

## 生命周期路由

监控结果如何映射到 SoftwareRun 和 WorkflowStep，统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [状态与业务阶段规则](../lifecycle-management/references/lifecycle-operations.md)。监控 Tool 维护 SoftwareRun；LLM 只在业务完成条件明确时更新 WorkflowStep。
