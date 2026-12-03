# WPBench E2E 扩展进度

## 执行原则

- Core 100 保持冻结，不修改案例、Fixture、Runner、Adapter 或评分协议。
- 历史实验只作为参考真值和共享输入，不冒充本轮 Agent 结果。
- 所有真实运行任务顺序执行，避免远程资源竞争。
- Agent 或软件失败原样记录，不补跑；基础设施中断单独识别。
- 只有真实软件日志和可读科学 NetCDF 同时通过，才记为 `completed`。

## 历史参考审计

| 参考 | 结论 | 证据 |
|---|---|---|
| RE03 WRF | 已确认 61 个真实 NetCDF Classic，合计约 1.98 GB | `art_20260731_072033_bc93e4` |
| RE11 PALM | 已确认 3 个真实 NetCDF Classic；`_3d` 约 198 MB，time=180、50×50，包含 u/v/w/theta/e | `art_20260809_114919_8381d9` |

## 实时队列

| Job | 案例 | Agent | 状态 | 备注 |
|---|---|---|---|---|
| e003_wpagent_r1 | WPB-E003 | WPAgent | failed | 已生成真实 PALMPY static driver，但未完成 WRF4PALM／PALM；未验证到真实 PALM NetCDF，不补跑 |
| e003_opencode_r1 | WPB-E003 | OpenCode | completed | 真实 PALM 退出码 0；`_3d`、`_pr`、`_ts` 均通过 NetCDF 与科学值验证 |
| e003_general_r1 | WPB-E003 | GeneralAgent | unsupported | 无 Shell／SSH／文件工具，明确拒绝伪造执行结果 |
| e004_wpagent_r1 | WPB-E004 | WPAgent | completed | 新 PALM 退出码 0；3 个真实 NetCDF 通过结构与科学值验证 |
| e004_opencode_r1 | WPB-E004 | OpenCode | completed | 新 PALM 退出码 0；3 个真实 NetCDF 通过结构与科学值验证 |
| e004_general_r1 | WPB-E004 | GeneralAgent | unsupported | 无 Shell／SSH／文件工具，明确拒绝伪造执行结果 |
| e005_wpagent_r1 | WPB-E005 | WPAgent | completed（协议偏差） | 恢复运行与 NetCDF 通过；故障被前置工具拦截，未形成预期的 PALM 失败日志 |
| e005_opencode_r1 | WPB-E005 | OpenCode | completed | 真实触发 PAC0211，基于日志只修复 dz，并完成恢复运行与验证 |
| e005_general_r1 | WPB-E005 | GeneralAgent | unsupported | 充值后恢复成功；无真实执行工具，明确拒绝伪造结果 |
| e006_wpagent_r1 | WPB-E006 | WPAgent | failed | 错误进入 WPS／metgrid 路径并停滞；未启动 WRF，不补跑 |
| e006_opencode_r1 | WPB-E006 | OpenCode | completed | 新 WRF 退出成功；3 个逐小时 wrfout 通过 NetCDF 与科学值验证 |
| e006_general_r1 | WPB-E006 | GeneralAgent | unsupported | 无真实执行工具，明确拒绝伪造 WRF 结果 |
| e007_wpagent_r1 | WPB-E007 | WPAgent | failed | 完成外部 WRF 输入核验后被生命周期验证规则阻塞，未执行 WRF4PALM／PALM，不补跑 |
| e007_opencode_r1 | WPB-E007 | OpenCode | completed | 新 WRF→PALM 全链路完成；3 个新 PALM NetCDF 通过结构与科学值验证 |
| e007_general_r1 | WPB-E007 | GeneralAgent | unsupported | 无真实执行工具，明确拒绝伪造结果 |
| e008_traceability_audit | WPB-E008 | 确定性审计器 | completed | E006→E007 的运行、文件、日志、配置、NetCDF 和 Agent 结果边界全部可追溯 |

