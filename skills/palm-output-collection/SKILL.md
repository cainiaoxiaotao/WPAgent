---
name: palm-output-collection
description: PALM 输出收集 — 下载 PALM 结果、日志并归档
requires_skills:
  - lifecycle-management
tool_groups:
  - palm
  - remote
---

## 职责

在 PALM `SoftwareRun` 完成后，从远程运行目录下载输出文件、日志、driver 和运行配置，登记为 `Artifact`。

## 进入条件

palm-job-monitoring 确认 `SoftwareRun` 完成后，palm-output-validation 之前。

## 执行流程

1. **确认运行完成**：核实 `SoftwareRun` 状态为 completed
   - 如果 `run_palm` 返回中已有 `collection.status="ok"`，说明本地输出 Artifact 已经登记完成，只需读取返回的 `artifact_id` 和 `local_output_dir`，不要重复下载。
   - 如果 `run_palm` 返回 `collection.status` 失败、缺失，或用户明确要求重新收集，才调用本 Skill 补做输出收集。
2. **收集产物清单**：
   - PALM NetCDF 输出文件
   - `MONITORING` 下的 RUN_CONTROL、palmrun 标准输出和错误日志
   - static/dynamic driver `Artifact`
   - namelist、run manifest
3. **下载到本地**：
   - 使用 `collect_palm_outputs` 工具下载 PALM 输出；工具只读取 SoftwareRun 记录的独立远程目录，并在本地 Artifact 登记成功后默认删除该目录
   - 使用 `collect_wrf_outputs` 下载关联的 WRF 输出（如适用）
4. **登记 Artifact**：登记下载路径和文件清单
5. **交接**：更新当前 `WorkflowStep`，进入 palm-output-validation

## 关键工具

- `collect_palm_outputs`：下载 PALM 输出
- `collect_wrf_outputs`：收集关联的 WRF 输出
- 生命周期记录工具：登记 `Artifact` 并关联当前 `SoftwareRun` 或 `WorkflowStep`

## 注意事项

- PALM 输出可能包含大量小文件，注意传输效率
- 确认下载完整性（checksum 或文件大小比对）
- 已由 `run_palm` 自动收集成功的 SoftwareRun，不重复调用 `collect_palm_outputs`；重复收集可能因远程目录已按默认策略清理而失败。
- 下载或 Artifact 登记失败时保留远程 SoftwareRun 目录供排错，不得提前清理
- 只有明确需要保留远程副本时，才将 `delete_remote_after_collect` 设为 `false`
- 远程目录必须严格等于当前 SoftwareRun 的 `JOBS/{software_run_id}`；不从共享目录或历史案例猜测输出
- 对 PALM smoke test，收集成功的最低门槛是：本地目录存在 `OUTPUT/*.nc`，NetCDF 可读，且 `time` 维度覆盖约 `60 s` 到 `300 s` 的 5 个输出时次。满足该门槛只能说明链路可运行，不能说明用户的正式模拟任务已经完成。

## 生命周期路由

输出收集时遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [Artifact、SoftwareRun 与 WorkflowStep 关联规则](../lifecycle-management/references/lifecycle-operations.md)。收集 Tool 自动登记并回填 Artifact，LLM 不手工编造产物 ID。
