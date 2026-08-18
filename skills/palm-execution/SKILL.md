---
name: palm-execution
description: PALM 执行 — 运行前检查、作业提交、状态登记
requires_skills:
  - lifecycle-management
step_patterns:
  - run_palm
  - check_palm_job
tool_groups:
  - palm
  - remote
  - execution
---

## 职责

在远程服务器上准备 PALM 运行目录，绑定 namelist 和 driver `Artifact`，提交 PALM 软件运行，建立可恢复的 `SoftwareRun` 状态。

## 进入条件

palm-namelist-validation 通过后，palm-job-monitoring 之前。

对 WRF 驱动 PALM 的任务，PALM 执行前必须已经完成 WRF4PALM。也就是说，`input_artifact_ids` 中必须包含由 `run_wrf4palm` 生成并通过有效值检查的 `palm_dynamic_driver` Artifact。没有这个 Artifact 时，不能启动 `run_palm`，应返回 [palm-driver-generation](../palm-driver-generation/SKILL.md) 和 [wrf4palm-workflow](../wrf4palm-workflow/SKILL.md) 补做 dynamic driver。

执行前必须再次对照 [PALM driver 与网格契约](../palm-driver-generation/references/palm-driver-contract.md)。如果 namelist、static driver 或 dynamic driver 中任何一个缺失、不一致或未验收，不得启动 PALM。

## 执行流程

1. **确认校验通过**：核实 namelist validation artifact 已通过
2. **检查运行环境**：使用 `check_palm_env(scope="palm")` 确认 `palmrun`、PALM 配置、系统 MPI、JOBS 目录和 RRTMG 公共输入就绪
3. **先做 smoke test**：
   - 对新的 PALM 区域、新的 static/dynamic driver、新的 namelist 或刚修复过的 WRF4PALM/PALMPY 链路，正式长时段运行前必须先跑 PALM smoke test。
   - smoke test 只缩短时间，不改变空间域、网格、static driver、dynamic driver 和主要物理开关。目标是验证 PALM 能启动、读取 driver、完成积分、生成 NetCDF 输出和完成本地收集，不用于判断科学结论。
   - 推荐 smoke test 配置为 `end_time=300`，也就是 5 分钟；`dt_data_output`、`dt_data_output_av`、`dt_dots`、`dt_dopr` 和主要平均窗口设置为 `60 s`，使 5 分钟测试产生约 5 个输出时次。
   - smoke test 必须创建新的 `palm_namelist` ConfigVersion，并保留正式长时段 namelist 的父子关系。smoke test 成功后，如果用户目标需要长时段结果，必须再创建或激活正式长时段配置运行，不能把 smoke test 当成最终模拟成果。
4. **准备运行目录**：
   - 选择已通过验收的 static driver 和 dynamic driver `Artifact`
   - dynamic driver 必须来自 WRF4PALM 标准工具链，或来自用户明确指定且已验收的既有 WRF4PALM Artifact；不得用普通 wrfout、临时 NetCDF、安装目录文件或旧运行残留文件替代
   - `run_palm` 自动创建 `JOBS/{software_run_id}` 独立目录，并按 PALM I/O 规则暂存 `{software_run_id}_p3d`、`_static`、`_dynamic`
   - namelist 选择 `rrtmg` 时，工具自动绑定服务器配置中的 `_rlw` 和 `_rsw` 公共输入
   - 工具在启动前检查 namelist 与两个 driver 的网格、分辨率、垂直层数、时间覆盖、核心变量有效值以及 `psolver`/MPI 分解约束
   - `run_palm` 会自动探测远程核心数并按当前网格测算最优处理器布局（`-X npex -Y npey`，网格分解约束内尽可能多用核心）。`mpi_ranks_override` 仅用于显式限制本次运行的进程数上限，例如 smoke test 用 `1` 做链路快速验证；正式长时段运行除非必要不得传 `1`，应使用自动测算结果。
   - static driver 的 `x/y` 维度必须等于 namelist `nx+1/ny+1`；dynamic driver 必须采用同一水平维度和分辨率
   - 生成 `SoftwareRun` 标识并记录运行目录、输入产物和尝试次数
