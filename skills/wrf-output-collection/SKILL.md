---
name: wrf-output-collection
description: WRF 输出收集 — 下载 wrfout、日志、namelist 并归档
requires_skills:
  - lifecycle-management
step_patterns:
  - collect_wrf_outputs
  - list_wrf_runs
  - cleanup_wrf_runs
tool_groups:
  - remote
  - wrf
---

## 职责

在 WRF `SoftwareRun` 完成后，从远程运行目录下载 wrfout、rsl 日志、namelist 等产物并登记为 `Artifact`。不判断结果物理合理性。

远程服务器只作为计算和临时缓存空间；本地 Artifact 才是长期归档。下载成功、基本校验成功并登记 Artifact 后，默认清理本次 `SoftwareRun` 在远程产生的临时输出目录。运行失败或收集失败时保留远程目录，用于排错和重试。

## 进入条件

wrf-job-monitoring 确认 `SoftwareRun` 完成后，wrf-output-validation 之前。

## 执行流程

1. **确认可收集性**：优先收集 `SoftwareRun` 已生成的输出；即使执行状态为 failed，也允许收集现存日志和产物用于诊断，但收集工具不得改变 SoftwareRun 的执行状态
2. **收集产物清单**：
   - wrfout_d0*_* 文件（关键输出）
   - rsl.error.0000 / rsl.out.0000（运行日志）
   - namelist.input / namelist.wps（配置备份）
   - 其他辅助文件
3. **下载到本地**：
   - 必须优先使用 `collect_wrf_outputs` 工具下载 wrfout 到本地归档
   - 不要用 `ssh_execute + download_file` 手工拼接 WRF 输出下载流程；`download_file` 的远程路径默认相对于远程 `SimulationCase` case root，不是相对于 WRF 软件运行目录
   - `collect_wrf_outputs` 会基于远程普通文件生成清单，排除符号链接，打包后下载、解压、校验文件数和 wrfout 是否存在
   - 大文件下载失败时，先读取 `collect_wrf_outputs` 返回的 `remote_output_manifest_preview`、`remote_archive_bytes`、`collect_error`，不要自行猜测路径
4. **登记 Artifact**：将下载路径和文件清单登记为当前 `SimulationCase` 或 `WorkflowStep` 的输出产物
5. **清理远程**：
   - 本地下载成功、文件非空、Artifact 登记成功后，默认删除当前 `SoftwareRun` 的远程运行目录 `runs/{software_run_id}`
   - 如果下载失败、校验失败或 Artifact 登记失败，不删除远程目录
   - 只允许清理当前 `software_run_id` 对应目录，不得清理其它案例或其它运行
6. **交接**：更新当前 `WorkflowStep`，进入 wrf-output-validation

再次调用收集工具时，若远程目录已被成功清理但 SoftwareRun 已关联可用的本地 `wrf_output` Artifact，应返回“已收集”，不得报告远程目录缺失失败，也不得重新下载。

## 远程清理范围

清理对象必须限定为某一次软件运行产生的数据。常见文件类型如下：

| 软件 | 运行前可清理 | 成功收集后可清理 | 失败时处理 |
| --- | --- | --- | --- |
| WPS | `met_em*`、`FILE:*`、`GRIBFILE.*`、`geo_em*`、`geogrid.log`、`ungrib.log`、`metgrid.log` | 当前运行目录中的 WPS 临时副本 | 保留日志和关键中间文件 |
| WRF | `wrfout*`、`wrfrst*`、`rsl.*`、`wrfinput*`、`wrfbdy*`、`wrf_stdout.log`、本次 `namelist.input` 副本 | 当前运行目录中的 WRF 输出缓存 | 保留完整运行目录排错 |
| WRF-FDDA | `OBS_DOMAIN*`、雷达 `.obs` 副本、FDDA 中间文件 | 本地归档成功后可删除远程副本 | 保留，方便检查融合失败原因 |
| PALM | `RUN_CONTROL`、`*.nc`、`MONITORING`、`OUTPUT*`、日志文件 | 当前 PALM run 目录 | 保留失败 run |
| PALMPY / WRF4PALM | 静态驱动、动态驱动、中间 NetCDF、转换日志 | 本地归档成功后删除远程临时副本 | 保留失败转换目录 |

远程有用文件在收集成功前必须保留；只有确认本地 Artifact 可用后，才删除远程临时副本。

## 关键工具

- `collect_wrf_outputs`：下载 WRF 输出
- `list_wrf_runs`：列出已有 WRF 运行输出
- `check_download_progress`：检查下载进度
- `cleanup_wrf_runs`：清理远程输出
- 生命周期记录工具：登记 `Artifact` 并关联当前 `SoftwareRun` 或 `WorkflowStep`

## 注意事项

- wrfout 文件可能很大（数 GB），优先只下载所需 domain 和时间步
- 下载前先检查本地是否已有（避免重复下载）
- 确认文件完整性（大小比对、checksum）
- v4 格式：每个 `SoftwareRun` 的 wrfout、namelist、rsl 日志必须下载到本地归档
- 如果用户要求完整 WRF 成果，收集到 WPS 中间文件不能代表任务成功，只能作为中间 Artifact
- 远程生成了 `wrfout` 不等于输出收集完成；只有本地目录存在、至少包含 `wrfout_d0*`、Artifact 登记成功并回填到 `SoftwareRun.output_artifact_ids`，当前输出收集阶段才可完成
- 输出收集只拥有收集状态和 Artifact 关系，不拥有 SoftwareRun.lifecycle_status。不得把 failed 改为 completed，也不得把 completed 改为 failed。
- 如果 `collect_wrf_outputs` 失败但远程 `wrfout` 已存在，当前步骤应保持 `blocked`，并把失败原因交给 `recovery-management`，不要向用户报告“已经完整下载”

## 生命周期路由

输出收集时遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [Artifact、SoftwareRun 与 WorkflowStep 关联规则](../lifecycle-management/references/lifecycle-operations.md)。收集 Tool 自动登记并回填 Artifact，LLM 不手工编造产物 ID。
