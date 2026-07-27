# WorkflowStep 状态

`WorkflowStep` 只记录当前业务阶段的进度：

- `pending`：已规划，尚未开始。
- `running`：正在实际推进。
- `blocked`：暂时无法继续，但仍可能恢复。
- `completed`：本阶段完成条件已经满足。
- `failed`：恢复后确认不可继续。
- `skipped`：用户明确跳过，或已有可信产物使其无需执行。

主路径为：

```text
pending → running → completed
             ↓
          blocked → running
             ↓
           failed

pending → skipped
```

当前业务 Skill 按 [生命周期操作](lifecycle-operations.md) 判断状态和 `status_reason`，然后调用 `update_workflow_step_status`。开始、完成、阻塞、跳过或失败都必须写明原因。

`update_workflow_step_status` 还可选接收 `simulation_case_lifecycle_status` 和 `simulation_case_status_reason`。只有满足用户全部原始要求时才把案例设为 `completed`；只有恢复流程确认不可恢复时才设为 `failed`；用户取消时可只更新案例而保持当前步骤原状。

当当前步骤进入 `completed` 时，代码自动把 `RuntimeContext.workflow_step_id` 切换到下一个前置依赖已满足的 `pending` 步骤。没有下一个可执行步骤时，保持指向当前已完成步骤。

当前业务阶段的执行 Tool 发生真实错误并阻止步骤继续时，当前步骤进入 `blocked`，并加载 `recovery-management`。恢复成功后改回 `running`；只有确认不可恢复时才改为 `failed`。

只读检查、路径定位、列表、搜索和状态查询失败不改变任何生命周期状态。它们只能补充或缺失证据，不能把正在运行或已经完成的业务步骤改为 `blocked`。

不要把加载 Skill、单个 Tool 成功或 SoftwareRun 成功直接视为步骤完成。

`simulation-optimization` 等待用户选择方案时使用 `blocked`。用户确认后恢复为 `running`，并追加 Candidate 工作流；用户接受当前结果时，在优化报告登记后进入 `completed`。可选优化发生在已完成 SimulationCase 上时，WorkflowStep 继续记录真实进度，但不重新打开 SimulationCase 终态。
