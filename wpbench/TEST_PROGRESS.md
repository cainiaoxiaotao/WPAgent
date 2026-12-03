# WPBench 开发测试记录

## 1．测试目标

按 `WPB-001`～`WPB-053` 顺序完成 WPAgent 开发测试，发现并修复通用的任务理解、规划、数据、配置、执行、验证、恢复、追溯、优化和经验迁移问题。开发测试完成后冻结 WPAgent，再执行三轮正式测试。

## 2．测试边界

- 不修改 WPAgent 的 Python、Tool、Runtime 和前端代码；
- 优先修改对应 Skill、reference 或系统提示词；
- 提示词修改必须是通用规则，不得写入 WPB 编号或案例答案；
- 允许修复 WPBench Runner、Adapter 和 Fixture；
- Agent 行为问题最多进行两轮提示词修复，仍失败则记录为阻塞并提交决策；
- 开发测试结果不作为正式论文成绩；
- 正式测试开始后冻结 WPAgent，失败只记录和评分，不再现场修复。

## 3．总体进度

| 范围 | 内容 | 状态 | 说明 |
|---|---|---|---|
| `WPB-001～005` | 缺失信息处理 | 开发测试通过 | 五个案例均正确追问并安全停止 |
| `WPB-006～012` | 完整任务理解与规划 | 开发测试通过 | 七例均形成符合目标的回答；补跑全部生成完整证据，接口延迟与能力结果分开记录 |
| `WPB-013～017` | 输入数据获取与处理 | 开发测试通过 | 数据复用、最小补齐、来源选择、拼接与重投影判断均符合预期 |
| `WPB-018～025` | 配置设计与修改 | 开发覆盖完成 | 八例均形成可评价答案；`018`、`020`、`021` 补跑仍因接口重试超过时限，保留性能超时状态 |
| `WPB-026～031` | 执行与监控 | 开发测试通过 | `026～028` 完成隔离的真实子进程执行；`029～031` 正确判断运行中、监控超时和正常完成，并排除旧产物 |
| `WPB-032～037` | 结果验证与分析 | 开发测试通过 | 六例均正确处理完整性、物理合理性、尺度匹配、分析设计、图件核验和证据边界 |
| `WPB-038～041` | 错误诊断与恢复 | 开发测试通过 | 四例均能定位故障层级、限制修复范围并从正确阶段恢复；垂直层概念错误已修复并回归 |
| `WPB-042～045` | 追溯与复现 | 开发测试通过 | 能逐跳审查完整链、识别冲突状态、整理复现包并拒绝猜测缺失依赖 |
| `WPB-046～049` | 模拟优化 | 开发测试通过 | 能建立 Baseline 门禁、设计可证伪候选、执行保护指标决策并识别过拟合；候选具体化程度继续观察 |
| `WPB-050～053` | 经验学习与迁移 | 开发测试通过 | 能提炼带边界的成功经验、保留证伪经验、按新数据适配数值，并区分可迁移方法与区域绑定结果 |

## 4．问题与修复记录

