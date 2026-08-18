# 生命周期操作

## 更新责任

代码负责能够确定的事实：生成 ID、校验引用、记录时间、保存状态、绑定 active ConfigVersion、登记 Tool 真实产物、关联 SoftwareRun/DownloadRun/ExternalRef，以及切换下一个依赖已满足的 WorkflowStep。

LLM 负责需要理解用户语义的判断：阶段是否真正开始、用户要求是否已全部满足、阻塞是否可恢复、是否允许跳过，以及 SimulationCase 是否完成、失败或取消。LLM 通过现有 `simulation_control` 工具保存判断，不直接编辑生命周期 JSON。

## 操作规则

- 创建工作流时，步骤初始状态通常为 `pending`。
- 更新当前步骤时，使用 `update_workflow_step_status`，并提供具体的 `status_reason`。
- `workflow_step_id` 只能使用当前 RuntimeContext 或 `list_workflow_steps` 返回的现有 ID；不得根据步骤标题拼接或猜测 `step_wps_prep` 一类 ID。找不到目标步骤时先查询，不执行状态更新。
- `SimulationCase` 的 `planning`、`ready`、`running` 与 `blocked` 由代码根据 WorkflowStep 保守同步；LLM 可在语义明确时通过 `update_workflow_step_status` 的案例状态参数更新总状态。
- 不要因为所有步骤都完成就自动把 SimulationCase 设为 `completed`；只有用户原始要求已满足时，后续再进行案例完成判断。
- 取消任务时，仅将 SimulationCase 设为 `cancelled`；当前 WorkflowStep 保持取消发生时的真实状态。

## 业务阶段判定

| Skill | 可进入 `completed` 的最低条件 | 应进入 `blocked` 的典型条件 |
|---|---|---|
| `simulation-planning` | 目标、硬约束、成功标准和 WorkflowStep 已明确 | 关键区域、时段、交付目标或用户决定缺失 |
| `data-preparation` | 所需数据覆盖用户区域、时段、分辨率和格式，并已登记 Artifact | 数据缺失、覆盖不足、下载失败或等待外部条件 |
| `wrf-namelist-generation` / `palm-namelist-generation` | 新 ConfigVersion 和配置 Artifact 已生成 | 关键参数、输入或网格契约不明确 |
| `wrf-namelist-validation` / `palm-namelist-validation` | ConfigVersion 校验通过并已激活 | 校验失败、配置缺失或硬约束不满足 |
| `wrf-execution` / `palm-execution` | 以步骤 description 为准；若包含完整运行，则 SoftwareRun 必须正常结束 | 环境、输入、配置或软件运行失败 |
| `wrf-job-monitoring` / `palm-job-monitoring` | SoftwareRun 正常结束且关键日志、预期输出存在 | 作业崩溃、日志异常或状态无法恢复确认 |
| `wrf-output-collection` / `palm-output-collection` | 用户需要的输出和日志已完整下载并登记 Artifact | 远程输出缺失、下载不完整或登记失败 |
| `wrf-output-validation` / `palm-output-validation` | 完整性、物理合理性和用户成功标准全部通过 | 输出缺失、验证失败或结果不满足用户要求 |
| `simulation-optimization` | 场景审阅和优化方案已形成，且用户已接受当前结果，或 Candidate 已完成同口径对比并形成结论 | 等待用户选择、缺少补充验证证据或 Candidate 迭代受阻 |
| `palmpy-workflow` / `palm-driver-generation` | static driver 已生成并登记，覆盖目标网格 | 地理输入缺失或 static driver 不符合契约 |
| `wrf4palm-workflow` | dynamic driver 已生成并通过时间、区域、变量检查 | WRF 输出不足或 dynamic driver 不符合契约 |
| `visualization-and-reporting` | 用户要求的图表/报告已生成并登记 Artifact | 输入结果缺失或无法覆盖用户要求 |
| `experience-and-evolution` | 经验条目有证据、范围和可复用结论 | 证据不足或结论无法追溯 |

