# 产物与生命周期

本文件用于约束 `visualization-and-reporting` 阶段的 Artifact 和生命周期同步。

## WorkflowStep 状态

进入本阶段并开始真实绘图或报告写作时，使用 `update_workflow_step_status` 将当前 `visualization-and-reporting` 步骤设为 `running`。

可以设为 `completed` 的最低条件：

- 用户要求的图表或报告已生成。
- 报告 Artifact 已登记。
- 报告能追溯到使用的输出 Artifact、验证 Artifact 和图表路径。
- 没有未说明的硬约束缺口。

应设为 `blocked` 的情况：

- 缺少当前输出 Artifact。
- 缺少必要验证结果。
- 图表所需变量、时段、domain 或参考数据缺失。
- 绘图或报告工具失败且不能直接恢复。

## Artifact 规则

### 输入 Artifact

本阶段输入通常包括：

- `wrf_output` 或 `palm_output`。
- `wrf_output_validation` 或 `palm_output_validation`。
- 可选的雷达、ERA5、站点观测或 L4 专项结果 Artifact。

### 输出 Artifact

本阶段输出至少包括：

- `simulation_report`：由 `generate_simulation_report` 生成并登记。

图表、表格、绘图摘要和实际运行脚本使用 `publish_artifact` 独立登记。`generate_simulation_report` 通过 `figure_artifact_ids_json` 引用图表 Artifact，不保存裸路径。

同名文件不是同一产物。任何修订、重绘或重新验证都创建新的 `artifact_id`；旧 Artifact 保持不可变。只有当前报告明确引用的新 Artifact 才代表当前结果。

## SimulationCase 状态

不要因为生成了图表或报告就自动把 `SimulationCase` 标记为 `completed`。

只有满足以下条件时，才可同时更新 `SimulationCase` 为 `completed`：

- 用户原始目标全部满足。
- 必需的 WRF/PALM/WRF4PALM 输出已生成并验证通过。
- 用户要求的图表或报告已完成。
- 报告中说明了所有重要限制，且这些限制不违反用户硬约束。

如果用户还要求后续 PALM、WRF4PALM、经验沉淀或更多验证，则只完成当前 WorkflowStep，不完成整个 SimulationCase。

## 失败处理

绘图或报告业务 Tool 真实失败且阻止本阶段继续时，才把当前步骤设为 `blocked` 并加载 `recovery-management`。只读文件定位或检查失败只表示取证路径错误，应回到 Artifact.locations 重新解析，不修改生命周期状态。