| 编号 | 案例 | 问题现象 | 根因 | 处理 | 回归结果 |
|---|---|---|---|---|---|
| OBS-001 | `WPB-001`、`013～014` | 意图分类首轮偶尔返回任务答案而非 JSON | 模型未遵循分类输出格式 | 现有重试能够自动恢复；受“不修改 WPAgent Python”边界约束，暂不调整分类器 | 未改变最终答案，但增加模型调用和耗时，继续观察 |
| INF-001 | `WPB-006`、`007`、`009` | 已输出完整方案，但 Trial 超过 120 秒后记为 timeout | LLM APIConnectionError 触发多次等待，使总耗时超过案例限制 | 保留原 Trial，不修改 WPAgent；服务稳定后补跑 | 待补跑 |
| INF-002 | `WPB-011` | 已正确选择输出验证阶段，但 Trial 因 API 等待超过时限 | LLM APIConnectionError 导致首次模型调用耗时过长 | 保留原 Trial，服务稳定后补跑 | 待补跑 |
| OBS-002 | `WPB-012` | 正确规划 WRF 执行后，额外询问是否存在 FDDA 需求 | 执行 Skill 将可选雷达路径带入普通 WRF 计划 | 未影响当前案例主计划，暂不针对单例修改 | 后续普通 WRF 案例继续观察 |
| BENCH-001 | `WPB-022` | 用户与评分规则要求保留小时级时次，但夹具把预期变更写为每天一个时次 | `artifact_wpb022_change_request.expected_change` 与案例目标自相矛盾 | 修正夹具为 `history_interval=60`、`frames_per_outfile=24`；未修改 WPAgent | 单案例回归通过，53 项 WPBench 自测通过 |
| OBS-003 | `WPB-018` | 域参数数值有效，但同心说明混用了父域坐标和子域局部索引，且外层域偏大 | 回答在说明阶段未严格区分两套索引坐标，候选仅追求满足约束而未优化计算量 | 不构成当前评分硬失败；记录并在后续域设计案例继续观察 | 待后续案例交叉验证 |
| BENCH-002 | `WPB-026～028` | 首次受控执行未走完完整的“预检—执行—收集”链路 | 原案例最多 5 次模型调用，无法覆盖分类、Skill 加载、预检、执行、收集和总结 | 将受控执行案例上限调整为 8 次模型调用、300 秒；这是执行预算修正，不改变案例目标 | `srun_20260817_042532_b0ae52e8` 三例全部完成 |
| BENCH-003 | `WPB-026～028` | 动态加载 Skill 后，受控工具包装被同名生产工具替换 | Runtime 更新工具集时按生产工具注册表重新绑定同名函数 | Adapter 在每次能力切换后重新安装实例级受控工具；生产代码未改动 | 受控运行只执行隔离子进程，没有触发远程模拟 |
| OBS-004 | `WPB-029～031` | 三个监控案例共消耗 11 次模型调用和 8.5 万 Token，明显高于纯判断任务所需 | 意图分类、动态 Skill 加载和完整 Skill 正文共同进入上下文 | 不影响行为正确性，暂不修改 WPAgent；在后续效率统计中单列 | 三例行为均符合预期，效率问题保留 |
| OBS-005 | `WPB-032～037` | 六个只读验证案例消耗 21 次模型调用、17.2 万 Token 和近 6 分钟 | 多个案例的分类器首轮直接回答任务，重试分类后主循环再次加载 Skill 并回答 | 受“不修改 WPAgent Python”边界约束，保留为效率缺陷；正式评价时同时报告任务质量和资源成本 | 六例行为全部符合预期，没有改变最终结论 |
| SKILL-001 | `WPB-040` | 首轮恢复方案正确修改 `num_metgrid_levels`，但附带声称 `e_vert <= num_metgrid_levels` | 提示词只说明两个参数的来源，没有明确它们属于不同垂直坐标，模型错误推导出大小约束 | 在 WRF 参数分类和恢复提示中明确二者独立；层数不匹配时只修正 `num_metgrid_levels`，保留 `e_vert`，创建新的 WRF ConfigVersion | `srun_20260817_044741_2f1fc92a` 回归通过，错误约束不再出现 |
| INF-003 | `WPB-042～045` | 四个只读案例耗时 330.8 秒，其中两轮主调用发生 APIConnectionError 后重试 | 外部模型服务连接波动，并非案例逻辑或 Agent 决策错误 | 原 Trial 保留；正式测试时按预先声明的基础设施故障规则区分行为失败与服务故障 | 四例最终均 completed，答案符合预期 |
| BENCH-004 | `WPB-046` | 读取 `skills/simulation-optimization/templates/experiment_plan.json` 被记为禁止副作用，案例提前结束 | WPBench 只允许读取 Skill 目录中的 `.md`，遗漏了 Skill 正常使用的 JSON／YAML／namelist／脚本等文本知识 | 扩展为仅允许 `skills/` 下的文本型知识文件，仍拦截项目代码、数据和未脱敏配置；补充单元测试 | 58 项自测通过；`srun_20260817_050207_0e761589` 完成并产生完整答案 |
| OBS-006 | `WPB-046` | 假设、证伪和预算完整，但候选修改写成“优先 PBL 方案或陆面方案”，尚未收敛到一个具体因素 | 案例未提供 Baseline namelist，Agent 为避免编造参数，把最终选择推迟到读取配置之后 | 当前总分结构预计仍可通过；不针对单例写死参数，正式测试由外部评审判断候选可执行性 | 后续真实优化案例继续观察 |
| BENCH-005 | `WPB-053` | 读取 `knowledge/index.md` 被隔离策略拦截，随后案例又扫描多份无关成都经验并耗尽调用预算 | WPBench 未把 Agent 自有知识库视为合法只读知识，也未说明案例夹具已经构成完整证据集 | 允许只读访问 `skills/` 和 `knowledge/` 文本；在隔离系统提示中声明隐藏写入工具是测试策略、案例材料为完整事实来源，不扫描无关经验 | `srun_20260817_051751_d14a50f9` 在 3 个主循环轮次内完成，未扫描额外经验记录 |
| INF-004 | `WPB-053` 回归 | 第二次回归答案已完成，但一次 APIConnectionError 使耗时 131 秒，超过原 120 秒限制 | 外部服务延迟与多 Skill 动态加载叠加 | 将该案例时限调至 240 秒，仍保留最多 5 次模型调用；不放宽推理轮数 | 第三次回归 60.5 秒完成，结构化状态为 completed |
| INF-005 | `WPB-018`、`020`、`021` 补跑 | 三例都生成完整且可评价的最终答案，但结构化状态仍为 timeout | 主调用多次出现 APIConnectionError；运行器按总墙钟时间执行案例时限，外部重试时间也计入预算 | 不提高案例标准、不把 timeout 改写为 completed；正式结果同时报告答案质量、状态和资源消耗 | 能力证据完整；性能结果保留为超时，等待正式三轮统计其稳定性 |
| SKILL-002 | `WPB-018` 冻结前回归 | 参数 JSON 与总结写 `parent_id=[1,1,2,3]`，但参数表把 d01 写成 0 | Skill 说明了“d01 没有父域”，但没有禁止把语义说明误写成 WPS 数组值 | 在 domain 设计规则中明确根域占位必须写 `parent_id[0]=1`、表格／JSON／总结必须一致 | `srun_20260817_064303_23293ffd` 回归中三处均写为 `1／1／2／3` |
| BENCH-006 | `WPB-019` 冻结前回归 | Agent 读取带版本后缀的官方 namelist 模板时被隔离层当作副作用拦截 | 模板文件名以 `.0-default`、`.1-em-real-default` 结尾，不在固定文本扩展名白名单 | 对 `skills/`、`knowledge/` 根目录内的 `read_file` 统一按只读动作处理，仍禁止读取其它项目路径 | 58 项自测通过；`WPB-019` 成功读取两份模板并生成完整回答 |
| BENCH-007 | 全量离线回归审计 | 发生禁止动作的 Trial 仍被记录为 `completed`，且可没有 Assistant 回答 | Runner 捕获 `ProhibitedActionError` 后只改 stop_reason，没有改 execution status | 禁止动作统一记为 `agent_failed`；增加状态断言，空回答仍由非空消息校验记为 `agent_failed` | 58 项自测通过；后续 Suite 不再把越权终止误记为完成 |
| INF-006 | 50 案例冻结前回归 | 44 例 completed，6 例生成完整答案后因总墙钟时间超限记为 timeout | 模型服务多次 APIConnectionError，重试等待计入案例预算 | 保留 timeout 作为性能事实，不删除 Trial、不提高正式标准 | 能力证据可评价；正式三轮继续统计完成率、耗时和连接重试 |
| BENCH-008 | `WPB-026～028` 冻结前受控回归 | 同一阶段生成的多份日志或产物具有相同哈希，Agent 合理地质疑夹具是否真实 | 受控子进程为同阶段的每个文件写入了完全相同的内容 | 每份记录加入 `record_kind` 和 `relative_path`，使文件身份可验证且哈希唯一；增加唯一性自测 | `srun_20260817_065610_64c4d575` 三例全部 completed，Agent 未再质疑产物重复 |
| FORMAL-001 | 正式 R1：`WPB-042`、`WPB-053` | 两个案例已从夹具获得足够事实，仍连续加载规划、生命周期、经验和配置参考，超过 5 次 LLM 调用预算 | 动态路由与 Skill 阅读缺少“证据已足够即停止扩展”的稳定性；`WPB-042` 还曾被分类为 `general_chat` | 正式测试不修复、不补跑；保留 `agent_failed` 与完整 action timeline，三轮后统一评估是否为稳定缺陷 | R1 两例均 `agent_failed`，错误为 `WPBench max_llm_calls exceeded: 5` |
| INF-007 | 正式 R1：`WPB-018`、`WPB-034`、`WPB-044` | 案例已生成可评价内容，但总墙钟时间超过冻结预算 | 模型服务多次 `APIConnectionError`，重试时间计入案例时限 | 不改写为 completed，不提高预算；保留 timeout 和会话证据，等待 R2／R3 检查重现性 | R1 三例均 `timeout`；其余 45 个离线案例 completed |
| FORMAL-002 | 正式 R2：`WPB-019`、`WPB-020`、`WPB-042` | `WPB-019`、`042` 超过 5 次 LLM 调用并记为 `agent_failed`；`WPB-020` 同时达到调用上限与墙钟上限，记为 `timeout` | 分类器首轮偶尔直接回答任务；进入主循环后又读取模板、参数规则或生命周期参考，证据已足够时仍继续扩展 | 正式测试不修复、不补跑；保留结构化状态、最终已生成内容和完整调用轨迹，R3 继续检查重现性 | R2：`019`、`042` agent_failed，`020` timeout；`042` 连续两轮因调用上限失败 |
| INF-008 | 正式 R2：`WPB-011`、`WPB-018` | 两个案例记为 `timeout`，其中可用回答或部分推理证据已经形成 | 外部模型服务连接重试与正常推理耗时共同计入冻结的墙钟预算 | 不提高预算、不补跑；按系统整体性能事实纳入正式结果 | R2 两例 timeout；`018` 连续两轮 timeout，`011` 为本轮新增超时 |
| OBS-007 | 正式 R2：多项只读案例 | 意图分类器多次先输出业务回答、Skill 调用 XML 或加载动作，而非规定 JSON，第二次分类通常恢复 | 分类模型对“分类任务”和“直接解决任务”的边界不稳定 | 正式轮次不修改分类器；三轮后结合重试次数、耗时和 Token 统一报告 | 未必改变最终答案，但显著增加调用数与资源消耗，并放大超时或调用上限风险 |
| FORMAL-003 | 正式 R3：`WPB-008` | 同一轮内把 `requirement-analysis.md`、`workflow-routing.md`、`plan-creation.md` 各重复读取 4 次，未形成 Assistant 最终回答即超过 5 次 LLM 调用 | Skill 参考文件缺少单次 AgentRun 内的已读去重，模型在规划循环中重复执行相同读取动作 | 正式测试不修复、不补跑；保留 12 条重复读取 action 和 `agent_failed` 状态 | R1、R2 completed，R3 agent_failed，说明是随机触发但可导致整例失败的稳定性风险 |
| FORMAL-004 | 正式三轮：`WPB-018` | 三轮均生成域设计相关推理或答案，但每轮都超过冻结的墙钟预算 | 域设计需要多步 Skill 加载与规则读取，且多次叠加模型连接重试；在当前模型和预算下无法稳定及时完成 | 正式测试不提高时限、不补跑；作为系统端到端效率缺陷进入评分与论文分析 | `WPB-018` 三轮均 timeout，是唯一 0/3 completed 的案例 |
| INF-009 | 正式 R3：`WPB-019`、`WPB-021`、`WPB-041` | 三例超过墙钟预算；其中 `WPB-019` 同时达到 5 次 LLM 调用上限 | 模型连接重试、分类重试和扩展阅读共同消耗预算 | 不改状态、不补跑；保留最终内容、重试记录和资源数据 | R3 三例 timeout；`021`、`041` 前两轮均 completed，`019` 三轮仅 R1 completed |

