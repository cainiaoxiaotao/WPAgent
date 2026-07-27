---
name: simulation-planning
description: 将 WRF、PALM、WRF-PALM 耦合模拟需求转为 SimulationCase、WorkflowStep 和 RuntimeContext 语义下的结构化规划。用于解析需求、澄清缺失信息、定义模拟案例、规划工作流步骤、检查远程环境可行性并准备下一步交接；不负责下载数据、生成配置、提交软件运行或验证输出。
requires_skills:
  - lifecycle-management
step_patterns:
  - analyze_simulation_requirement
  - create_simulation_case
  - reuse_simulation_case
  - create_workflow_steps
  - update_runtime_context
  - check_remote_environment
  - handoff_workflow_step
tool_groups:
  - simulation_control
  - knowledge
  - remote
  - skill_control
---

## 职责

该 Skill 是数值模拟工作流入口。它负责理解用户想做的 WRF、PALM 或 WRF-PALM 耦合任务，判断信息是否足够，形成 `SimulationCase` 和 `WorkflowStep` 级别的规划，并说明当前 `RuntimeContext` 应指向哪个对话、模拟案例和工作流步骤。

该 Skill 不执行模拟本身，不下载数据，不生成 WRF/PALM 配置，不提交远程软件运行，不做输出验证。需要后续能力时，应通过 `load_skill` 请求加载对应 Skill，或在回复中明确建议下一步应进入哪个 `WorkflowStep`。

## 任务路由

根据当前任务读取对应分文件：

- 需要理解用户需求、抽取模拟目标、区域、时间、模式类型时，读取 [需求解析](references/requirement-analysis.md)。
- 用户信息不足、意图不清楚、需要追问时，读取 [追问策略](references/clarification-policy.md)。
- 需要创建、复用、激活或更新 `SimulationCase` 时，读取 [SimulationCase 管理](references/case-management.md)。
- 需要创建、读取、更新或反思 `WorkflowStep` 时，读取 [WorkflowStep 创建与维护](references/plan-creation.md)。
- 需要根据 WRF、PALM、WRF-PALM、诊断、数据准备、优化或可视化需求选择工作流模板时，读取 [Workflow 路由](references/workflow-routing.md)。
- 需要把用户明确要求转为硬约束、成功标准或禁止降级项时，读取 [执行约束与禁止降级](references/execution-constraints.md)。
- 用户要求融合雷达数据、雷达同化、CDWL 同化或把雷达观测加入 WRF 时，读取 [WRF 雷达 FDDA 跨阶段流程](references/radar-fdda-workflow.md)。
- 需要检查远程连接、WRF/PALM 基础环境或记录环境限制时，读取 [远程环境检测](references/remote-environment-check.md)。
- 规划完成后需要说明下一步骤、交接信息或动态 Skill 加载方式时，读取 [WorkflowStep 交接](references/stage-handoff.md)。

如果一次任务跨多个步骤，按“需求解析 → 追问策略 → SimulationCase 管理 → Workflow 路由 → WorkflowStep 创建与维护 → 远程环境检测 → WorkflowStep 交接”的顺序读取相关文件。

## References 目录

`references/` 下的分文件及作用如下：

- [requirement-analysis.md](references/requirement-analysis.md)：解析用户模拟需求，抽取模拟类型、目标区域、计算区域、目标时间、运行时间、模拟目标和约束。
- [clarification-policy.md](references/clarification-policy.md)：判断缺失信息是否必须追问，控制追问数量和追问方式。
- [case-management.md](references/case-management.md)：说明如何创建、复用、激活和更新 `SimulationCase`，以及如何组织 metadata。
- [plan-creation.md](references/plan-creation.md)：说明如何选择 workflow template、如何创建 `WorkflowStep` 列表、如何更新步骤状态。
- [workflow-routing.md](references/workflow-routing.md)：说明如何根据 WRF、PALM、WRF-PALM、诊断、数据准备、优化或可视化需求选择 workflow template 和下一步。
- [execution-constraints.md](references/execution-constraints.md)：说明如何记录硬约束、成功标准和禁止降级项，防止后续阶段擅自改变用户目标。
- [radar-fdda-workflow.md](references/radar-fdda-workflow.md)：说明雷达 FDDA 从需求识别、数据准备、配置生成、执行到验证的跨阶段流程。
- [remote-environment-check.md](references/remote-environment-check.md)：说明 planning 阶段如何检查远程连接和基础环境，以及哪些远程操作不应在规划阶段执行。
- [stage-handoff.md](references/stage-handoff.md)：说明规划完成后的下一步建议、交接信息和动态 Skill 加载边界。

## 可用工具边界

当前可用 tool group 以 Runtime 实际暴露为准。规划阶段通常只需要：

- simulation_control：创建、读取 `SimulationCase`，批量创建和维护 `WorkflowStep`。
- knowledge：查询已有经验和知识。
- remote：检查远程连接和基础环境；不要执行删除、修改、提交作业等动作。
- skill_control：需要后续能力时，可使用 `load_skill` 加载对应 Skill。

旧 `case`、`plan` 工具组已不作为新生命周期入口使用。不要再调用或要求调用旧案例、旧计划或旧计划步骤工具。

创建新案例时调用 `create_simulation_case`；判断是否复用时调用 `list_simulation_cases` 或 `get_simulation_case`。规划步骤时调用 `create_workflow_steps`，不要逐条编造生命周期 ID。工具返回的 ID 由 Runtime 自动写入 `RuntimeContext`。

## 通用原则

- 先判断当前 `RuntimeContext` 是否已有 `simulation_case_id` 和 `workflow_step_id`，再决定复用还是建议创建新对象。
- 缺少区域、时间、模拟目标等关键信息时，先追问，不要直接编造。
- 区分用户关心的 `target_area` / `target_time` 与计算所需的 `simulation_domain` / `simulation_time`。
- `WorkflowStep` 只描述高层工作流步骤，不写成 shell 命令清单或具体工具调用清单。
- 规划完成后只说明下一步和所需输入；不要承诺已经自动完成数据下载、配置生成、软件运行或输出验证。

## 生命周期路由

SimulationCase 和 WorkflowStep 的创建、字段含义、状态与自动切换统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md)。规划前读取 [生命周期模型](../lifecycle-management/references/lifecycle-model.md) 与 [业务阶段判定](../lifecycle-management/references/lifecycle-operations.md)，不要在规划提示词中另造状态规则。
