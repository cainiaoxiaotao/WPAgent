# SimulationCase 管理

本文件用于创建、复用、激活和更新 `SimulationCase`。`SimulationCase` 是一次数值模拟任务的业务容器，挂在 `Project → Conversation` 之下，并承载后续 `WorkflowStep`、`SoftwareRun`、`ConfigVersion`、`Artifact` 等记录。

## 生命周期位置

层级关系：

```text
Project
  → Conversation
    → SimulationCase
      → WorkflowStep
        → SoftwareRun / ConfigVersion / Artifact
```

闲聊、普通问答或知识查询不需要创建 `SimulationCase`。只有当用户明确要进行 WRF、PALM、WRF-PALM、数据准备、诊断、验证、可视化等可追踪模拟工作流时，才需要创建或复用 `SimulationCase`。

## 复用还是创建

优先判断当前 `RuntimeContext` 是否已有 `simulation_case_id`：

1. 如果用户明确指定已有 `simulation_case_id`，优先复用，并核对目标是否一致。
2. 如果当前 `RuntimeContext` 已指向一个 `SimulationCase`，且用户需求仍属于同一模拟任务，继续复用。
3. 如果用户提出新的区域、时间、模型链或目标，且与当前案例明显不同，建议创建新的 `SimulationCase`。
4. 不要把一个新的模拟任务强行塞进无关的旧 `SimulationCase`。

## 创建 SimulationCase 时应记录的信息

`SimulationCase` 的核心字段应保持简洁：

```json
{
  "simulation_case_id": "sim_YYYYMMDD_xxxxxx",
  "project_id": "当前项目",
  "conversation_id": "当前对话",
  "title": "面向用户可读的案例标题",
  "objective": "模拟目标和范围",
  "lifecycle_status": "planning",
  "active_workflow_step_id": null,
  "metadata": {}
}
```

`metadata` 可记录规划阶段的补充信息，例如：

```json
{
  "simulation_type": "wrf",
  "target_area": "用户关心区域",
  "simulation_domain": "计算区域或待定",
  "target_time": "用户关心时段",
  "target_timezone": "已确认的用户时区或待确认",
  "simulation_time": "已确认的实际运行时段；未确认 spin-up 时与 target_time 相同",
  "source_timezones": {},
  "parameter_provenance": {},
  "assumptions": [],
  "known_constraints": [],
  "hard_constraints": [],
  "success_criteria": [],
  "forbidden_downgrades": [],
  "missing_required_info": [],
  "remote_environment": {}
}
```

如果信息不足，应把缺失项写入 `missing_required_info`，并参考 [追问策略](clarification-policy.md) 追问。

`metadata` 中的关键参数必须区分来源。用户明确值写为 `user_explicit`，当前数据
检查结果写为 `verified_data`，当前案例计算结果写为 `derived`，历史经验和模板
建议写为 `proposed`。`proposed` 参数不得进入 `hard_constraints`，也不得在用户
确认前改变模拟时段、区域、站点集合或计算规模。

## 硬约束记录

用户明确要求的目标必须写入 `metadata`，不能只停留在对话文本中。推荐结构见 [执行约束与禁止降级](execution-constraints.md)。

至少记录：

- `requirements`：区域、时间、分辨率、模型链路、数据源、输出用途。
- `hard_constraints`：不可自动降级的目标。
- `success_criteria`：什么条件下才算完成。
- `forbidden_downgrades`：未经用户确认不得执行的替代方案。

如果用户要求雷达融合，必须记录雷达融合为硬约束。后续 data-preparation、wrf-namelist-generation、wrf-execution 和 wrf-output-validation 都要以此为准。

## 状态建议

`SimulationCase.lifecycle_status` 可使用以下业务语义：

- `planning`：正在澄清需求或规划步骤。
- `ready`：规划完成，等待下一步执行。
- `running`：已有 `WorkflowStep` 或 `SoftwareRun` 在执行。
- `blocked`：缺少用户输入、数据、环境或资源条件。
- `completed`：案例工作流完成。
- `failed`：案例失败且需要诊断。

状态不是严格枚举，但要保持一致、可读、可检索。

## RuntimeContext 更新

创建或复用 `SimulationCase` 后，应让 `RuntimeContext` 指向：

```json
{
  "project_id": "当前项目",
  "conversation_id": "当前对话",
  "simulation_case_id": "当前案例",
  "workflow_step_id": "当前或下一步 WorkflowStep"
}
```

调用 `create_simulation_case` 创建案例，或通过 `list_simulation_cases`、`get_simulation_case` 确认应复用的案例。不要调用旧 `case` 工具替代。`project_id` 和 `conversation_id` 由 Runtime 注入，通常不需要自行填写。

## 下一步

`SimulationCase` 创建或复用完成后，进入 [WorkflowStep 创建与维护](plan-creation.md)。规划完成后，按照 [WorkflowStep 交接](stage-handoff.md) 说明下一步。
