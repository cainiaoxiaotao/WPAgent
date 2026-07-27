---
name: wrf-job-monitoring
description: WRF SoftwareRun 监控 — 软件运行状态追踪、日志关键信号检查
requires_skills:
  - lifecycle-management
tool_groups:
  - wrf
  - remote
---

## 职责

持续追踪已提交的 WRF `SoftwareRun` 状态，读取 rsl 日志判断运行进度和异常信号，决定进入输出收集、诊断修复或继续等待。

## 进入条件

`wrf-execution` 已创建或提交一次 WRF `SoftwareRun`，且尚未进入 `wrf-output-collection`。

## 执行流程

1. **查询软件运行状态**：使用 `check_wrf_job` 按 `software_run_id` 检查远程状态。
   - 排队中：等待，周期性检查。
   - 运行中：检查进度日志。
   - 完成：进入 `wrf-output-collection`。
   - 失败：加载 `recovery-management` 进行恢复路由。
   - 未知：尝试从 `RuntimeContext`、`SoftwareRun.external_ref_ids` 或远程调度器信息恢复上下文。
2. **读取关键日志**：检查 `rsl.error.0000` 和 `rsl.out.0000` 中的信号。
   - 查找 FATAL、CFL、NaN、不稳定信号。
   - 确认 ungrib、metgrid、real、wrf 各阶段正常完成。
3. **判断完成状态**：
   - `wrf.exe` 正常结束，出现 `SUCCESS COMPLETE WRF` 或等价信息。
   - `wrfout` 文件生成且大小合理。
4. **登记监控结果**：
   - 更新 `SoftwareRun.lifecycle_status`。
   - 必要时更新当前 `WorkflowStep.lifecycle_status`。
   - 将日志、远程调度器编号或输出文件登记为 `Artifact` / `ExternalRef`。

## 关键工具

- `check_wrf_job`：查询 WRF SoftwareRun 状态并更新运行记录。
- 远程文件读取工具：读取 rsl 日志和输出目录。
- 始终使用 `software_run_id` 定位运行记录。

不要再要求使用旧作业记录工具或旧计划步骤工具。

## 注意事项

- 作业可能因资源限制长时间排队，设置合理的超时阈值。
- `rsl.error.0000` 中有少量 warning 是正常的，关注 FATAL 和持续 CFL。
- 运行失败后不要立即重试，先加载 `recovery-management` 进行恢复路由。
- 网络断开后应能通过 `software_run_id`、`ExternalRef` 或远程调度器编号恢复上下文。

## 生命周期路由

监控结果如何映射到 SoftwareRun 和 WorkflowStep，统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [状态与业务阶段规则](../lifecycle-management/references/lifecycle-operations.md)。监控 Tool 维护 SoftwareRun；LLM 只在业务完成条件明确时更新 WorkflowStep。