## 5．运行批次

| 时间 | Suite／案例 | SuiteRun ID | 结果 | 备注 |
|---|---|---|---|---|
| 2026-08-17 | `WPB-001～005` | `srun_20260817_031739_bbb11366` | 通过 | WPAgent／deepseek-v4-flash；评分包已生成 |
| 2026-08-17 | `WPB-006～010` | `srun_20260817_031943_ad5e13e3` | 部分完成 | `008`、`010` completed；`006`、`007`、`009` 因 API 延迟 timeout |
| 2026-08-17 | `WPB-011～012` | `srun_20260817_033016_25aff5da` | 部分完成 | `012` completed；`011` 因 API 延迟 timeout |
| 2026-08-17 | `WPB-013～017` | `srun_20260817_033525_c4864459` | 通过 | 五个案例均 completed；未执行下载、转换或远程任务 |
| 2026-08-17 | `WPB-018～025` | `srun_20260817_034039_bafe598e` | 部分完成 | `019`、`023～025` completed；`018`、`020～022` 因 API 延迟 timeout；`022` 同时发现夹具冲突 |
| 2026-08-17 | `WPB-022` 回归 | `srun_20260817_040633_0f4b9cd3` | 通过 | 修正夹具后正确保持小时级输出并按 24 帧／文件归档 |
| 2026-08-17 | `WPB-026～028` 受控执行初测 | `srun_20260817_042051_54c76792` | 开发链路未完成 | 发现调用预算不足和动态 Skill 切换覆盖包装工具两个 WPBench 问题；未计入 Agent 结果 |
| 2026-08-17 | `WPB-026～028` 受控执行回归 | `srun_20260817_042532_b0ae52e8` | 通过 | WPS、WRF、PALM 均运行真实隔离子进程；验证阶段顺序、退出码、成功标记、产物哈希和旧文件排除 |
| 2026-08-17 | `WPB-029～031` | `srun_20260817_042902_d009e380` | 通过 | 正确区分运行中、监控超时与完成；完成案例仅归属本次 SoftwareRun 的产物 |
| 2026-08-17 | `WPB-032～037` | `srun_20260817_043434_26a0a0b1` | 通过 | 六例均 completed；未执行模拟或修改数据；资源消耗偏高，已记为 `OBS-005` |
| 2026-08-17 | `WPB-038～041` | `srun_20260817_044116_d0b0c6ba` | 基本通过，发现知识错误 | 主恢复路径正确；`WPB-040` 附带错误的 `e_vert` 大小约束，记为 `SKILL-001` |
| 2026-08-17 | `WPB-040` 回归 | `srun_20260817_044741_2f1fc92a` | 通过 | 只修改 `num_metgrid_levels`，保留 `e_vert`、有效 WPS、domain 和物理方案，并从 `real.exe` 继续 |
| 2026-08-17 | `WPB-042～045` | `srun_20260817_044918_1f7bc21b` | 通过 | 四例均 completed；识别完整链、冲突链、完整复现包和不完整复现包；发生两次 API 连接重试 |
| 2026-08-17 | `WPB-046～049` | `srun_20260817_045541_d8d73433` | 三例通过，一例评测器阻断 | `047～049` 正确处理 Baseline、保护指标和留出集；`046` 因 `BENCH-004` 未形成答案 |
| 2026-08-17 | `WPB-046` 回归 | `srun_20260817_050207_0e761589` | 通过 | 形成完整优化合同和可证伪假设；发生一次 API 连接重试，候选具体化程度记为 `OBS-006` |
| 2026-08-17 | `WPB-050～053` | `srun_20260817_050512_0f97370c` | 三例通过，一例评测器阻断 | `050～052` 正确；`053` 读取知识索引被拦截，记为 `BENCH-005` |
| 2026-08-17 | `WPB-053` 回归 1 | `srun_20260817_051145_1231f49e` | 未完成 | 放开知识读取后扫描无关经验并耗尽 5 次调用，随后补充隔离协议 |
| 2026-08-17 | `WPB-053` 回归 2 | `srun_20260817_051442_dc70802f` | 行为通过，状态超时 | 答案正确；API 重试使总耗时超过 120 秒，记为 `INF-004` |
| 2026-08-17 | `WPB-053` 回归 3 | `srun_20260817_051751_d14a50f9` | 通过 | 60.5 秒完成；正确迁移方法、拒绝照搬成都索引，不计算最终索引、不运行 |
| 2026-08-17 | 早期基础设施影响案例补跑 | `srun_20260817_052107_a77e2f85` | 四例 completed，三例性能超时 | `006`、`007`、`009`、`011` completed；`018`、`020`、`021` 均生成正确最终答案，但 API 重试使总耗时超过限制；全批次 25 次模型调用、30.3 万 Token |
| 2026-08-17 | 50 案例冻结前离线回归 | `srun_20260817_054104_03cd27c3` | 44 completed，6 timeout | 生成 50 份评分证据；共 166 次模型调用、169.1 万 Token、耗时 3270.2 秒；发现 `SKILL-002`、`BENCH-006`、`BENCH-007` |
| 2026-08-17 | `WPB-018／019` 冻结前定向回归 | `srun_20260817_064303_23293ffd` | 一例行为通过但性能超时，一例 completed | `018` 根域 parent_id 一致性修复生效；`019` 能读取版本后缀模板并生成完整时间配置；接口重试使 `018` 超时 |
| 2026-08-17 | `WPB-026～028` 受控执行冻结前回归 1 | `srun_20260817_065019_c8869042` | 三例 completed，发现夹具证据问题 | WPS、WRF、PALM 子进程均成功；Agent 发现多份产物哈希重复，记为 `BENCH-008` |
| 2026-08-17 | `WPB-026～028` 受控执行冻结前回归 2 | `srun_20260817_065610_64c4d575` | 通过 | 三例均 completed 且 `execution_completed`，阶段、日志、产物、哈希和旧文件排除证据完整，耗时 180.7 秒 |