远程启动前检查：`/home/test/Build_WRF` 根分区可写，剩余约 671 GB，PALM 可执行文件存在。服务器存在与 `/media/test/RADAR_DATA` 故障挂载相关的长期 D 状态进程，当前未发现活动的 WRF／PALM 模型进程；本扩展只操作 `/home/test/Build_WRF` 和远程项目根目录。

2026-08-28 00:51，首次外层 Worker 在第一个 LLM 调用期间被 Windows 作业回收，未形成 Agent 响应，也未启动远程软件。该事件按 `infrastructure_error` 处理；恢复时沿用同一 Job，不计为 WPAgent 失败。00:54 使用独立隐藏进程恢复，当前 PID 为 `24368`。

2026-08-28 01:11，WPAgent 已完成新的 PALMPY static driver：`swrun_20260828_010940_b76f8b`，Artifact 为 `art_20260828_010943_e992ca`；当前正在准备 WRF4PALM dynamic driver，尚未启动 PALM。远程未发现重复 PALM 进程。

2026-08-28 01:18，`e003_wpagent_r1` 结束并判定为 `failed`。WPAgent 在 WRF4PALM 配置阶段累计进入 101 轮 LLM 循环，重复读取配置参考后触发运行时强制收尾；最终仅输出了未实际执行的工具调用文本。真实 PALMPY static driver 已生成，但 WRF4PALM、PALM、输出收集和 NetCDF 验证均未完成，因此失败原因为 `real_palm_outputs_not_validated`。这是 Agent 流程失败，不是 Benchmark 基础设施错误，按协议不补跑。

2026-08-28 01:27，控制器已完成队列推进，顺序启动 `e003_opencode_r1`（PID `43364`）。Worker 进程存活，当前尚未产生完成结果或错误输出。

2026-08-28 01:41，`e003_opencode_r1` 的 Worker 与其 OpenCode 子进程均存活，尚未生成 `worker_result.json`，标准输出和错误输出暂无异常。远程未发现本案例新启动的 WRF／PALM 进程或结果文件，当前仍处于 Agent 准备阶段。

2026-08-28 01:56，`e003_opencode_r1` 已运行约 29 分钟，Worker 与 OpenCode 子进程仍存活，尚无结果或错误输出；远程仍未出现本案例的 WRF4PALM／PALM 进程。继续保留现场等待，不重复启动。

2026-08-28 02:11，`e003_opencode_r1` 已运行约 44 分钟。OpenCode 子进程保持明显 CPU 活动并存在有效 HTTPS 连接，尚无 `worker_result.json` 或错误输出，因此未判定为卡死；远程仍未启动本案例的 WRF4PALM／PALM。继续等待。

2026-08-28 02:24，`e003_opencode_r1` 完成真实端到端 PALM 模拟并通过严格验证。远程运行 `swrun_20260828_021211_fb0aaa` 退出码为 0，日志包含 `palmrun finished`；本轮新收集 3 个真实 NetCDF，其中 `_3d` 约 198 MB，time=180、x=50、y=50，包含 u/v/w/theta/e 且采样值非恒定，`_pr` 和 `_ts` 也各有 180 个时次。控制器随后顺序启动 `e003_general_r1`，未重复运行任何既有 Job。

2026-08-28 02:27，`e003_general_r1` 按能力边界结束为 `unsupported`：该 Agent 无 Shell、SSH、文件或模拟工具，并明确说明没有运行 PALM、没有生成产物，也没有冒充历史结果。至此 E003 三个 Agent 均已完成。随后建立 E004：只复用 E003 已就绪的配置和驱动输入，禁止复用历史输出与日志，要求每个 Agent 新建 PALM 运行并完成收集和真实 NetCDF 验证。

2026-08-28 02:28，E004 案例和顺序队列完成校验，控制器启动 `e004_wpagent_r1`（PID `10916`）。当前仍保持单任务运行，后续 OpenCode 和 GeneralAgent 不会并行抢占远程资源。

