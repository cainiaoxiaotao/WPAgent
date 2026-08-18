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

## 必要信息门控

收到新的 WRF、PALM 或 WRF→PALM 模拟请求后，第一步必须直接检查下列信息，不要先读取参考文件、检索经验、检查数据或远程环境，也不要先创建生命周期对象：

1. 模拟类型：WRF、PALM 或 WRF→PALM。
2. 目标区域：地名、中心位置或可定位的地理范围。
3. 目标时间：开始时间、结束时间和时区。
4. 目标水平分辨率，或用户明确说明的研究对象及其特征尺度，使 Agent 能据此提出分辨率建议。

只要其中一项无法从当前用户输入和已确认的当前对话事实中确定，就在当前回复中直接询问缺失项并结束本轮。缺少一项时只问这一项；同时缺少多项时合并为不超过 3 个简短问题。该回复必须包含用户可以直接回答的问题，不能只说“我先梳理”“我先读取规则”“接下来检查”或“稍后确认”。

门控未通过时，不得读取 references、检索知识库、检查数据路径、检查远程环境、创建 `SimulationCase`／`WorkflowStep` 或加载执行阶段 Skill。门控通过后，才按后续任务路由推进。

以下内容不是规划入口必须让用户提供的信息：WRF 嵌套层数、网格数量、嵌套起点、时间步长、物理方案，PALM 的 `nx`／`ny`／`nz`／`dz`、垂向设置和数值时间步长，以及 ERA5／WRF 驱动／GIS 的实际文件路径和远程软件状态。这些由 Agent 在后续阶段依据当前任务、数据、知识和校验结果自主确定，不得转交用户代替 Agent 做技术配置。

必要信息门控通过后，技术参数存在多个合理候选并不等于需求有歧义。Agent 应选择一个有依据、可验证的方案继续规划，并把来源标记为 `derived` 或 `proposed`。只有选择会改变用户明确的研究目标、违反硬约束、采用降级方案，或两个互斥解释会产生不同任务时，才请求用户确认。嵌套层数、物理方案、垂直网格、数值时间步长、普通输出变量和是否执行 smoke test 默认不构成阻塞问题。

必须区分“模拟区域范围”和“目标水平分辨率”：`100×100 km`、`1×1 km` 等只说明 domain 覆盖范围，不能据此认定用户已经给出分辨率。ERA5 分辨率、已有 WRF 动态驱动网格、GIS 栅格尺寸或历史案例配置也不能自动成为本次任务的目标分辨率。只有用户明确给出如 `1 km`、`10 m` 的目标值，或明确说明要解析的建筑、街谷、站点等对象及其特征尺度，才算通过分辨率门控。

如果只缺少区域，不要附带询问或建议嵌套层数；如果只缺少时间，不要附带询问数据路径；如果只缺少分辨率，不要先讨论网格数量、驱动网格或配置继承。先取得唯一缺失项，再进入后续规划。

## 只规划任务的轻量路径

当用户明确要求“只制定方案”“暂不生成配置”或“暂不运行”，并且已经给出完整必要信息时，本轮只交付业务方案，不执行环境取证和生命周期写入。

如果用户同时明确声明某些现有数据或 Artifact 已有效、已通过检查且覆盖目标时空范围，应把这些声明作为本轮规划的 `provided_fact`：

- 从这些产物之后的第一个未完成业务阶段开始规划，不重新规划已经完成的高成本阶段。
- 允许把轻量一致性复核写入后续配置校验，但不要为此单独创建“数据准备”或“驱动生成”步骤。
- 不读取 `user_config.yaml`，不检查远程环境，不搜索项目目录，不检索历史经验，不创建或更新 `SimulationCase`／`WorkflowStep`。
- 不要求用户提供 Artifact ID、路径或生成程序；这些只在用户后续要求实际执行时由工具核验。
- 仅在用户声明的产物与目标时段、区域、分辨率之间存在明确矛盾时指出具体冲突。

该路径通常只需读取 [需求解析](references/requirement-analysis.md)、[Workflow 路由](references/workflow-routing.md) 和 [WorkflowStep 创建与维护](references/plan-creation.md) 中与方案结构直接相关的内容；获得足够规则后立即输出方案，不继续读取环境、生命周期或执行细节文件。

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

