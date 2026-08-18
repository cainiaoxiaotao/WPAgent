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

以上 JSON 只说明步骤结构。示例中的 Skill、文字和顺序需要按当前任务调整；
任何示例数值、历史案例参数或旧案例完成条件都不能复制到当前计划。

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
□ 模拟起止时间和时区
□ 目标水平分辨率，或用户明确说明且足以形成分辨率建议的研究对象及其特征尺度
□ 模拟目标，例如天气过程复盘、城市热环境、污染扩散或 WRF 驱动 PALM
□ 模式类型：wrf、palm、wrf_to_palm、data_preparation、visualization 或诊断类任务
□ 已有数据、已有结果、远程环境或用户指定约束
□ 用户硬约束、禁止降级项和最终成功标准
```

PALM 或 WRF→PALM 任务还应额外确认或记录：

```text
□ PALM 运行类型：PALM-only、WRF→PALM、复用已有 WRF 输出、复用已有 driver 或 smoke test
□ PALM 目标：城市街区风场、建筑影响、热环境、污染扩散、流程验证或其它
□ static driver 需求：DEM、土地利用、建筑物、树木、地表参数
□ dynamic driver 需求：是否由 WRF / WRF4PALM 提供气象边界和初始场
□ PALM 域契约草案：中心点、投影策略、dx/dy/dz、nx/ny/nz、模拟时间和输出间隔
□ 已有 WRF 输出或 WRF4PALM dynamic driver 的 Project / Conversation / SimulationCase / SoftwareRun / Artifact ID
□ 是否执行 5 分钟 smoke test；新区域、新 driver 或新配置默认纳入流程，无需用户确认
```

PALM 域契约是 planning 的产物之一，不是独立第一步。创建工作流时要把它写入相关步骤的 `description` 或 `metadata`，并交给 `palm-driver-generation` 继续具体化。不得让 PALMPY、WRF4PALM 和 PALM namelist 各自重新估计中心点、投影和网格。

以下信息不阻塞创建 `WorkflowStep`。如果缺失，应写入 `SimulationCase.metadata` 或对应步骤的 `description / metadata`，交给后续步骤自主确定和校验，不要要求用户代替 Agent 选择：

```text
□ 嵌套层数、各层网格数量和嵌套位置
□ 计算区域 simulation_domain
□ simulation_time；用户未指定 spin-up 时初始值与 target_time 相同
□ 物理方案选择及其科学依据
□ 数据源偏好，例如 ERA5、GFS、用户上传数据或已有 wrfout
□ 远程环境状态和资源限制
```

如果缺少模式类型、区域、时间与时区、目标水平分辨率或研究尺度，当前回复先追问用户并停止规划。缺少一项只问一项，同时缺少多项时一次最多问 3 个核心问题。模拟目标已经能从用户执行请求中理解时，不要机械追问；嵌套、文件路径和远程环境由 Agent 后续处理。

检查分辨率时，不得把 domain 范围、ERA5 网格、WRF dynamic driver 网格、GIS 栅格或历史配置当作用户目标水平分辨率。区域范围和分辨率是两个独立字段，缺少后者时仍必须追问。

## 标准创建流程

创建工作流步骤时按以下顺序处理：

1. 解析用户需求，形成 `simulation_type`、`target_area`、`target_time`、`objective` 和推荐 workflow。用户给出中心经纬度或明确目标 domain 时，同时创建结构化 `domain_requirement`，不能只保留自然语言描述。
   `domain_requirement` 必须直接使用顶层 `latitude` 和 `longitude` 字段，不要写成 `center`、`center.lat`、`center.lon` 或数组形式。推荐格式：

```json
{
  "target_domain": "d03",
  "mode": "center",
  "latitude": 30.659881,
  "longitude": 104.063331,
  "extent_km": 76,
  "tolerance_km": 2.0,
  "description": "目标 domain 覆盖用户指定中心和范围"
}
```
2. 判断必要信息门控是否通过。缺失时在当前回复直接追问并结束本轮；不读取其它参考、不检索知识库、不检查数据或环境，也不创建生命周期对象。不阻塞的技术参数留给门控通过后的对应阶段自主确定，并写入 metadata 记录依据。
   每个关键参数同时记录来源。历史经验和模板产生的值只能标记为 `proposed`，
   不能写成用户硬约束。
3. 门控通过后，调用 `search_knowledge` 检索当前任务最相关的 1～3 个短关键词。雷达 FDDA 任务至少检索“多站雷达”或“FDDA”；同区域重复实验还应检索区域名。命中相似成功案例后，比较中心、范围、分辨率、时间、数据源和实验变量。若属于同条件基线或配对实验，把参考 Project／Conversation／SimulationCase／ConfigVersion ID 写入 metadata；不属于时只记录为候选经验。
4. 检查是否已有当前 `SimulationCase`。当前任务与其一致时复用，否则建议创建新 `SimulationCase`。
5. 根据推荐 workflow 创建有序 `WorkflowStep` 列表。
6. 把 `SimulationCase.metadata.hard_constraints`、`success_criteria` 和 `forbidden_downgrades` 复制或摘要到相关 `WorkflowStep.metadata`，防止后续阶段遗忘。
7. 将当前 `RuntimeContext.workflow_step_id` 指向第一个未完成步骤，通常是 `simulation-planning` 的下一步。
8. 规划完成后，可将 `simulation-planning` 对应步骤标记为 `completed`，并记录规划摘要、缺失信息和下一步。
9. 进入 [WorkflowStep 交接](stage-handoff.md)，向用户说明 `project_id`、`conversation_id`、`simulation_case_id`、当前或下一 `workflow_step_id`。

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

### PALM 标准步骤建议

PALM-only 且需要真实 GIS 时，推荐步骤为：

```text
data-preparation
→ palm-driver-generation
→ palm-namelist-generation
→ palm-namelist-validation
→ palm-execution
→ palm-output-collection
→ palm-output-validation
→ visualization-and-reporting
```

WRF→PALM 或复用 WRF 输出驱动 PALM 时，推荐步骤为：

```text
data-preparation
→ palm-driver-generation
→ palm-namelist-generation
→ palm-namelist-validation
→ palm-execution
→ palm-output-collection
→ palm-output-validation
→ visualization-and-reporting
```

区别不在步骤名称，而在 `palm-driver-generation` 的 `description/metadata`：必须说明 static driver 由 PALMPY 生成，dynamic driver 由 WRF4PALM 生成或复用已有已验收 Artifact。若没有已验收的 static driver，真实 GIS 场景优先完成 PALMPY static driver，再执行 WRF4PALM dynamic driver。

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

用户只要求基于已声明有效的现有产物制定后续方案时，方案应从下一个未完成业务阶段开始。例如动态驱动和静态驱动均已有效时，直接规划“PALM 配置生成 → 配置与驱动一致性校验 → 运行与监控 → 输出收集与验证 → 报告归档”。不要为了重新证明用户已给出的前提而增加独立的数据准备、驱动复用确认或驱动生成步骤；执行阶段所需的路径与 Artifact 核验并入配置校验的前置检查，不能再单独编号为一个业务阶段。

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
- 不要在规划阶段自行定义 L1～L4 的具体含义；验证步骤只要求加载对应验证 Skill，并以该 Skill 的当前门控定义为准。
- 不要把历史案例中的站点、嵌套层数、spin-up、物理方案、路径或成功标准复制到新案例。
- 不要把嵌套层数、物理方案、垂向网格、数值时间步长、普通输出变量或 smoke test 列为用户必须确认的事项。只有必要输入缺失、硬约束变更、互斥任务歧义或降级方案才等待用户决定。
- 不要在用户可见的规划中说明 Skill、tool group、工具数量、Runtime 注入失败或测试适配器限制。内部能力不足确实阻止任务时，简要报告受影响的业务步骤和恢复办法。
- 面向用户的步骤标题只使用“数据与驱动核验”“配置生成”“配置校验”“运行与监控”“输出收集与验证”“报告归档”等业务名称，不要在标题或括号中附带 Skill 名称。Skill 名称仅写入内部 `title`、`skill_refs` 和交接记录。
- 不要把 smoke test 的运行时长写入正式模拟配置说明。正式时长必须由用户的开始和结束时刻计算，且在需求摘要、配置步骤和成功标准中保持一致。
- 面向用户的正文、注释和下一步也不得出现“加载某 Skill”“以某 Skill 定义为准”等内部表述。改写为“进入配置生成阶段”“按输出验证规则检查”等业务语言。
- 只规划任务的结尾固定表达为：“本轮停在规划阶段；收到后续执行指令后，从〈下一业务阶段〉开始。”不得写“方案确认后”“如果你认可”“请确认方案”或再次询问是否继续。

## 下一步

`WorkflowStep` 规划完成后，进入 [WorkflowStep 交接](stage-handoff.md)，明确下一步需要的信息、推荐 Skill 和当前动态加载边界。
