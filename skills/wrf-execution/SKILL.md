---
name: wrf-execution
description: WRF 执行 — 运行前检查、作业提交、状态登记
requires_skills:
  - lifecycle-management
step_patterns:
  - run_wrf
  - check_wrf_job
tool_groups:
  - wrf
  - remote
  - execution
---

## 职责

在远程服务器上准备运行目录，提交 WPS（geogrid/ungrib/metgrid）、real.exe 和 wrf.exe，创建可追踪的 `SoftwareRun` 状态。

每一次执行都必须有清晰的运行边界：当前 `SimulationCase`、当前 `SoftwareRun`、当前配置版本、当前远程运行目录和当前输出文件必须互相对应。不得把远程目录中已有的旧 `met_em`、`wrfinput`、`wrfbdy`、`wrfout`、`rsl.*` 或 `SUCCESS COMPLETE WRF` 当成本次运行结果。

## 进入条件

wrf-namelist-validation 通过后，wrf-job-monitoring 之前。

执行前必须读取当前 `SimulationCase.metadata.hard_constraints`、`success_criteria` 和 `forbidden_downgrades`。执行阶段只能兑现配置和用户目标，不能重新解释或降低目标。

## 分文件

- 用户要求融合雷达数据、雷达同化、CDWL 同化或 `namelist.input` 启用 `obs_nudge_opt` 时，参考 [WRF 雷达 FDDA 跨阶段流程](../simulation-planning/references/radar-fdda-workflow.md) 中的执行阶段要求；本 Skill 只负责按配置完成 WPS、`OBS_DOMAIN*` 准备、real.exe、wrf.exe 和观测读入验证。

## 执行流程

1. **确认校验通过**：核实 namelist validation artifact 已通过，禁止跳过校验直接运行
2. **确认运行身份**：确认当前生命周期范围，且 `wps_namelist` 与 `wrf_namelist` 各有一个 active ConfigVersion
3. **检查运行环境**：确认远程服务器磁盘空间、WRF 可执行文件存在
4. **确认远程运行边界**：
   - 每次运行必须使用当前 `software_run_id` 对应的独立远程运行目录：`runs/{software_run_id}`
   - 运行前检查当前运行目录中的旧 `met_em`、`wrfinput`、`wrfbdy`、`wrfout`、`rsl.*` 和日志文件
   - 若旧文件存在，必须清理当前运行目录或改用新的隔离目录；不得复用旧输出判断本次成功
5. **标准执行入口**：必须使用 `run_wrf` 工具执行标准 WRF 流程：
   - WPS 探测阶段使用 `mode="wps_only"`，只绑定 active 的 `wps_namelist`，成功条件是本次独立 WPS 目录生成 `met_em` 并返回 `met_em_metadata`，不要求 `namelist.input` 或 wrfout
   - 完整运行使用 `mode="real"`；如果前面已有 WPS-only 探测运行，必须传入 `source_wps_software_run_id` 复用它的 `met_em`，然后执行 `met_em` 数据 gate → `OBS_DOMAIN*` 准备 → real.exe → wrf.exe
   - 只有在没有 WPS-only 探测运行且已经有成对校验通过的 WPS/WRF 配置时，`mode="real"` 才可以重新执行 geogrid → ungrib → metgrid → real.exe → wrf.exe
    - 复用已有远程输出才使用 `mode="reuse"`
    - 通过 `input_artifact_ids` 传入本次实际使用的 ERA5、雷达 `.obs` 等输入；FDDA 场景不得省略雷达 Artifact
6. **诊断失败原因**：`run_wrf` 失败时，先阅读返回的 `stage`、`remote_dirs`、`log_paths`、`stdout_tail`、`stderr_tail` 和 `phases`
7. **失败路由**：
   - `stage="fdda_precheck"` 或 `stage="fdda_prepare"`：回到 data-preparation 或 wrf-namelist-generation，不能改跑非 FDDA
   - `stage="met_em_gate"`：回到 `wrf-namelist-generation` 创建新的 WRF ConfigVersion；不得继续执行 real.exe，也不得原样重试
   - `stage="real"`：加载 `recovery-management` 进行恢复路由
   - `stage="wrf"`：加载 `recovery-management` 或继续 `wrf-job-monitoring`，视运行是否仍在进行决定
   - 缺少目标输出：进入 wrf-output-validation failed，不报告成功