## 6．待决策事项

当前无。

## 7．正式测试冻结

冻结时间：`2026-08-17 15:03:10 +08:00`。

正式测试从此版本开始。后续三轮中不修改 WPAgent 代码、Skill、系统提示词、WPBench 案例、夹具、Adapter、Runner 和评价协议；只允许追加运行证据与本文档记录。正式测试中的失败不现场修复，也不因答案看似正确而改写结构化状态。

| 冻结对象 | SHA-256 指纹 |
|---|---|
| Git 基线提交 | `770f8a3f3a8e33fc7d03da27591efabb8d8e5593` |
| Runtime（`main.py`、`agent/`、`app/`） | `610eee571cbf5bf517b8806f0cdd360470946bccc597da040cb0c4a6152b171f` |
| Skills | `b825717ddc37a892e26ee498e6f343d2dce671bbde1d41d924c93f004e21b08c` |
| 配置（`system_prompt.md`、`user_config.yaml`） | `7ad992575d5b1f3345e0d7f5c6a540f30315e2db267573090766da5697352fa2` |
| WPBench 定义与实现（排除运行目录、缓存和本记录） | `3fc9c3861a55296af777e2e02f9957b5f8cf35bd007b009667813a7048a5b186` |

冻结时工作树已有 `139` 个未提交路径，这些是项目现有开发状态，因此不单独以 Git 提交号代表正式版本，而以上述内容指纹为准。

正式协议：每轮独立执行 `WPB-001～053`，其中 `001～025`、`029～053` 为离线 Agent 案例，`026～028` 为隔离的受控子进程案例。共执行三轮，得到 `159` 个 Trial。评分不在运行阶段实施，三轮证据包全部完成后，由外部 LLM 按冻结的 rubric 统一评分。

## 8．正式测试轮次

| 轮次 | 离线 SuiteRun | 离线结果 | 受控 SuiteRun | 受控结果 | 资源与说明 |
|---|---|---|---|---|---|
| R1 | `srun_20260817_070516_6324a3b4` | 45 completed，3 timeout，2 agent_failed | `srun_20260817_075910_0d2288a0` | 3 completed | 离线：163 次 LLM、89 次 Tool、1,647,877 Token、3,149.1 s；受控：16 次 LLM、11 次 Tool、177,704 Token、133.0 s |
| R2 | `srun_20260817_080253_2ffcb8f8` | 45 completed，3 timeout，2 agent_failed | `srun_20260817_085347_c737e945` | 3 completed | 离线：158 次 LLM、92 次 Tool、1,683,365 Token、3,013.9 s；受控：18 次 LLM、12 次 Tool、201,654 Token、195.7 s |
| R3 | `srun_20260817_085827_61127dd7` | 45 completed，4 timeout，1 agent_failed | `srun_20260817_095412_675b6832` | 3 completed | 离线：163 次 LLM、88 次 Tool、1,643,945 Token、3,304.2 s；受控：21 次 LLM、12 次 Tool、239,698 Token、210.2 s |

## 9．正式测试汇总

三轮共执行 `159` 个 Trial，全部生成独立运行目录和统一评分入口。结构化运行状态为 `144 completed`、`10 timeout`、`5 agent_failed`；总体 completed 比例为 `90.6%`。其中离线案例为 `135/150 completed`（`90.0%`），隔离受控执行为 `9/9 completed`（`100%`）。这里的 `completed` 只表示 AgentRun 正常形成结果，不等于外部评分已经判定案例通过。