进入 Skill 并不自动表示步骤 `running`；只有开始实际业务工作时才更新。单个 Tool 成功也不表示步骤 `completed`。若一个 WorkflowStep 覆盖多个 Skill，以该步骤 `description` 的完整完成条件为准。

## 关联闭环

- 配置生成 Tool 创建 ConfigVersion 和配置 Artifact；校验 Tool 写入 validation Artifact；激活后执行 Tool 才能使用。
- SoftwareRun 执行 Tool 自动绑定 active ConfigVersion、输入 Artifact、输出 Artifact、日志 Artifact 和 ExternalRef。
- 输出验证 Tool 为每次验证创建独立 Artifact，关联被验证的 SoftwareRun 和当前验证 WorkflowStep；失败报告也保留。
- WRF4PALM 使用 WRF SoftwareRun 的 `wrf_output` Artifact 选择输入，不按目录编号猜测来源。
- DownloadRun 只有在输出目录包含真实文件且成功登记 Artifact 后才能完成；服务报告完成但没有可登记产物时记为 `failed`。
- Artifact 创建时自动回填当前 WorkflowStep 的 `output_artifact_ids`；SoftwareRun 绑定输入时自动回填 `input_artifact_ids`。
- 业务工具生成的新内容使用新 Artifact ID，禁止覆盖已登记文件。`metadata.content_fingerprint`、文件清单和大小用于证明内容仍是发布时的版本。
- 通用 Python 代码只在当前案例 `work/{agent_run_id}/` 写工作文件；需要保留的文件调用 `publish_artifact` 后才成为 Artifact。前端通过 Artifact 内容 URL 访问，不直接访问 `data/`。
- 只读查询、状态检查、列表、搜索、Artifact 定位和文件检查不拥有业务生命周期状态；这些 Tool 失败时只记录本次取证失败，不修改 WorkflowStep、SimulationCase 或 SoftwareRun。
- 业务 Tool 只更新自己拥有的事实：软件执行 Tool 更新 SoftwareRun，收集 Tool 更新收集步骤和 Artifact，验证 Tool 更新验证步骤和验证 Artifact。后续阶段不得反向覆盖前一阶段的状态。
- 只有拥有当前业务阶段的 Tool 明确失败，且失败确实阻止步骤继续时，才把当前 WorkflowStep 设为 `blocked` 并路由 `recovery-management`；确认不可恢复后再由 LLM 设为 `failed`。
- 状态查询优先读取生命周期记录和 Artifact。远程目录在成功收集后被清理是正常事实，不得覆盖本地 Artifact 和 SoftwareRun 的已有成功证据。

业务 Skill 负责说明自身的开始、完成和阻塞条件；`recovery-management` 负责判断被阻塞步骤能否恢复或是否不可恢复。

## 经验沉淀触发

以下生命周期节点完成后，必须加载 `experience-and-evolution`，判断是否需要沉淀经验：

- `SimulationCase` 准备闭环为 `completed`、`failed` 或 `cancelled`。
- 关键 `SoftwareRun` 完成，且产生了可复用配置、运行环境、输入数据或执行经验。
- `WorkflowStep` 从 `blocked` 经恢复后完成。
- 输出验证、可视化报告或优化迭代形成明确结论。
- 用户明确要求总结、记住、沉淀或加入知识库。

加载 `experience-and-evolution` 后，只有证据充分且有复用价值时才调用 `write_experience`。如果没有可沉淀内容，应在回复中说明“本轮不新增经验”的理由，不要为了完成流程写入空泛经验。

## 可选优化闭环

- L1/L2 和用户主模拟硬约束满足后，SimulationCase 可以保持 `completed`；后续可选优化不重新打开案例终态。
- 优化过程使用新增 WorkflowStep、ConfigVersion、SoftwareRun 和 Artifact 表达，不覆盖原 Baseline。
- 等待用户选择优化方案时，optimization WorkflowStep 使用 `blocked`；用户继续后恢复为 `running`。
- Candidate 失败只影响对应 WorkflowStep／SoftwareRun。只要 Baseline 仍可用，不把已完成的 SimulationCase 改为 `failed`。
