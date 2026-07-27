# WorkflowStep 创建与维护

本文件用于创建和维护 `WorkflowStep` 列表。`WorkflowStep` 描述数值模拟案例中的高层工作流步骤，不是具体工具调用脚本，也不是旧 `Plan` 对象。

## 生命周期位置

一个 `SimulationCase` 可以包含多个 `WorkflowStep`。每个步骤对应一个阶段性目标，例如数据准备、配置生成、软件运行、结果验证、诊断修复、可视化报告或经验沉淀。

`WorkflowStep` 持久化后包含以下字段。它是保存到记录中的完整对象，不等同于传给 `create_workflow_steps` 的 `steps_json`。标准阶段的 `title` 使用真实 Skill 名称，使 Runtime 能在动态加载 Skill 时自动对齐活动步骤；面向用户的说明写入 `description`：

```json
{
  "workflow_step_id": "step_YYYYMMDD_xxxxxx",
  "simulation_case_id": "sim_YYYYMMDD_xxxxxx",
  "order_index": 1,
  "title": "data-preparation",
  "description": "准备 WRF 所需 ERA5 或 GFS 输入数据",
  "skill_refs": ["data-preparation"],
  "lifecycle_status": "pending",
  "status_reason": "",
  "depends_on_step_ids": [],
  "input_artifact_ids": [],
  "output_artifact_ids": [],
  "metadata": {}
}
```

## `steps_json` 输入契约

创建步骤时，`create_workflow_steps` 的 `steps_json` 必须是非空 JSON 数组。数组中的每个对象表示一个高层工作流步骤，不表示工具调用，也不表示一条 shell 命令。

规划阶段应只传入下列字段：

| 字段 | 是否必填 | 类型 | 用途与填写规则 |
| --- | --- | --- | --- |
| `title` | 是 | string | 标准阶段填写真实 Skill 名称，例如 `data-preparation`、`wrf-namelist-generation`、`simulation-optimization`。这用于 Runtime 自动对齐；中文说明放在 `description`。 |
| `description` | 否 | string | 说明该步骤的目标、输入、边界和完成条件。不要写成工具调用或 shell 命令。 |
| `skill_refs` | 否 | string[] | 推进该步骤通常需要加载的 Skill 名称，例如 `["data-preparation"]`。规划步骤可填写 `["simulation-planning"]`。 |
| `lifecycle_status` | 否 | string | 初次创建通常填写 `pending`，省略时也默认为 `pending`。只有正在执行的当前步骤才可为 `running`。 |
| `status_reason` | 否 | string | 仅在创建时就明确处于 `blocked`、`skipped` 等状态时填写原因；普通待执行步骤保持空字符串。 |
| `depends_on_step_ids` | 否 | string[] | 显式依赖的已有步骤 ID。默认顺序工作流不要填写，由 `sequential=true` 自动让后一步依赖前一步。 |
| `input_artifact_ids` | 否 | string[] | 已存在且本步骤必须使用的 Artifact ID。没有已登记产物时保持空数组。 |
| `output_artifact_ids` | 否 | string[] | 创建阶段通常保持空数组。实际产物创建并登记后再回写，不要预先编造 Artifact ID。 |
| `metadata` | 否 | object | 保存本步骤特有的结构化信息，例如硬约束摘要、成功标准摘要、待确认项或数据来源说明。 |

以下字段由系统管理，**不要放入 `steps_json`**：

- `project_id`、`conversation_id`、`simulation_case_id`：由 Runtime 注入当前上下文。
- `workflow_step_id`：由系统创建，不能由 LLM 编造。
- `order_index`：由系统按数组顺序分配。
- `created_at`、`updated_at`、`started_at`、`completed_at`：由记录层在创建或状态变化时写入。

推荐的最小输入如下：

