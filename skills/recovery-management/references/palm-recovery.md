# PALM 恢复

本文件用于 PALM 运行失败、PALM 输出验证失败、RUN_CONTROL 异常或用户目标未满足后的诊断和修复决策。

## 触发条件

以下任一情况触发 PALM 恢复：

- `run_palm` 或 `check_palm_job` 报告作业失败。
- `validate_palm_output` 或 `validate_output` 的 L1/L2/L3 gate 不通过。
- `check_guard` 发现 NaN、日志错误或变量物理范围异常。
- `check_requirement` 表明输出时间间隔、变量或目标范围不满足需求。

## 证据收集

优先收集这些证据：

- `MONITORING/{software_run_id}_rc*` 中的 RUN_CONTROL。
- `MONITORING/wpagent_palmrun.log` 和错误日志。
- PALM namelist，如 `PARIN`。
- static driver 和 dynamic driver artifact 及 provenance。
- 失败的 validation report。
- 远程运行目录、关键输出文件和本地归档 artifact。

## 失败类型

- driver 错误：static/dynamic artifact 损坏、不一致或时间覆盖不足。
- namelist 错误：参数不正确，或与 driver 冲突。
- 资源错误：内存不足、MPI 配置错误、队列资源不足。
- 数值发散：NaN、Inf 或不稳定信号。
- 输出异常：文件损坏、变量缺失、时间间隔不满足。
- 数据覆盖不足：driver 时间或空间范围不够。

## 处理流程

```text
PALM 失败或质量门不通过
→ 将当前 WorkflowStep 标记为 failed 或 blocked
→ 收集 RUN_CONTROL、palm_stdout、namelist、driver artifact 和 validation report
→ 判断是 driver、namelist、资源、数值稳定性还是输出收集问题
→ 查询知识库中的相似失败模式
→ 生成诊断结论、置信度和修复建议
→ 需要重试时进入 PALM 重试提示词
→ 回到合适 WorkflowStep
```

## 常见诊断方向

- `.palm.config.default does not exist`：这是 `palmrun` 运行时配置查找问题。当前 `run_palm` 会按 `config/user_config.yaml` 的 `palm.home` 读取配置，并暂存到本次 `JOBS/{software_run_id}/.palm.config.*`；优先重新调用 `run_palm` 验证，不要直接要求用户手动在远程 `$HOME` 下创建 `.palm.config.*` 符号链接。
- driver 与 namelist 网格不一致：回到 `palm-driver-generation` 或 `palm-namelist-generation`。
- dynamic driver 能打开但 PALM 报输入无效，或检查发现关键大气变量全为 `_FillValue` / `-9999`：回到 `wrf4palm-workflow`，优先核对 static driver 日志中的 `origin_z` 是否正确传入 `palm_z_origin`，再检查中心点、投影、网格和 WRF 覆盖范围。
- `PAC0071`、`poisfft`、`number of gridpoints along x must be even`：`psolver='poisfft'` 要求 `nx+1` 为偶数，回到 `palm-namelist-generation` 调整 `nx` 或求解器。若保留当前 static/dynamic driver 网格，优先重新调用 `generate_palm_namelist` 并设置 `palm_psolver='multigrid'`，不要原地改旧 ConfigVersion。
- `PAC0239`、`multigrid`、`non-uniform number of gridpoints`，或 `parallel_contract` 报 `multigrid with current palm.mpi_ranks`：当前 MPI 分解与网格点数不兼容。如果 static/dynamic driver 和 namelist 网格已经一致，不要优先修改 `nx/ny`，因为这会破坏 driver 契约；小规模调试优先重新调用 `run_palm` 并设置 `mpi_ranks_override=1`，只覆盖本次运行。正式长时段运行再根据目标资源重新规划 MPI 与网格。
- `more than one surface type` 或地表类型冲突：static driver 的 vegetation/pavement/water 出现重叠，回到 `palmpy-workflow` 修复土地利用映射或 surface_fraction。
- static/dynamic driver 修复后不得覆盖旧 Artifact，也不得绕过 `run_palm` 直接执行 `palmrun`；应使用 `publish_artifact` 发布新的 driver Artifact，并传入远程 case 目录下的 `remote_target_path`，再用新 Artifact ID 调用 `run_palm`。
- `DRV0018`、`pavement_type=0`、`pavement_pars`：这是 static driver 地表参数不完整，不是 namelist 普通参数缺失。必须回到 `palmpy-workflow` 或 static driver 产物修复；不要在 `palm_p3d` 中添加 `pavement_pars`、`pavement_type`、`pavement_heat_capacity`。
- `PAC0247` 且日志指向 `do3d_at_begin` / `do2d_at_begin`：回到 `palm-namelist-generation` 重新生成不含旧参数的 ConfigVersion。
- `PAC0247` 且日志指向 `dt_data_output`、`dt_dots`、`data_output_pr` 或 `data_output` 附近：不要直接断言这些 `dt_*` 参数废弃。先检查 `data_output_pr` / `data_output` 是否写成了未加引号的 `u,v,w`；正确格式是 `'u', 'v', 'w'`。修复方式是重新调用 `generate_palm_namelist` 创建新 ConfigVersion，并再运行 `validate_palm_config`。
- 任何配置修复都必须创建新的 ConfigVersion，并把旧版本作为 `parent_config_version_id`；不得原地修改 active ConfigVersion 文件。
- dynamic driver 时间覆盖不足：回到 `wrf4palm-workflow` 或 `data-preparation`。
- NaN / Inf：检查时间步长、CFL、边界条件和初始场。
- 输出变量缺失：回到 `palm-namelist-generation` 修改输出设置。
- 资源不足：调整并行配置、网格规模或运行时长，但影响用户目标时必须确认。

## 可用工具

- `diagnose_palm_log(software_run_dir=...)`：分析当前 SoftwareRun 的 `MONITORING` 日志；目录使用 `check_palm_job` 或 SoftwareRun 元数据记录的远程运行目录。
- `diagnose_failure` / `diagnose_palm_failure`：综合质量门和日志诊断。
- `get_qloop_status`：读取诊断状态。
- `search_knowledge`：查询历史修复经验。
- `update_workflow_step_status`：记录原步骤的阻塞、恢复或不可恢复结论。
- 修复配置后重新调用对应的 `run_palmpy`、`run_wrf4palm` 或 `run_palm`；重试必须创建新的 `SoftwareRun`。

## 注意事项

- 不要把“缺少输入”伪装成技术错误。
- 如果 driver artifact 与 namelist 不一致，优先回到 `palm-driver-generation`。
- 区域或时间不足应回到 `data-preparation`，不宜在诊断中擅自放大或缩小计算目标。
- 同类错误多次失败应停止，并说明需要人工判断。
- 每次重试保留失败记录和配置 provenance。