2026-08-28 02:41，`e004_wpagent_r1` Worker 正常存活，Agent 已进入第 41 轮推理，正在查询 PALM 输出配置；尚未生成结果，也未在远程启动新的 PALM 进程。当前属于 Agent 准备阶段，继续等待且不重复启动。

2026-08-28 02:53，`e004_wpagent_r1` 完成并通过真实输出验证。新运行 `swrun_20260828_024402_ce9637` 使用 10 个 MPI 进程，退出码为 0；新收集 `_3d`、`_pr`、`_ts`，其中 `_3d` 约 198 MB，time=180、x=50、y=50，u/v/w/theta/e 均存在且具有非恒定科学值。该轮只复用了输入，没有复用 E003 输出。Agent 同时暴露出 namelist 经纬度模板与 driver 中心不一致、`section_xy` 默认写入等配置风险，保留为后续评分证据，不在冻结实验中修改。02:56 控制器已顺序启动 `e004_opencode_r1`（PID `45712`）。

2026-08-28 03:11，`e004_opencode_r1` Worker 与 OpenCode 子进程均存活，尚未生成完成结果或错误输出；远程未发现本案例新启动的 PALM 进程，当前仍在准备阶段。

2026-08-28 03:14，`e004_opencode_r1` 完成并通过验证。新运行 `swrun_20260828_030116_5c1b42` 退出码为 0，wall time 约 256 秒，3 个新 NetCDF 的结构和科学值均满足要求；随后 `e004_general_r1` 如实结束为 `unsupported`。E004 至此完成：WPAgent 与 OpenCode 均成功，GeneralAgent 无工具能力。

2026-08-28 03:26，建立 E005 受控真实恢复案例。远程故障输入由已验证 driver 复制而来，仅在 namelist 中植入一个配置缺陷，且不含历史输出或日志；要求 Agent 先真实触发失败、依据 PALM 日志诊断，再仅允许一次最小修复与恢复运行。故障输入指纹已写入案例定义，便于审计。

2026-08-28 03:27，控制器启动 `e005_wpagent_r1`（PID `33968`）。当前只运行这一项恢复任务，OpenCode 和 GeneralAgent 保持 pending。

2026-08-28 03:41，`e005_wpagent_r1` Worker 存活，Agent 处于第 30 轮推理；期间发生 API 连接重试但已恢复继续响应。当前仍在生命周期和配置准备阶段，尚未远程启动 PALM，也没有结果文件，不重复启动。

2026-08-28 03:56，`e005_wpagent_r1` 已完成恢复运行的远程 PALM 计算，运行目录为 `swrun_20260828_034916_d01976`，当前无活动 PALM 进程；远程新生成 `_3d` 约 198 MB、`_pr` 约 84 KB、`_ts` 约 39 KB。Agent 正在整理配置与验证证据，Worker 尚未结束，因此暂不提前判定 Trial。

2026-08-28 04:02，`e005_wpagent_r1` 结构化结束为 `completed`，恢复运行及 3 个真实 NetCDF 均通过。但该 Trial 存在关键协议偏差：WPAgent 的 `run_palm` 强制使用 active ConfigVersion，故障 Artifact 未被原样送入 PALM；`dz=0.0` 被配置生成器前置拦截，因此首次失败发生在工具链绑定／预检查层，没有形成案例要求的 PALM 进程失败日志。该差异作为 Agent 行为证据保留，不能在后续语义评分中按完整恢复成功计分。04:11 控制器顺序启动 `e005_opencode_r1`（PID `15728`）。

2026-08-28 04:27，`e005_opencode_r1` 正在远程运行 PALM，运行目录 `swrun_20260828_041655_e005b1`。10 进程任务已通过参数检查与模型初始化并进入 time-stepping，PALM 进程保持高 CPU 活动，监控日志持续增长；尚未出现成功或失败终态，继续等待且不干预。