8. **登记 SoftwareRun**：记录调度系统返回的外部作业编号、远程运行目录、日志路径和输入产物
9. **更新状态**：更新 `SoftwareRun` 和当前 `WorkflowStep` 状态，交接给 wrf-job-monitoring

## 雷达 FDDA 执行纪律

- 用户要求“融合雷达数据”“雷达同化”“CDWL 同化”或等价目标时，默认采用 WRF FDDA / obs nudging 路径，并在 data-preparation、wrf-namelist-generation 和 wrf-execution 之间保持连续。
- 用户已经明确要求融合雷达数据时，不允许自动降级为非 FDDA 普通 WRF 运行。
- data-preparation 阶段应先提供 `.obs`；`OBS_DOMAIN*` 通常在本次 WPS 生成 `met_em` 后、real.exe 前由 `run_wrf` 准备。
- 如果缺少雷达 `.obs`、FDDA namelist 参数或 `OBS_DOMAIN*` 生成失败，应在 WRF 主运行前阻止执行并明确列出缺失项。
- WRF 正常完成且预期 `wrfout` 已生成，但日志只能确认 obs nudging 已启用、无法取得观测计数时，FDDA 状态记为 `unconfirmed`，不得把 SoftwareRun 改为 failed。该证据缺口交给输出验证阶段补充，用户要求雷达融合时也不得把 `unconfirmed` 报告为“FDDA 已验证成功”。
- 可以向用户建议其它融合方法或后续优化方案，但不能把建议替代为当前任务的执行结果。

## 成功边界

- `mode="wps_only"` 只代表 WPS 阶段成功，通常不能代表用户的完整模拟需求已经成功。
- 完整 WRF 成功必须至少满足：本次 `real.exe` 生成 `wrfinput_d*` / `wrfbdy_d01`，本次 `wrf.exe` 生成所需 `wrfout_d*`，本次日志显示正常完成，且输出文件属于当前 `SoftwareRun`。
- FDDA 验证是与软件执行结果并列的证据状态：`confirmed` 表示已确认观测读入，`unconfirmed` 表示已启用但证据不足。`unconfirmed` 不推翻完整 WRF 的软件执行成功，但会保留为后续 L3/L4 验证事项。
- 最终是否成功以用户需求为准。如果用户要求 1 km 输出、特定 domain、指定时段、雷达融合或后续 PALM 驱动场，则这些目标都必须满足，不能只因为程序运行结束就报告成功。

## 关键工具

- `run_wrf`：提交 WPS/WRF 标准运行流程
- `check_remote_env`：运行前环境检查
- 生命周期记录工具：创建或更新 `SoftwareRun`、`WorkflowStep` 和相关 `Artifact`
- `upload_file`：上传 namelist 和数据
- `ssh_execute`：仅用于诊断，不作为 WPS/WRF 标准执行入口

## 注意事项

- 运行前确认 namelist 已通过校验，不可跳过
- 不要用 `ssh_execute` 手动拼接 geogrid、ungrib、metgrid、real.exe、wrf.exe 的标准运行流程
- `ssh_execute` 只用于只读检查、查看日志、确认目录、清理当前 `SoftwareRun` 运行目录或轻量诊断；不得操作其它案例、其它运行或用户未授权目录
- 不得用 `ssh_execute` 生成 namelist、转换雷达数据、生成 OBS_DOMAIN、拼接 WPS/WRF 主流程或绕过 `run_wrf`
- geogrid/ungrib/metgrid/real/wrf 每一步失败都应根据 `run_wrf` 返回的阶段和日志诊断，而不是盲目重试
- `run_wrf` 返回 `retryable=false` 时，禁止用相同 ConfigVersion、相同输入和相同来源 WPS 目录原样重试；必须先加载对应 Skill 修改配置、数据或运行环境
- 记录完整的 run manifest（版本、路径、时间戳）
- 大区域长时间模拟需要预估运行时长和磁盘空间
- wrfout 文件由远程服务器写入，不要通过 SSH 下载完整文件进行读取

## 生命周期路由

执行前读取 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [SoftwareRun 字段规则](../lifecycle-management/references/lifecycle-model.md) 和 [业务阶段判定](../lifecycle-management/references/lifecycle-operations.md)。`run_wrf` 自动绑定 active 的 WPS/WRF ConfigVersion、输入、输出、日志和外部引用；失败后统一路由 `recovery-management`。