5. **提交作业**：使用 `run_palm` 通过服务器标准 `palmrun` 入口提交作业，并通过 `input_artifact_ids` 绑定本次实际使用的 static driver 和 dynamic driver
   - `run_palm` 会根据 `config/user_config.yaml` 中的 `palm.home` 读取 `${palm.home}/.palm.config.{identifier}`，并暂存到本次 `JOBS/{software_run_id}/.palm.config.{identifier}`，使本次运行目录自包含
   - `run_palm` 在 PALM 成功完成后默认自动调用输出收集逻辑，下载 `JOBS/{software_run_id}` 并登记本地 `palm_output` Artifact；返回结果中的 `collection.status="ok"` 表示软件运行和产物落地已经闭环
   - 如果历史日志中出现 `.palm.config.default does not exist`，先重新调用当前版本 `run_palm` 验证，不要直接要求用户在远程 `$HOME` 下创建符号链接
6. **登记 SoftwareRun**：记录调度系统返回的外部作业编号、运行目录和 driver 版本
7. **更新状态**：更新 `SoftwareRun` 和当前 `WorkflowStep` 状态，交接给 palm-job-monitoring

## 关键工具

- `run_palm`：提交 PALM 运行作业
- 生命周期记录工具：创建或更新 `SoftwareRun`、`WorkflowStep` 和相关 `Artifact`

## 注意事项

- 运行前确认 namelist 和 driver `Artifact` 均已通过校验
- 记录完整个 run manifest（driver 版本、namelist 版本、时间戳）
- 大型 PALM 模拟需要估算运行时间和资源需求
- 新区域或新 driver 不直接提交长时段 PALM。先跑 5 分钟 smoke test；只有 smoke test 完成、输出收集完成、NetCDF 可读且关键变量存在时，才进入正式长时段运行或询问用户是否继续。
- `run_palm` 默认会自动收集输出。若返回 `collection.status="ok"`，不要重复调用 `collect_palm_outputs`；若 `collection.status` 失败或缺失，必须进入 `palm-output-collection` 补做收集。
- 如果本地调用超时、API 连接断开或前端中断，但远程 `palmrun/mpirun` 仍在运行，不要把这视为 PALM 物理失败。应使用 `software_run_id` 调用 `check_palm_job` 恢复监控，必要时读取 `JOBS/{software_run_id}/MONITORING/wpagent_palmrun.log`。
- `input_artifact_ids` 必须同时绑定本次实际使用的 `palm_static_driver` 和 `palm_dynamic_driver`；不得引用安装目录或只凭文件名猜测
- `palm_dynamic_driver` 必须已经通过有效值和物理范围检查。关键大气变量全为 `_FillValue`、`-9999`、mask，或出现极端风速、极端位温、异常水汽时，不能启动 PALM，应回到 `wrf4palm-workflow` 重新生成 dynamic driver。不要重用已经被 `palm-output-validation` 判定为不合格的历史 dynamic driver Artifact
- 启动前若发现 `poisfft` 与 `nx+1` 奇偶性不匹配，或 `multigrid` 与当前 MPI 分解不匹配，应回到 `palm-namelist-generation` 调整，不要直接提交作业
- 若 `multigrid` 分解校验失败，先查看 `run_palm` 返回的自动测算布局与错误原因；网格和 driver 一致时不要为并行分解修改 `nx/ny`（会破坏 driver 契约）。`mpi_ranks_override=1` 仅限 smoke test 或网格过小的场景，正式运行应确认自动测算布局后再提交。
- 如果修复了 static/dynamic driver 文件，必须用 `publish_artifact` 发布新的 driver Artifact；发布时传入 `remote_target_path`，目标路径放在远程 SimulationCase 目录下，使新 Artifact 同时具备 `local_file` 和 `remote_file`
- PALM 进程结束但没有非空 NetCDF 输出时仍是失败，不得仅凭提交成功或存在旧输出标记 `SoftwareRun=completed`
- 不得用 `ssh_execute` 直接调用 PALM 二进制或自行改名输入；直接运行会绕过服务器的 MPI、RRTMG、I/O 映射和输出归档配置
- 不得优先要求用户手动修改 `/home/{user}` 下的 `.palm.config.*`；PALM 配置路径由 `run_palm` 和 `user_config.yaml` 管理

## 生命周期路由

执行前读取 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [SoftwareRun 字段规则](../lifecycle-management/references/lifecycle-model.md) 和 [业务阶段判定](../lifecycle-management/references/lifecycle-operations.md)。运行 Tool 自动维护配置、输入、输出、日志和外部引用；失败后统一路由 `recovery-management`。