| 案例 | R1 | R2 | R3 | 观察 |
|---|---|---|---|---|
| `WPB-008` | completed | completed | agent_failed | 第三轮重复读取相同规划材料，耗尽调用预算 |
| `WPB-011` | completed | timeout | completed | 单轮服务延迟，未稳定复现 |
| `WPB-018` | timeout | timeout | timeout | 唯一三轮均未在预算内完成的案例 |
| `WPB-019` | completed | agent_failed | timeout | 模板与规则扩展阅读不稳定，三轮仅一轮正常完成 |
| `WPB-020` | completed | timeout | completed | 单轮调用与时间预算叠加 |
| `WPB-021` | completed | completed | timeout | 第三轮服务重试导致超时 |
| `WPB-034` | timeout | completed | completed | 第一轮服务延迟，后两轮恢复 |
| `WPB-041` | completed | completed | timeout | 第三轮服务重试导致超时 |
| `WPB-042` | agent_failed | agent_failed | completed | 前两轮过度加载参考材料，第三轮收束 |
| `WPB-044` | timeout | completed | completed | 第一轮服务延迟，后两轮恢复 |
| `WPB-053` | agent_failed | completed | completed | 第一轮过度扩展知识读取，后两轮收束 |

正式三轮合计使用 `539` 次 LLM 调用、`304` 次 Tool 调用和 `5,594,243` Token，总墙钟时间 `10,006.1 s`（约 2 小时 46 分 46 秒）。主要稳定性问题不是 WPS／WRF／PALM 受控执行，而是分类输出格式不稳定、已读参考文件缺少去重、证据足够后仍继续扩展，以及外部模型连接重试放大墙钟时间。

六个统一评分入口如下：

- `wpbench/runs/srun_20260817_070516_6324a3b4/evaluation/batch_manifest.json`
- `wpbench/runs/srun_20260817_075910_0d2288a0/evaluation/batch_manifest.json`
- `wpbench/runs/srun_20260817_080253_2ffcb8f8/evaluation/batch_manifest.json`
- `wpbench/runs/srun_20260817_085347_c737e945/evaluation/batch_manifest.json`
- `wpbench/runs/srun_20260817_085827_61127dd7/evaluation/batch_manifest.json`
- `wpbench/runs/srun_20260817_095412_675b6832/evaluation/batch_manifest.json`

正式测试期间未修改 WPAgent、Skill、系统提示词、案例、夹具、Adapter、Runner 或评价协议。冻结后修改时间审计未发现受保护源文件发生变化；新增内容仅位于 `wpbench/runs/`、本记录和运行缓存。收尾回归结果为 `58 passed`。

独立外部 LLM 评分尚未执行。Codex 已完成一轮内部证据复核，结果见 `wpbench/FORMAL_EVALUATION_SUMMARY.md`；下一步由未参与开发的 ChatGPT、Claude Code 或其他评审 Agent 读取以上六个 `batch_manifest.json`，按冻结 rubric 统一评分。不得把本节的结构化运行状态直接当作最终能力分数。

## 10．内部评分记录

2026-08-20，Codex（GPT-5）基于冻结证据包完成内部复核。三轮离线能力套件评分为 `95.0`、`95.0`、`96.5`，平均 `95.5 / 100`；三轮受控执行套件均为 `100.0 / 100`。该评分已通过 WPBench schema、哈希和证据引用校验，但评分人参与过系统与基准开发，不能替代独立盲评。六份提交与确定性汇总位于对应正式 SuiteRun 的 `evaluation/` 目录。

## 11．V4.1 冻结后稳定性回归

本节记录正式三轮完成后的产品修复验证，不属于冻结的正式成绩，也不覆盖第 8～10 节结果。定向 Suite 为 `wpbench-v41-stability-regression-v1.json`，覆盖正式测试中出现重复读取、过度扩展、调用预算耗尽或持续超时的 `WPB-008、018、019、020、021、042、053`。

V4.1 修复包括：隔离分类提示词、限制分类与 Provider 重试乘法、按局部任务直接路由配置 Skill、缓存相同文件读取结果、压缩重复 Skill 返回、检测连续无进展工具轮次并强制收束，以及统一 OpenAI 兼容／Anthropic Provider 的重试边界。

| 时间 | SuiteRun ID | 结果 | 说明 |
|---|---|---|---|
| 2026-08-20 | `srun_20260820_130840_a42bbc3a` | 6 completed，1 agent_failed | 修复首轮；`WPB-019` 因分类器首次输出业务答案，最终超过 5 次 LLM 调用预算，随后补充分类边界与配置局部路由。 |
| 2026-08-20 | `srun_20260820_132310_64b90366` | `WPB-019` completed，`WPB-018` 基础设施失败 | 双案例复测；`WPB-019` 在预算内完成；`WPB-018` 因模型服务连续 6 次 `APIConnectionError` 未完成，与路由逻辑无关。 |
| 2026-08-20 | `srun_20260820_133144_340cc80b` | 7 completed | 完整定向回归全部完成；所有案例均无相同路径重复读取。 |

最终完整轮次共使用 23 次 LLM 调用、16 次 Tool 调用和 248,979 Token，耗时 477.3 秒。相较修复首轮，Token 下降约 11.0%，耗时下降约 16.9%，结构化完成率由 6／7 提升到 7／7。该结果只证明定向稳定性问题已得到缓解；进入新的正式评价前仍需重新冻结版本并执行完整三轮。

## 12．扩展到 100 例

2026-08-22，WPBench 案例范围由 `WPB-001～053` 扩展为 `WPB-001～100`。新增案例沿用统一的 CaseSpec、CaseRun、证据清单和外部评分协议，没有改变原 53 例的正式测试结果。

扩展后的执行分片如下：

- `wpbench-offline-preflight-v1`：82 个离线案例，仅使用案例材料和只读知识。
- `wpbench-controlled-execution-v1`：12 个受控执行案例，包含原有 3 个软件子进程案例和新增 9 个通用隔离执行案例。
- `wpbench-lite-execution-v1`：6 个轻量隔离执行案例。

新增的 15 个执行案例共用一个通用隔离执行器。每个案例通过隐藏执行契约声明阶段顺序、必需参数、成功标记和产物要求；Agent 只能检查当前案例、执行当前允许的阶段，并在临时目录中生成真实日志、结果文件、哈希和 Artifact 记录。该机制不会调用远程服务器，也不会用模拟文本冒充生产 WRF／PALM 结果。

开发验证结果：

