# 生命周期对接

本阶段复用现有生命周期模型，不新增生命周期对象。状态含义由 `lifecycle-management` 统一定义。

## 对象关系

- `SimulationCase`：用户整体模拟任务。可选优化不得破坏已完成的基础模拟闭环。
- `WorkflowStep`：记录评价、诊断、等待用户、Candidate 执行、比较和决策。
- `ConfigVersion`：每个 Candidate 使用新版本并关联父版本。
- `SoftwareRun`：Baseline 和每个 Candidate 都是独立运行。
- `Artifact`：保存优化包、实际脚本、指标、图表和报告。

## Artifact 类型

- `scenario_evaluation`：`evaluation_contract.json`。
- `optimization_hypothesis`：`hypothesis_cards.json`。
- `optimization_experiment_plan`：`experiment_plan.json`。
- `optimization_script`：本轮实际运行的稳定脚本和场景化脚本。
- `optimization_evidence`：指标包、`optimization_evidence.json` 和证据图表。
- `optimization_decision`：`optimization_decision.json`。
- `optimization_report`：面向用户的完整报告。

调用 `publish_artifact` 时，`source_paths_json` 必须使用位于当前 SimulationCase 下的实际路径。先使用 `inspect_path` 验证路径，避免反复猜测。脚本和脚本输出必须一起发布。

## WorkflowStep 状态

- 开始评价或诊断：`running`。
- 等待用户确认方案：`blocked`。
- 用户确认后恢复：`running`。
- Candidate 链已创建：如果本步骤只是“方案设计步骤”，可以 `completed` 并进入第一个真实 Candidate Skill；如果本步骤同时负责 Candidate 比较和决策，则保持 `running`，直到比较包发布后再按用户决策更新。
- Candidate 失败：加载 `recovery-management`；Baseline 和已完成的 SimulationCase 不改为失败。
- 比较证据不足：当前优化步骤保持 `running`；等待外部数据时设为 `blocked`。
- 用户确认保留 Baseline，`baseline_review` 门禁通过并发布审阅证据：当前步骤可以 `completed`。
- Candidate 完成比较，`candidate_comparison` 门禁通过并发布完整优化包，但用户尚未作出最终选择：当前步骤设为 `blocked`，等待用户决策。
- Candidate 完成比较，门禁通过，且用户已经用真实消息确认接受 Candidate、保留 Baseline 或继续迭代：当前步骤按对应决策推进；只有不再需要继续本轮优化时才设为 `completed`。

不得因为 LLM 已生成文字回复就完成 WorkflowStep。所有 ID 由现有工具创建，LLM 不直接编辑生命周期 JSON。

进入本 Skill 后先读取 RuntimeContext，并在第一项实质工作前把当前 optimization WorkflowStep 更新为 `running`。如果当前步骤不属于本次优化，或依赖尚未完成，则创建／选择正确步骤；禁止在结束时临时把一个无关的 `pending` 步骤补写为 `running → completed`。

门禁通过只说明优化包结构和证据一致，不代表用户已经作出最终选择。比较完成但仍等待用户接受、回退或继续时，将当前步骤设为 `blocked`；收到真实用户决定后恢复为 `running`，记录决策并完成。

工作目录必须使用 Runtime 注入的 `optimization_workdir`，不要自行推导或改写路径。同一 AgentRun 比较多个 Candidate 时使用 `comparisons/{candidate_run_id}/` 子目录。不得使用日期或自拟别名代替生命周期 ID。