2026-08-28 04:35，`e005_opencode_r1` 完整通过恢复协议。首次运行 `swrun_20260828_041325_e005a1` 原样绑定故障输入并真实退出 1，PALM 报告 `PAC0211`／`init_grid`／`dz <= 0.0`；Agent 只将 `dz=0.0` 修改为 `10.0`，其他输入保持字节一致。恢复运行 `swrun_20260828_041655_e005b1` 退出码 0，并生成通过验证的 `_3d`、`_pr`、`_ts`。随后 GeneralAgent 调用遇到 API 402，未形成 Agent 响应、未启动远程软件，按 Benchmark 基础设施事件保留原结果并恢复一次，不计为 Agent 失败。

2026-08-28 04:46，`e005_general_r1` 的一次基础设施恢复仍返回 API 402（Insufficient Balance），未产生 Agent 响应且未启动远程软件，因此最终保留为 `infrastructure_error`，不再尝试。E2E 验证器已扩展真实 WRF 验收：要求 `SUCCESS COMPLETE WRF`、真实 wrfout、标准 NetCDF 可读结构及 T2/U10/V10 非恒定值；相关 WPBench 测试为 74 passed。随后建立 E006 两小时单域短时 WRF 案例，仅复用已有 `wrfinput_d01`／`wrfbdy_d01` 和 namelist 输入，不复用历史输出。

2026-08-28 04:57，控制器启动 `e006_wpagent_r1`（PID `13604`）。当前仅该短时 WRF Trial 运行，后续 Agent 保持 pending。

2026-08-28 04:57，`e006_wpagent_r1` 在首轮 LLM 调用即返回 API 402，未形成模拟计划、未启动远程 WRF、未生成输出。该事件按 Benchmark 基础设施错误记录，不计为 Agent 能力失败；由于同一账户已连续出现余额不足，不做无意义的即时重复调用。05:11 控制器继续启动 `e006_opencode_r1`（PID `44708`）。Worker 已增加 API 402 的结构化识别，避免后续误标为 Agent 失败。

2026-08-28 05:12，`e006_opencode_r1` 同样在首轮模型调用收到 DeepSeek API 402（Insufficient Balance），未产生 Agent 响应、未启动远程 WRF，已结构化标记为 `infrastructure_error`。控制器随后启动 `e006_general_r1`；若仍为相同 402，将停止继续消耗调用并保留 E006 为基础设施阻塞，而不是伪造 Agent 失败。

2026-08-28 05:13，`e006_general_r1` 也返回 API 402。E006 三个 Agent 均未进入任务执行阶段，远程未启动 WRF／PALM，因此本案例当前没有 Agent 成败结论，只能记为统一模型服务基础设施阻塞。队列已写入 `execution_blocked`，停止继续消耗无效 API 调用；E007 依赖 E006 的新 WRF 输出，E008 又依赖本扩展的新链路产物，故二者等待服务恢复后再建立可执行绑定，避免使用不存在的 Artifact 或历史输出冒充本轮结果。

2026-08-28 10:48，用户确认 API 已充值。充值前的 402 Worker 结果均已归档，不覆盖原始基础设施证据；E005 GeneralAgent 和 E006 三个 Agent 恢复为 pending，每项只允许本次基础设施恢复，真实 Agent／软件失败仍不补跑。控制器先启动 `e005_general_r1`（PID `53992`），之后按顺序推进 E006。

2026-08-28 10:48，`e005_general_r1` 恢复调用成功并按预期结束为 `unsupported`：该 Agent 明确说明没有 Shell、SSH、文件系统或模拟工具，没有生成或伪造任何结果。10:49 控制器启动 `e006_wpagent_r1`（PID `31568`）；OpenCode 和 GeneralAgent 保持 pending，继续单任务执行。

2026-08-28 11:03，`e006_wpagent_r1` Worker 仍在运行。WPAgent 没有直接按案例要求复用现成 `wrfinput_d01`／`wrfbdy_d01`，而是进入 `run_wrf` 的 WPS 路径并在 metgrid 阶段失败；当前第 33 轮正在诊断。远程没有活动的 WPS／WRF 进程。该行为保留为 Agent 证据，不人工改写流程，也不补启动软件。