```json
[
  {
    "title": "data-preparation",
    "description": "确认并准备覆盖目标区域和目标时段的 WRF 输入数据。",
    "skill_refs": ["data-preparation"]
  },
  {
    "title": "wrf-namelist-generation",
    "description": "根据已确认的区域、时段、分辨率和物理方案生成并校验 WPS 与 WRF 配置。",
    "skill_refs": ["wrf-namelist-generation"]
  },
  {
    "title": "wrf-execution",
    "description": "在远程环境执行 WPS 和 WRF，持续监控运行状态并保存必要日志。",
    "skill_refs": ["wrf-execution"]
  },
  {
    "title": "wrf-output-validation",
    "description": "检查最终输出是否完整满足用户要求的区域、时段、分辨率和数据内容。",
    "skill_refs": ["wrf-output-validation"]
  },
  {
    "title": "simulation-optimization",
    "description": "完成场景化科学审阅、补充验证和优化方案；用户确认后组织 Candidate 迭代。",
    "skill_refs": ["simulation-optimization"]
  }
]
```

### 依赖与顺序规则

- 默认使用 `sequential=true`。数组第一个步骤没有依赖，后一个步骤自动依赖前一个步骤。
- 标准 WRF、PALM 和 WRF4PALM 工作流应保持顺序依赖，避免为了表现复杂性手写依赖关系。
- 只有已有可引用的 `WorkflowStep`，或后续工具已支持由系统分配依赖 ID 时，才使用 `depends_on_step_ids`。
- 当前阶段不应通过 `steps_json` 手写 `workflow_step_id` 来构造同批次并行依赖。并行工作流需要单独设计与实现后再使用。
- `active_step_index` 是工具的独立参数，表示数组中哪个步骤会成为当前活动步骤。通常为 `0`，即第一个待推进的步骤。

### 初始状态规则

- 新建的未执行步骤使用 `pending`。
- 只有创建请求本身正在执行的步骤才可以初始化为 `running`；不要把未来步骤预设为 `running`。
- 已知缺少用户确认、数据或远程环境时，可以初始化为 `blocked`，并在 `status_reason` 写明具体缺口。
- 不要在规划阶段将数据准备、配置生成、软件运行、验证或报告步骤标记为 `completed`。
- `failed` 只用于已经发生且已确认的步骤失败；规划阶段遇到不确定性应使用 `blocked`，并交由 `recovery-management` 处理。

## 创建前信息收集

创建 `WorkflowStep` 前，先结合 [需求解析](requirement-analysis.md)、[追问策略](clarification-policy.md) 和 [SimulationCase 管理](case-management.md) 判断信息是否足够。不要为了创建步骤编造关键参数。

WRF、PALM 或 WRF-PALM 模拟任务至少应确认或记录：

```text
□ 模拟区域或中心经纬度
□ 模拟起止时间
□ 模拟目标，例如天气过程复盘、城市热环境、污染扩散或 WRF 驱动 PALM
□ 模式类型：wrf、palm、wrf_to_palm、data_preparation、visualization 或诊断类任务
□ 已有数据、已有结果、远程环境或用户指定约束
□ 用户硬约束、禁止降级项和最终成功标准
```

以下信息不一定阻塞创建 `WorkflowStep`，但如果缺失，应写入 `SimulationCase.metadata` 或对应步骤的 `description / metadata`，交给后续步骤继续确认：

```text
□ 嵌套层数和水平分辨率
□ 计算区域 simulation_domain
□ 含 spin-up 的 simulation_time
□ 物理方案偏好或默认方案是否可接受
□ 数据源偏好，例如 ERA5、GFS、用户上传数据或已有 wrfout
□ 远程环境状态和资源限制
```

如果缺少区域、时间、模拟目标或模式类型等关键输入，先追问用户。一次追问控制在 3～5 个问题以内，优先问会影响工作流边界的问题。

## 标准创建流程

创建工作流步骤时按以下顺序处理：