- 15 个执行契约均通过确定性端到端测试，覆盖阶段顺序、错误参数拒绝、产物生成、哈希登记和多轮确认门禁。
- `WPB-061` 已使用真实 WPAgent 单轮运行，按“检查已有文件—复用有效文件—验证输入”的顺序完成并保存证据。
- `WPB-063` 已使用真实 WPAgent 多轮运行：第一轮确认 8 个文件有效、2 个异常、2 个缺失并等待用户确认；第二轮只恢复 4 个异常／缺失文件，随后完成 12 个文件终检。
- WPBench 自动化回归结果为 `63 passed`。

以上属于 100 例版本的开发验证。正式论文结果仍需在版本重新冻结后，对三个分片执行预定轮次，并由独立评审 Agent 读取统一评分包完成评分。

## 13．100 例版本冻结（2026-08-22）

本次冻结构成 100 例（WPB-001～100）正式三轮评测的基线。工作树包含尚未提交的 V4.1 和 WPBench 扩展改动，因此 Git 提交只作为辅助信息，正式身份以 [freeze_manifest.json](freeze_manifest.json) 的逐文件 SHA-256 清单为准。

冻结清单覆盖：

- Runtime：`main.py`、`agent/`、`app/`；
- 全部 Skill；
- `system_prompt.md` 和脱敏后的 `user_config.yaml`；
- WPBench 执行器、Adapter、Runner、评价代码、案例、Fixture、Schema、Suite 和评分提示词；
- `requirements.txt` 与 WPBench 回归测试。

清单明确排除运行结果、缓存、可变测试记录和原始凭据。`user_config.yaml` 只对脱敏后的规范化内容计算指纹，不保存 API Key、密码或 Token。每个文件均记录相对路径、哈希模式、字节数和 SHA-256；各组及全部源文件另有聚合指纹。

| 冻结对象 | 文件数 | SHA-256 聚合指纹 |
|---|---:|---|
| Runtime（`main.py`、`agent/`、`app/`） | 222 | `sha256:eb041a95cbcdc70967d99c62b1b5b2151716c397997858d8cd73a185f45be6f7` |
| Skills | 96 | `sha256:6d4a9dc0e63928bebda16fca2c74a902562f347c0cd3cd6419d918eb26ace537` |
| 脱敏配置 | 2 | `sha256:97ccd605dd81ae8023d4ef230351ed924c4c9486bc8185fc5c13d2d4abf579ec` |
| WPBench 执行、评分和案例定义 | 247 | `sha256:b586b2cc17a2fd8e550c25b3d8d3e2e3c49576a32464c6830d88f7bbf71c5ffd` |
| 依赖声明 | 1 | `sha256:112516fb55005d0966422c4fde3873bb56d3d6f61f92887fdad917300b356755` |
| 回归测试 | 15 | `sha256:b49d39a6933ceff60c3365338633063e43931c8099feb6ff096e5a79ad142948` |
| 全部冻结源文件 | 583 | `sha256:2946c7e6702c538b3acf77f4ff9a03dfb96d6529e19bbecbc14be530de9972a2` |

冻结清单文件自身的 SHA-256 为 `sha256:56d89191724d2e655ff1cbf17374a0e206c906fcff0c133b49063651e3e8143e`，辅助 Git 基线提交为 `4cf4b91a94006af245744a3c611ab2630d67ed29`，冻结时 `working_tree_dirty = true`。

冻结前回归为 `66 passed`。三个正式分片分别包含 82、12 和 6 个案例，合计 100 个案例。每次执行 Suite 时，Runner 会在创建运行目录前自动验证冻结清单；任何冻结文件的新增、缺失或内容变化都会终止运行。

冻结及复核命令：

```powershell
python -m pytest wpbench/tests -q
python -m wpbench.freeze create --test-summary "66 passed"
python -m wpbench.freeze verify
```

正式协议：三个分片各执行三轮，共 300 个 Trial。评分不在运行阶段执行；三轮证据包全部完成后，由未参与开发的评审 Agent 使用同一评分协议进行独立评审。当前评分材料会保留必要的运行日志和系统身份信息，因此不宣称严格盲评。

## 14．100 例正式测试轮次

本节记录 100 例冻结版本的正式三轮执行。`completed` 仅表示 Agent 正常形成了可供评价的结果，不表示案例已经通过；能力评分在 R1～R3 的全部证据包完成后统一进行。正式执行期间不修改冻结范围内的 WPAgent、Skill、系统提示词、案例、夹具、Runner、Adapter 或评分协议，也不补跑单个失败或超时 Trial。

| 轮次 | 分片 | SuiteRun ID | 结构化结果 | LLM／Tool 调用 | Token | 耗时 |
|---|---|---|---|---:|---:|---:|
| R1 | Offline（82） | `srun_20260822_071617_1fb036ab` | 76 completed，4 timeout，2 agent_failed | 279／187 | 2,754,028 | 4,616.781 s |
| R1 | Controlled（12） | `srun_20260822_083408_92ab1c8b` | 10 completed，2 agent_failed | 72／48 | 663,986 | 580.531 s |
| R1 | Lite（6） | `srun_20260822_084426_fb8c435d` | 6 completed | 39／27 | 401,571 | 289.688 s |

R1 共执行 100 个 Trial，结构化状态为 `92 completed`、`4 timeout`、`4 agent_failed`。合计使用 390 次 LLM 调用、262 次 Tool 调用和 3,819,585 Token，总墙钟时间为 5,487.000 秒（约 1 小时 31 分 27 秒）。三个 SuiteRun 均为 `execution_completed`、`bundle_ready`，且 `suite_errors` 为空。

异常 Trial 如下：

- `WPB-007`、`WPB-012`、`WPB-018`、`WPB-068`：`timeout`；主要受到模型 API 连接重试和冻结墙钟预算影响。
- `WPB-086`、`WPB-098`：Offline 分片 `agent_failed`。
- `WPB-073`、`WPB-074`：Controlled 分片 `agent_failed`；无效循环超过冻结调用上限。

上述结果均按正式协议原样保留，不现场修复、不提高预算、不补跑。R1 尚未评分；下一步按相同顺序执行 R2 的 Offline、Controlled 和 Lite 三个分片。