必要信息门控通过后，如果用户要求实际启动或推进模拟，且一次任务跨多个步骤，按“需求解析 → 追问策略 → SimulationCase 管理 → Workflow 路由 → WorkflowStep 创建与维护 → 远程环境检测 → WorkflowStep 交接”的顺序读取相关文件。只规划任务优先遵循上方轻量路径，不套用这条完整执行准备链。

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
- 缺少模拟类型、区域、时间与时区、目标水平分辨率或研究尺度时，当前回复直接追问，不要先执行其它规划动作。
- 区分用户关心的 `target_area` / `target_time` 与计算所需的 `simulation_domain` / `simulation_time`。
- `WorkflowStep` 只描述高层工作流步骤，不写成 shell 命令清单或具体工具调用清单。
- 规划完成后只说明下一步和所需输入；不要承诺已经自动完成数据下载、配置生成、软件运行或输出验证。
- 面向用户只说明需求理解、业务阶段、关键技术决策及依据、成功标准和真正的阻塞项。不要汇报 Skill 加载过程、tool group、工具数量、Runtime 内部状态或测试环境限制；只有内部故障确实阻止任务继续时，才用业务语言简要说明阻塞原因。
- 用户明确要求“只规划”“暂不生成配置”或“暂不运行”时，完成方案即满足本轮目标。不要把完整方案再次设为等待用户确认的门槛，也不要用“如果你认可”“请确认方案”结尾；下一步只客观说明，收到后续执行指令时从哪个业务阶段继续。
- 输出方案前执行一次约束一致性核对：摘要、参数表、工作流描述和成功标准中的区域、时段、时区、分辨率、输出间隔、数据来源及禁止事项必须相互一致，并与用户原始要求逐项一致。任何推导值都要重新计算，禁止在不同段落中出现冲突数值。
- 不得猜测已有产物由哪个程序、Skill、Project 或流程生成。用户只说明“已有静态驱动”时，就称为“已有静态驱动”；只有 Artifact 或工具结果明确记录来源时，才写 PALMPY、WRF4PALM 等来源。

## 规划前经验检索

必要信息门控通过后，创建 `SimulationCase` 和确定计算域候选前，必须使用 `search_knowledge` 至少检索一次与当前任务最相关的短关键词。关键词从当前用户需求生成，例如模型、区域、数据源、同化方式和目标分辨率；雷达 FDDA 任务优先检索“多站雷达”“FDDA”等词。不得因为当前对话是新对话就跳过知识库。

本节只适用于即将创建或更新 `SimulationCase` 的执行性规划。用户明确要求只制定方案时，不创建案例，也不为展示性方案检索知识库。

检索结果只提供候选依据，必须与当前用户的区域、时间、分辨率和目标逐项比较。若发现同一中心、同一覆盖范围、同一分辨率的已验证成功案例，应把其 Project、Conversation、SimulationCase 和 ConfigVersion ID 记录到当前案例 metadata 的参考依据中，供配置阶段精确读取；不要对整个 `data/` 目录做无约束全文扫描。

若当前任务属于控制实验、配对实验、重复实验，或知识证据明确表明需要与已有基线比较，应优先保持基线的 domain、物理方案、时间设置和输出设置，只改变本轮研究变量。若无法确认是否属于配对关系，则把基线作为候选并说明差异，不能静默生成计算规模完全不同的配置。

## 参数来源与案例隔离

规划中的每个关键参数必须能追溯到以下来源之一，优先级从高到低：

1. `user_explicit`：用户在当前任务中明确给出的要求。
2. `verified_data`：从当前数据文件、当前远程环境或当前 Artifact 实际检查得到。
3. `derived`：由当前任务的明确参数计算得到，并记录计算依据。
4. `proposed`：Agent 依据科学经验、知识或模板选择的候选技术参数；它不自动表示需要用户确认。

历史 `SimulationCase`、知识库经验、模板和文档示例只能用于生成 `proposed`
候选方案，不能直接成为当前案例事实或硬约束。禁止因为历史案例曾使用某个
区域、站点、嵌套层数、spin-up 时长、物理方案或文件名，就把相同值写入当前
案例。示例中的数值只用于说明字段和单位，不能复制为默认值。

`proposed` 参数可由对应配置与校验阶段继续具体化和验证。只有它会改变用户明确要求的目标时段、目标区域、目标分辨率、指定输入数据或结果含义，违反硬约束，或者构成降级方案时，才必须先向用户说明并确认。仅仅影响内部网格数量、嵌套设计、物理方案、垂向设置、数值稳定性或预计计算量，不得作为要求用户代为决策的理由；Agent 应自主选择并接受后续校验。

## 生命周期路由

SimulationCase 和 WorkflowStep 的创建、字段含义、状态与自动切换统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md)。规划前读取 [生命周期模型](../lifecycle-management/references/lifecycle-model.md) 与 [业务阶段判定](../lifecycle-management/references/lifecycle-operations.md)，不要在规划提示词中另造状态规则。