1. 解析用户需求，形成 `simulation_type`、`target_area`、`target_time`、`objective` 和推荐 workflow。用户给出中心经纬度或明确目标 domain 时，同时创建结构化 `domain_requirement`，不能只保留自然语言描述。
2. 判断关键输入是否缺失。缺失时先追问；不阻塞但待确认的信息写入 metadata。
3. 检查是否已有当前 `SimulationCase`。当前任务与其一致时复用，否则建议创建新 `SimulationCase`。
4. 根据推荐 workflow 创建有序 `WorkflowStep` 列表。
5. 把 `SimulationCase.metadata.hard_constraints`、`success_criteria` 和 `forbidden_downgrades` 复制或摘要到相关 `WorkflowStep.metadata`，防止后续阶段遗忘。
6. 将当前 `RuntimeContext.workflow_step_id` 指向第一个未完成步骤，通常是 `simulation-planning` 的下一步。
7. 规划完成后，可将 `simulation-planning` 对应步骤标记为 `completed`，并记录规划摘要、缺失信息和下一步。
8. 进入 [WorkflowStep 交接](stage-handoff.md)，向用户说明 `project_id`、`conversation_id`、`simulation_case_id`、当前或下一 `workflow_step_id`。

创建步骤时使用 `create_workflow_steps` 一次提交完整的有序步骤数组。默认使用顺序依赖；当前不为同批次新步骤手写并行依赖。`project_id`、`conversation_id` 和当前 `simulation_case_id` 由 Runtime 注入，具体字段约定见 [`steps_json` 输入契约](#steps_json-输入契约)。

## Workflow 模板

常用模板：

- `wrf`：标准 WRF 流程。
- `palm`：标准 PALM 流程。
- `wrf_to_palm`：WRF 输出驱动 PALM 的耦合流程。
- `data_preparation`：单独准备数据。
- `wrf_diagnosis`：WRF 诊断修复。
- `palm_diagnosis`：PALM 诊断修复。
- `visualization`：结果可视化和报告。
- `optimization`：针对已有 WRF／PALM 结果执行场景审阅、补充验证和迭代优化。

根据 [需求解析](requirement-analysis.md) 中的推荐结果选择模板。

## 什么时候自定义 WorkflowStep

默认优先使用标准模板。只有在以下情况自定义步骤：

- 用户明确要求跳过某些步骤。
- 用户已有数据或已有 artifact，可以从中间步骤开始。
- 这是诊断、复盘、可视化等非标准流程。
- WRF-PALM 耦合需要额外说明 WRF 输出与 PALM 驱动之间的依赖。

自定义步骤仍必须遵守 [`steps_json` 输入契约](#steps_json-输入契约)。每项至少包含：

```json
{
  "title": "data-preparation",
  "description": "准备 WRF 输入数据",
  "skill_refs": ["data-preparation"],
  "lifecycle_status": "pending"
}
```

## 状态更新

常用 `WorkflowStep.lifecycle_status`：

- `pending`：未开始。
- `running`：正在进行。
- `completed`：已完成。
- `failed`：失败。
- `blocked`：等待用户输入、数据或环境条件。
- `skipped`：按用户要求或流程判断跳过。

在 planning 阶段通常只应完成 `simulation-planning` 步骤，并让下一步保持 `pending`。不要把尚未执行的数据准备、配置生成、软件运行或验证步骤标记为 `completed`。

## 不要做的事

- 不要使用旧案例、旧计划或旧计划步骤工具。
- 不要在 `WorkflowStep` 中写具体 shell 命令。
- 不要把每一个工具调用都拆成一个 `WorkflowStep`。
- 不要承诺后续 Skill 已自动加载。
- 不要在缺少关键输入时把执行类步骤标记为 `completed`。
- 不要创建会违背用户硬约束的步骤。例如用户要求雷达融合时，不要创建“普通 WRF 执行”作为替代，除非用户确认降级。

## 下一步

`WorkflowStep` 规划完成后，进入 [WorkflowStep 交接](stage-handoff.md)，明确下一步需要的信息、推荐 Skill 和当前动态加载边界。