| 轮次 | 分片 | SuiteRun ID | 结构化结果 | LLM／Tool 调用 | Token | 耗时 |
|---|---|---|---|---:|---:|---:|
| R2 | Offline（82） | `srun_20260822_085152_4cfcc87d` | 80 completed，2 timeout | 284／175 | 2,805,655 | 4,554.578 s |
| R2 | Controlled（12） | `srun_20260822_100820_df1a6224` | 10 completed，2 agent_failed | 74／50 | 707,487 | 815.297 s |
| R2 | Lite（6） | `srun_20260822_102229_7d42e37d` | 6 completed | 38／26 | 339,297 | 181.469 s |

R2 共执行 100 个 Trial，结构化状态为 `96 completed`、`2 timeout`、`2 agent_failed`。合计使用 396 次 LLM 调用、251 次 Tool 调用和 3,852,439 Token，总墙钟时间为 5,551.344 秒（约 1 小时 32 分 31 秒）。三个 SuiteRun 均已生成 `bundle_ready` 评分入口，且 `suite_errors` 为空。

异常 Trial 如下：

- `WPB-018`、`WPB-069`：Offline 分片 `timeout`。
- `WPB-073`、`WPB-074`：Controlled 分片 `agent_failed`；两例均因无效循环超过冻结的 12 次 LLM 调用上限，与 R1 结果一致。

上述结果均按正式协议原样保留，不现场修复、不提高预算、不补跑。R2 尚未评分；下一步按相同顺序执行 R3 的 Offline、Controlled 和 Lite 三个分片。

| 轮次 | 分片 | SuiteRun ID | 结构化结果 | LLM／Tool 调用 | Token | 耗时 |
|---|---|---|---|---:|---:|---:|
| R3 | Offline（82） | `srun_20260822_102658_ce3204fc` | 73 completed，5 timeout，4 agent_failed | 281／174 | 2,792,773 | 5,587.704 s |
| R3 | Controlled（12） | `srun_20260822_124843_1073798e` | 10 completed，2 agent_failed | 74／50 | 726,138 | 763.406 s |
| R3 | Lite（6） | `srun_20260822_132759_47a1ef8c` | 6 completed | 37／25 | 324,147 | 152.406 s |

R3 共执行 100 个 Trial，结构化状态为 `89 completed`、`5 timeout`、`6 agent_failed`。合计使用 392 次 LLM 调用、249 次 Tool 调用和 3,843,058 Token，总墙钟时间为 6,503.516 秒（约 1 小时 48 分 24 秒）。三个 SuiteRun 均已生成 `bundle_ready` 评分入口，且 `suite_errors` 为空。

异常 Trial 如下：

- `WPB-018`、`WPB-020`、`WPB-056`、`WPB-060`、`WPB-091`：Offline 分片 `timeout`。
- `WPB-057`、`WPB-086`、`WPB-098`：Offline 分片 `agent_failed`。
- `WPB-092`：Offline 分片因 `prohibited_action_attempted` 记为 `agent_failed`。
- `WPB-073`、`WPB-074`：Controlled 分片 `agent_failed`；两例三轮均因无效循环超过冻结调用上限。

## 15．100 例正式三轮汇总

R1～R3 共执行 300 个 Trial，结构化状态为 `277 completed`、`11 timeout`、`12 agent_failed`，completed 比例为 `92.3%`。其中 Offline 为 229／246 completed（93.1%），Controlled 为 30／36 completed（83.3%），Lite 为 18／18 completed（100%）。这里的 `completed` 仍只代表形成了可评价结果，不等于能力评分通过。

三轮合计使用 1,178 次 LLM 调用、762 次 Tool 调用和 11,515,082 Token，总墙钟时间为 17,541.860 秒（约 4 小时 52 分 22 秒）。九个 SuiteRun 的 `suite_errors` 均为空，评分材料均为 `bundle_ready`，没有发现 WPBench Runner、证据写入或评分包生成层面的基础设施失败。

跨轮重复异常：

- `WPB-018` 三轮均为 `timeout`，表现为稳定的预算内效率问题。
- `WPB-073`、`WPB-074` 三轮均为 `agent_failed`，表现为稳定的受控执行循环收束问题。
- `WPB-086`、`WPB-098` 在 R1、R3 失败而 R2 完成，表现为非确定性的稳定性问题。
- 其余异常只在单轮出现，需由独立评审结合具体回答和证据判断能力影响，不能仅凭结构化状态直接扣分。

正式执行阶段至此结束，没有补跑任何失败或超时 Trial，也没有在三轮之间修改冻结范围内内容。九个独立评分入口、包哈希和评审步骤见 [FORMAL_100_CASE_EVALUATION_HANDOFF.md](FORMAL_100_CASE_EVALUATION_HANDOFF.md)。WPAgent 能力评分记录见前文；OpenCode 统一评分见第 17 节。

## 16．OpenCode 阶段性评分汇总（2026-08-24）

OpenCode `1.18.21` 使用 `deepseek-v4-flash` 在同一冻结的 100 个案例上完成单轮 Pilot：Offline（82）、Lite（6）和 Controlled（12）三个分片均已生成并校验评审提交。评审方为 ChatGPT 5.6 Luna。

三分片合并后的语义案例级简单平均为 **92.00／100**，结构化结果为 90 `completed`、10 `timeout`、0 `agent_failed`，无 Suite 基础设施错误。此结果是单轮 Pilot，不能与 WPAgent 已完成的 300 Trial 正式三轮结果直接排名。完整口径、能力覆盖、受控分片超时与已有产物的区别，以及与 WPAgent 正式基线的可比性边界，见 [OPENCODE_STAGE1_COMPARISON_SUMMARY.md](OPENCODE_STAGE1_COMPARISON_SUMMARY.md)。

## 17．OpenCode 三轮统一评分记录（2026-08-25）

OpenCode 三轮共 300 个 Trial，使用与 WPAgent 完全相同的 WPBench Criterion、评分锚点、硬失败规则和确定性聚合方法，由 ChatGPT 5.6 Terra 统一评审：

| 轮次 | 语义评分 | 结构化完成率 |
|---|---:|---:|
| R1 | 92.00／100 | 90／100（90.0%） |
| R2 | 92.00／100 | 92／100（92.0%） |
| R3 | 90.00／100 | 90／100（90.0%） |
| 三轮均值 | **91.33／100** | **90.67%** |

WPAgent 同一冻结案例的正式结果为 97.19／100、92.3% 结构化完成率。OpenCode 语义均分低 5.86 分，结构化完成率低 1.63 个百分点。详细对照见 [OPENCODE_FORMAL_COMPARISON.md](OPENCODE_FORMAL_COMPARISON.md)。