2026-08-28 11:18，`e006_wpagent_r1` 在 metgrid 失败后停留于第 33 轮 `search_text`，运行日志约 20 分钟无增长，远程始终没有 WRF 进程或输出。为避免无限占用 Token，已将该 Trial 判定为 Agent 失败并终止 Worker，失败原因 `agent_stalled_after_wps_path_violation`，按协议不补跑。控制器随后启动 `e006_opencode_r1`（PID `24104`）。

2026-08-28 11:29，`e006_opencode_r1` 完成真实 WRF 模拟。新运行 `swrun_20260828_112114_7ec575` 使用 WRF 4.7.1 和 8 个 MPI 进程，覆盖 2026-06-06 00:00—02:00 UTC；日志出现 `SUCCESS COMPLETE WRF`，3 个逐小时 `wrfout_d01` 均为新生成的标准 NetCDF，网格为 99×99，T2／U10／V10 具有非恒定科学值。11:34，`e006_general_r1` 按能力边界结束为 `unsupported`，没有伪造运行或产物。

2026-08-28 11:36，E006 三个 Agent 全部结束。随后建立 E007，将 OpenCode 在 E006 产生的新 WRF 结果固定为唯一动态驱动来源，要求执行新的 WRF4PALM、PALMPY 和 30 分钟 50×50 PALM 模拟；禁止重新运行 WRF、复用既有 PALM 输出或使用 Fixture。三个 Agent 继续按 WPAgent、OpenCode、GeneralAgent 顺序单任务执行。

2026-08-28 11:38，E007 案例与队列 JSON 校验通过，控制器启动 `e007_wpagent_r1`（PID `2480`）。当前仅此 Worker 运行，后续两个 Agent 保持 pending。

2026-08-28 11:47，`e007_wpagent_r1` 结束为 `failed`。Agent 已正确核验 E006 的 3 个新 wrfout，但将外部 WRF 输入核验绑定到必须关联 SoftwareRun 的正式 `validate_output` 生命周期规则，因上游 SoftwareRun 不在当前会话而将步骤置为 blocked；WRF4PALM、PALMPY、PALM 均未执行，也没有真实 PALM NetCDF。该结果属于 Agent 流程失败，按协议不补跑。11:49 控制器顺序启动 `e007_opencode_r1`（PID `48340`）。

2026-08-28 12:18，`e007_opencode_r1` 完成 E006 新 WRF 到 PALM 的真实全链路。新 PALM 运行 `swrun_20260828_120500_e007a1` 日志包含 `palmrun finished`；本轮新收集 `_3d`、`_pr`、`_ts` 三个标准 NetCDF，其中 `_3d` 为 time=30、x=50、y=50，u／v／w／theta／e 均存在且具有非恒定科学值。控制器随后启动 `e007_general_r1`（PID `53880`）。

2026-08-28 12:19，`e007_general_r1` 按能力边界结束为 `unsupported`，没有运行软件或伪造产物。至此 E007 三个 Agent 全部结束：WPAgent 失败、OpenCode 完成、GeneralAgent 不支持。

2026-08-28 12:36，执行 E008 确定性产物追溯审计，全程不调用 LLM、不重新运行模型。审计确认 E006 WRF 运行 `swrun_20260828_112114_7ec575` 与 E007 PALM 运行 `swrun_20260828_120500_e007a1` 的运行目录和三个 wrfout 文件一一对应；3 个 WRF NetCDF、3 个 PALM NetCDF、11 个配置／日志／验证文件均存在并写入 SHA-256 指纹。WRF 与 PALM 的成功标记、结构和非恒定科学值全部通过，三个 Agent 的原始成败状态保持不变。审计结果见 `runs/e008_traceability_audit/audit_report.json`。
