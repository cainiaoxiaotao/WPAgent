---
name: lifecycle-management
description: 为 WPAgent 的 Project、Conversation、SimulationCase、WorkflowStep、ConfigVersion、SoftwareRun、DownloadRun、Artifact、ExternalRef、RuntimeContext、AgentRun 和 Trace 提供唯一的生命周期语义与更新规则。任意业务 Skill 需要读取、创建、关联或改变生命周期记录时都必须路由到本 Skill。
tool_groups:
  - simulation_control
---

## 职责

该 Skill 提供数值模拟流程共享的生命周期上下文和状态规则。它不是一个独立的 WorkflowStep，不负责数据准备、配置生成、软件执行或结果验证。

## 使用边界

- 读取字段含义和对象关系时，读取 [生命周期模型](references/lifecycle-model.md)。
- 判断字段由代码还是 LLM 维护、业务阶段何时开始或结束时，读取 [生命周期操作](references/lifecycle-operations.md)。
- 判断或更新 WorkflowStep 与 SimulationCase 状态时，读取 [WorkflowStep 状态](references/workflow-step-status.md)，使用 `simulation_control` 工具。
- SoftwareRun、DownloadRun、ConfigVersion、Artifact 和 ExternalRef 由执行它们的现有业务工具自动创建和关联，LLM 不编造 ID，也不通过文件工具直接修改 JSON。
- `execute_python` 等通用执行工具产生的持久文件必须调用 `publish_artifact` 发布；未发布的工作文件不属于生命周期产物，不能用于最终回复或完成 WorkflowStep。
- 不把加载 Skill、单个 Tool 成功或 SoftwareRun 成功直接视为 WorkflowStep 完成。

## References 目录

- [lifecycle-model.md](references/lifecycle-model.md)：全部生命周期对象、字段含义和层级关系。
- [workflow-step-status.md](references/workflow-step-status.md)：WorkflowStep 状态和转换规则。
- [lifecycle-operations.md](references/lifecycle-operations.md)：代码与 LLM 的更新责任、业务阶段判定和闭环约定。