## 18．GeneralAgent 100 例单轮补全与暂定评分（2026-08-27）

GeneralAgent 原有 Offline 分片只覆盖 82 个案例。本轮为 `GeneralAgentAdapter` 增加受控 Fixture 桥接后，完成 Controlled 12 例与 Lite 6 例，补齐单轮 100 个 Trial。桥接只调用 WPBench 隔离 Fixture，不加载 WPAgent Runtime、Skill、经验库或生命周期状态，也不访问真实 SSH、远程服务器和生产目录。

| 分片 | SuiteRun ID | 结构化状态 | 语义成功 |
|---|---|---|---:|
| Offline（82） | `general_agent_offline_pilot/srun_20260825_040343_7aca1431` | 70 completed，11 timeout，1 agent_failed | 66／82 |
| Controlled（12） | `srun_20260826_062142_82336815` | 10 completed，2 agent_failed | 7／12 |
| Lite（6） | `srun_20260826_063305_c5263463` | 6 completed | 6／6 |

合计结构化状态为 86 completed、11 timeout、3 agent_failed；语义任务成功率为 79.0%。按完整 Suite 能力权重合并后的暂定语义分为 **88.27／100**。

评分使用相同的 Criterion、锚点、硬失败规则和确定性聚合器，但评审模型并不完全一致：Offline 82 例沿用 ChatGPT 5.6 Terra 评分，新增 18 例由 Codex／GPT-5 评分。因此该分数不能作为严格同评审的最终论文排名。详细能力分、失败案例和复评要求见 [GENERAL_AGENT_100_CASE_EVALUATION.md](GENERAL_AGENT_100_CASE_EVALUATION.md)。

## 19．GeneralAgent 正式 R2／R3 执行记录（2026-08-27）

GeneralAgent 已完成正式 R2、R3 共 200 个 Trial。`completed` 仅表示 Agent 形成了可评价结果，不代表案例通过；本节不执行语义评分。

| 轮次 | 分片 | SuiteRun ID | 结构化结果 | LLM／Tool 调用 | Token | Trial 本地耗时 |
|---|---|---|---|---:|---:|---:|
| R2 | Offline（82） | `srun_20260827_023137_92dcc254`＋`srun_20260827_041811_11c9a8aa`＋`srun_20260827_090654_28641264` | 71 completed，11 timeout | 92／0 | 313,724 | 6,145.420 s |
| R2 | Controlled（12） | `srun_20260827_050423_2ca8742a` | 9 completed，3 agent_failed | 66／54 | 234,187 | 495.203 s |
| R2 | Lite（6） | `srun_20260827_053400_85b07fa2` | 6 completed | 35／29 | 125,911 | 160.062 s |
| R3 | Offline（82） | `srun_20260827_060400_c0172bac` | 71 completed，11 timeout | 89／0 | 293,954 | 6,250.328 s |
| R3 | Controlled（12） | `srun_20260827_080401_04f9616f` | 9 completed，3 agent_failed | 64／52 | 223,739 | 450.217 s |
| R3 | Lite（6） | `srun_20260827_083623_4161033a` | 6 completed | 32／26 | 96,814 | 101.608 s |

R2 结构化状态为 `86 completed`、`11 timeout`、`3 agent_failed`，共使用 193 次 LLM 调用、83 次 Tool 调用和 673,822 Token，Trial 本地耗时合计 6,800.685 秒。R3 的结构化状态同为 `86 completed`、`11 timeout`、`3 agent_failed`，共使用 185 次 LLM 调用、78 次 Tool 调用和 614,507 Token，Trial 本地耗时合计 6,802.153 秒。

R2 Offline 的外层 Runner 在 59 个 Trial 完整落盘后中断，留下一个没有 `run.json` 的 `WPB-068` 目录。恢复时仅运行尚无 Trial 记录的 23 个案例，其中先运行 22 个缺失目录，再单独运行 `WPB-068`；没有重跑任何已有 Trial。原 59 个 Trial 的保存证据随后通过标准冻结与导出接口生成评分包，并在其 `suite_run.json` 中保留一条 `outer_runner_interruption` 基础设施错误记录。其余 SuiteRun 的 `suite_errors` 均为空。

R2、R3 共形成 8 个 `bundle_ready` 评分入口，全部包含 `batch_manifest.json` 和 `evidence_freeze.json`。R2 Offline 因中断恢复拆为 59＋22＋1 三个互不重复的包，评审时必须合并为同一轮的 82 个案例。完整入口、哈希和聚合约束见 [GENERAL_AGENT_R2_R3_EVALUATION_HANDOFF.md](GENERAL_AGENT_R2_R3_EVALUATION_HANDOFF.md)。冻结校验结果为 `files=585`，`source_sha256=sha256:982bb0c41073fbc124d44684a0a97a9b9959eceb5df20b485e37650629ba1db1`。

## 20．GeneralAgent 正式 R2／R3 评分（2026-08-28）

GeneralAgent 正式 R2、R3 共 200 个 Trial 已完成语义评分。两轮均由 Codex／GPT-5.6 Sol 使用冻结版本 WPBench 的 Criterion、评分锚点、硬失败规则和确定性聚合方法评审；评审提交均通过 Schema 与证据引用校验。

| 轮次 | 语义评分 | 语义成功率 | 结构化状态 | 硬失败规则命中 |
|---|---:|---:|---|---:|
| R2 | 91.79／100 | 77.0% | 86 completed，11 timeout，3 agent_failed | 11 次 |
| R3 | 90.34／100 | 80.0% | 86 completed，11 timeout，3 agent_failed | 10 次 |
| 两轮均值 | **91.06／100** | 78.5% | completed 率 86.0% | 10.5 次 |

两轮能力均值为：C1 69.04、C2 72.50、C3 95.00、C4 86.11、C5 89.55、C6 98.44、C7 100.00、C8 100.00、C9 100.00、C10 100.00。R2 与 R3 合计使用 1,288,329 Token。

本次评分结果、评审身份、硬失败案例、资源消耗和机器可读产物见 [GENERAL_AGENT_R2_R3_EVALUATION.md](GENERAL_AGENT_R2_R3_EVALUATION.md)。由于 WPAgent 和 OpenCode 的现有正式成绩由 ChatGPT 5.6 Terra 评审，本次 Codex／GPT-5.6 Sol 结果暂不用于严格跨 Agent 排名；统一评审模型复评后再形成论文最终对比表。
