# WPAgent 生命周期说明

WPAgent 不只保存一段聊天，而是把一次数值模拟任务拆成多个可追踪对象。这样可以知道任务属于哪个项目、哪条对话、哪个模拟案例，当前推进到哪个阶段，远程软件是否运行，配置和结果文件保存在哪里。

## 层级关系

```text
Project
└── Conversation
    ├── Message
    ├── AgentRun
    │   └── Trace
    └── SimulationCase
        ├── WorkflowStep
        ├── ConfigVersion
        ├── Artifact
        ├── SoftwareRun
        ├── DownloadRun
        └── ExternalRef
```

简短理解：

```text
Project：一个项目工作空间
Conversation：一次连续对话
SimulationCase：一次明确的数值模拟任务
WorkflowStep：模拟任务中的一个阶段
ConfigVersion：配置文件版本
Artifact：数据、配置、日志、结果等产物登记
SoftwareRun：WRF、PALM、WRF4PALM 等软件的一次运行
AgentRun：用户一次消息触发的 Agent 后台运行
Trace：AgentRun 的事件轨迹
DownloadRun：一次数据下载任务
ExternalRef：外部系统对象引用
Message：对话消息
```

## Project

Project 是最高层工作空间。一个 Project 可以包含多个 Conversation，适合表示一个研究项目、一个城市案例集合或一个长期模拟任务集合。

```js
{
  "schema_version": 1,                 // 数据结构版本
  "project_id": "proj_...",            // Project ID
  "name": "Chengdu WRF Study",         // 项目名称
  "description": "...",                // 项目说明
  "active_conversation_id": "conv_...",// 当前活跃 Conversation
  "metadata": {},                      // 扩展信息
  "created_at": "...",                 // 创建时间
  "updated_at": "..."                  // 更新时间
}
```

## Conversation

Conversation 是 Project 下的一条对话线程。一次闲聊只会记录 Message，不一定创建 SimulationCase；只有用户提出明确模拟任务时，才会进入 SimulationCase 生命周期。

```js
{
  "schema_version": 1,                     // 数据结构版本
  "conversation_id": "conv_...",           // Conversation ID
  "project_id": "proj_...",                // 所属 Project
  "title": "成都 WRF 模拟",                // 对话标题
  "summary": "...",                        // 历史摘要，用于长上下文压缩
  "active_simulation_case_id": "sim_...",  // 当前活跃 SimulationCase
  "metadata": {},                          // 扩展信息
  "created_at": "...",                     // 创建时间
  "updated_at": "..."                      // 更新时间
}
```

## Message

Message 是 Conversation 下的一条用户或 assistant 消息。它用于保存可恢复的对话历史；工具调用细节主要看 Trace 和 readable.log。

```js
{
  "content": "请帮我运行 WRF",     // 消息正文，放在最前方便查看
  "schema_version": 1,             // 数据结构版本
  "message_id": "msg_...",         // Message ID
  "project_id": "proj_...",        // 所属 Project
  "conversation_id": "conv_...",   // 所属 Conversation
  "role": "user",                  // user / assistant / system
  "agent_run_id": "arun_...",      // 触发或生成该消息的 AgentRun
  "metadata": {},                  // 扩展信息
  "created_at": "...",             // 创建时间
  "updated_at": "..."              // 更新时间
}
```

## SimulationCase

SimulationCase 是一次明确的数值模拟业务任务，例如“成都 WRF 4 层嵌套模拟”或“成都中心区 PALM LES”。一个 Conversation 可以包含多个 SimulationCase。

```js
{
  "schema_version": 1,                     // 数据结构版本
  "simulation_case_id": "sim_...",         // SimulationCase ID
  "project_id": "proj_...",                // 所属 Project
  "conversation_id": "conv_...",           // 所属 Conversation
  "title": "成都 WRF 4层嵌套模拟",        // 案例标题
  "objective": "风场分析",                 // 模拟目标
  "lifecycle_status": "planning",          // planning / ready / running / blocked / failed / completed / cancelled
  "active_workflow_step_id": "step_...",   // 当前活跃 WorkflowStep
  "metadata": {},                          // 扩展信息
  "created_at": "...",                     // 创建时间
  "updated_at": "..."                      // 更新时间
}
```

### SimulationCase 状态

`SimulationCase.lifecycle_status` 表示整个数值模拟案例的总状态。它只描述案例整体是否还在规划、是否可执行、是否正在执行、是否被阻塞、是否失败或是否完成；具体阶段细节由 `WorkflowStep.lifecycle_status` 记录，具体 WRF/PALM 等软件运行状态由 `SoftwareRun.lifecycle_status` 记录。

| 状态 | 含义 | 修改时机 |
|---|---|---|
| `planning` | 案例正在规划中，用户需求、硬约束、成功标准或 workflow 还没有完全确定。 | 创建 `SimulationCase` 时默认设置。 |
| `ready` | 案例已经有明确目标和 workflow，具备开始执行第一个 `WorkflowStep` 的条件。 | `WorkflowStep` 创建完成，并且案例未被阻塞时设置。 |
| `running` | 案例正在推进中，至少一个 `WorkflowStep` 或相关执行流程处于运行状态。 | 任一关键 `WorkflowStep` 进入 `running` 时同步设置。 |
| `blocked` | 案例暂时无法继续，需要用户补充信息、确认降级、修复外部条件或补齐数据。 | `WorkflowStep` 失败、数据缺失、远程权限/连接问题、配置冲突或用户硬约束无法继续满足但仍可能恢复时设置。 |
| `failed` | 案例已失败，当前没有自动恢复路径，或同类错误多次重试后仍不可恢复。 | `recovery-management` 判断不可恢复、达到重试上限，或用户确认放弃修复时设置。 |
| `completed` | 用户原始目标已经满足，关键输出、验证结果和必要产物已经生成。 | 最终验证通过，且输出满足用户要求的时间、范围、分辨率、变量、FDDA 等硬约束后设置。 |
| `cancelled` | 用户主动取消该模拟案例，不再继续推进。 | 用户明确取消或中断后选择放弃该 `SimulationCase` 时设置。 |

状态更新应尽量保守。代码层只做确定性同步，例如创建时设为 `planning`、workflow 创建后设为 `ready`、步骤运行时设为 `running`、步骤失败时先设为 `blocked`。复杂失败原因、是否可恢复、是否需要重试或是否应彻底失败，由 `recovery-management` 判断后再更新。

## WorkflowStep

WorkflowStep 是 SimulationCase 内的业务阶段。它不必和 Skill 绝对一一对应，但通常接近 Skill 阶段，例如 data-preparation、wrf-namelist-generation、wrf-execution。

```js
{
  "schema_version": 1,                    // 数据结构版本
  "workflow_step_id": "step_...",         // WorkflowStep ID
  "project_id": "proj_...",               // 所属 Project
  "conversation_id": "conv_...",          // 所属 Conversation
  "simulation_case_id": "sim_...",        // 所属 SimulationCase
  "order_index": 1,                       // 步骤顺序
  "title": "data-preparation",            // 步骤标题
  "description": "准备 ERA5 和雷达数据",  // 步骤说明
  "skill_refs": ["data-preparation"],     // 相关 Skill
  "lifecycle_status": "pending",          // pending / running / completed / failed 等
  "status_reason": "",                    // 状态原因
  "depends_on_step_ids": [],              // 依赖的前置步骤
  "input_artifact_ids": [],               // 输入 Artifact
  "output_artifact_ids": [],              // 输出 Artifact
  "metadata": {},                         // 扩展信息
  "created_at": "...",                    // 创建时间
  "updated_at": "...",                    // 更新时间
  "started_at": null,                     // 开始时间
  "completed_at": null                    // 完成时间
}
```

### WorkflowStep 状态

`WorkflowStep.lifecycle_status` 只表示一个业务阶段的推进状态。它不表示某个 Tool 是否调用成功，不表示 Skill 是否已经加载，也不表示 WRF、PALM 等科学软件的一次具体运行状态。

| 状态 | 含义 | 何时设置 |
|---|---|---|
| `pending` | 步骤已规划，但尚未开始实际推进。 | 创建 WorkflowStep 时默认设置。 |
| `running` | 正在实际推进该阶段。 | 对应 Skill 开始执行该步骤的实际工作时设置。 |
| `blocked` | 当前步骤暂时无法继续，但仍可能恢复。 | 缺用户信息、缺数据、等待外部任务、远程环境异常、工具错误后需要恢复判断等情况。 |
| `completed` | 当前步骤已经满足它自己的完成条件。 | 对应 Skill 已检查该阶段的输入、输出和约束，并确认可以交接到下一阶段时设置。 |
| `failed` | 当前步骤已经确认无法恢复。 | `recovery-management` 判断重试无效、没有可行恢复路径，或用户明确放弃时设置。 |
| `skipped` | 当前步骤无需执行。 | 用户明确要求跳过，或已有可信产物使该步骤可以不执行时设置。 |

允许的主路径如下：

```text
pending → running → completed
             ↓
          blocked → running
             ↓
           failed

pending → skipped
```

`blocked` 表示“暂时停止并等待处理”，不是失败的同义词。遇到错误时，优先进入 `blocked` 并加载 `recovery-management`；只有恢复判断确认不可恢复，才进入 `failed`。

### 状态判断与更新责任

数值模拟中的实际情况无法由代码穷举，例如数据覆盖不足、FDDA 观测异常、远程队列等待、namelist 校验冲突或用户临时修改目标。因此状态判断采用“Skill 判断，代码保存和校验”的方式：

- 对应执行 Skill 根据本阶段的完成条件、阻塞条件和用户约束，判断当前 WorkflowStep 应保持、推进或切换到哪个状态。
- LLM 通过 `update_workflow_step_status` 提交目标状态和 `status_reason`，不要无原因地修改状态。
- 代码负责拒绝非法状态、记录 `started_at` / `completed_at`、保存状态原因，并保守同步 SimulationCase 的总体状态。
- 每个执行 Skill 应在自己的“状态更新”部分说明该阶段何时 `running`、`blocked` 和 `completed`；这些具体规则不放入系统提示词。
- `recovery-management` 负责判断 `blocked` 的步骤能否恢复为 `running`，或是否应转为 `failed`。

以下事件本身**不直接等于** WorkflowStep 完成：

- 加载 Skill：只表示获得提示词和 Tool 能力。
- 单个 Tool 调用成功：只表示该次操作成功。
- SoftwareRun 成功：只表示一次 WPS、WRF、PALM 等软件运行结束。

例如，提交 WRF 作业成功后，“WRF 执行与监控”步骤通常仍为 `running`；只有运行结束、关键日志和输出符合该步骤要求后，才可 `completed`。同样，所有 WorkflowStep 完成也不自动等于 SimulationCase 完成，最终案例必须经过结果验证并满足用户原始需求。

## ConfigVersion

ConfigVersion 记录一次配置版本快照，例如 namelist.wps、namelist.input、PALM PARIN、palm.config。它回答“这次运行用的是哪个配置，是否校验过，后来是否修改过”。

```js
{
  "schema_version": 1,                     // 数据结构版本
  "config_version_id": "cfg_...",          // ConfigVersion ID
  "project_id": "proj_...",                // 所属 Project
  "conversation_id": "conv_...",           // 所属 Conversation
  "simulation_case_id": "sim_...",         // 所属 SimulationCase
  "workflow_step_id": "step_...",          // 产生该配置的 WorkflowStep
  "config_type": "wrf_namelist",           // wps_namelist / wrf_namelist / palmpy_config / wrf4palm_config / palm_namelist
  "name": "WRF namelist v1",               // 配置版本名称
  "description": "...",                    // 配置说明
  "parent_config_version_id": null,         // 同类型父版本；配置修改时创建子版本，不覆盖父版本
  "lifecycle_status": "draft",             // draft / validating / validated / active / rejected / superseded
  "config_artifact_ids": ["art_..."],      // 配置文件 Artifact
  "validation_artifact_ids": ["art_..."],  // 校验报告 Artifact
  "metadata": {},                          // 参数来源、修改记录等
  "created_at": "...",                     // 创建时间
  "updated_at": "..."                      // 更新时间
}
```

ConfigVersion 是不可变快照：配置文件内容、`config_type`、父版本、配置 Artifact 和 metadata 创建后不能改写。校验报告只能追加到 `validation_artifact_ids`。状态主路径为 `draft → validating → validated → active → superseded`；校验失败为 `rejected`，重新校验可从 `rejected` 回到 `validating`。同一 SimulationCase 的同一 `config_type` 最多一个 `active` 版本。

每个 ConfigVersion 的真实配置文件独立保存在 `artifacts/configs/{config_version_id}/`。创建子版本时必须生成新目录和新 Artifact，不得覆盖父版本文件。SimulationCase 根目录不再作为 `namelist.wps`、`namelist.input`、PALMPY、WRF4PALM 或 PALM 配置的默认保存位置。系统也不额外维护一份可能与版本文件不同步的“最终配置”；状态为 `active` 的 ConfigVersion 所关联的 Artifact 文件就是当前正式配置。

## Artifact

Artifact 是产物登记，可以表示一个文件、多个文件或一个目录。ERA5 数据、雷达 OBS、namelist 文件组、wrfout、rsl 日志、图片和报告都可以登记为 Artifact。

```js
{
  "schema_version": 1,                  // 数据结构版本
  "artifact_id": "art_...",             // Artifact ID
  "project_id": "proj_...",             // 所属 Project
  "conversation_id": "conv_...",        // 所属 Conversation
  "simulation_case_id": "sim_...",      // 所属 SimulationCase
  "workflow_step_id": "step_...",       // 产生该产物的 WorkflowStep
  "name": "namelist files",             // 产物名称
  "description": "...",                 // 产物说明
  "artifact_type": "config",            // config / data / log / output / report 等
  "locations": [                        // 文件或目录位置，可有多个
    {"kind": "local_file", "path": "..."},
    {"kind": "remote_directory", "path": "..."}
  ],
  "lifecycle_status": "registered",     // registered / available / verified / missing / archived
  "source": {                           // 生产来源和上游 Artifact
    "tool": "publish_artifact",
    "input_artifact_ids": ["art_..."]
  },
  "metadata": {                         // 内容指纹和类型专属信息
    "content_fingerprint": "...",
    "manifest_file_count": 1,
    "manifest_size_bytes": 12345,
    "manifest": []
  },
  "created_at": "...",                  // 创建时间
  "updated_at": "..."                   // 更新时间
}
```

`locations.kind` 只允许 `local_file`、`local_directory`、`remote_file`、`remote_directory` 和 `url`。文件与目录必须明确区分。本地位置由 `verify_artifact` 检查存在性、文件清单和内容指纹；远程位置和 URL 只登记，不在本地验证。

Artifact 创建后会自动追加到对应 `WorkflowStep.output_artifact_ids`。`registered` 表示只登记了引用，`available` 表示 Tool 已确认产物存在，`verified` 表示本地位置、文件清单和发布指纹一致，`missing` 表示文件缺失或发布后被覆盖，`archived` 表示不再参与当前工作流。Artifact 进入 `archived` 后不再恢复；文件重新生成、重新绘图、重新验证或修改报告时都创建新 Artifact。

通用 Python 代码先在当前案例的 `work/{agent_run_id}/` 生成临时文件，再使用 `publish_artifact` 发布到 `artifacts/{artifact_type}/{artifact_id}/`。前端通过包含 `artifact_id` 的内容 API 访问，不直接暴露 `data/`，也不使用可被覆盖的全局媒体 URL。

## SoftwareRun

SoftwareRun 是一次具体科学软件运行。一条 SimulationCase 可以有多个 SoftwareRun，例如 WPS、WRF、PALM 或多次失败重试。

```js
{
  "schema_version": 1,                 // 数据结构版本
  "software_run_id": "swrun_...",      // SoftwareRun ID
  "project_id": "proj_...",            // 所属 Project
  "conversation_id": "conv_...",       // 所属 Conversation
  "simulation_case_id": "sim_...",     // 所属 SimulationCase
  "workflow_step_id": "step_...",      // 所属 WorkflowStep
  "software_name": "WRF",              // WRF / WPS / PALM / PALMPY / WRF4PALM 等
  "description": "...",                // 运行说明
  "lifecycle_status": "pending",       // pending / running / completed / failed / cancelled
  "config_version_ids": ["cfg_..."],   // 使用的配置版本
  "input_artifact_ids": ["art_..."],   // 输入产物
  "output_artifact_ids": ["art_..."],  // 输出产物
  "log_artifact_ids": ["art_..."],     // 日志产物
  "external_ref_ids": ["eref_..."],    // 外部系统引用，如 Slurm job id
  "metadata": {},                      // 扩展信息
  "created_at": "...",                 // 创建时间
  "updated_at": "...",                 // 更新时间
  "started_at": null,                  // 开始时间
  "completed_at": null                 // 完成时间
}
```

SoftwareRun 的主状态路径为 `pending → running → completed/failed/cancelled`，终态不能回退；重试必须创建新的 SoftwareRun。执行 Tool 在启动前强制绑定所需的 active ConfigVersion，并把真实配置文件、数据和 driver 写入 `input_artifact_ids`；远程运行目录或调度任务写入 `external_ref_ids`；日志和输出分别写入 `log_artifact_ids`、`output_artifact_ids`。这些关联由 Tool 根据真实结果维护，LLM 不编造 ID。

输出验证 Tool 每次都会保存一份独立 validation Artifact，并同时关联被验证的 SoftwareRun 和当前验证 WorkflowStep。验证失败的报告也必须保留，作为 `recovery-management` 的诊断证据。WRF4PALM 选择输入时按 `wrf_software_run_id` 查找 `wrf_output` Artifact，不再扫描或猜测 trial 目录。

## AgentRun 与 Trace

AgentRun 是一次用户消息、恢复、重试或调度触发的 Agent 后台运行。Trace 是这次 AgentRun 内部发生的事件轨迹。AgentRun 是智能体在工作，SoftwareRun 是 WRF/PALM 等科学软件在运行，二者不要混淆。

```js
{
  "schema_version": 1,                 // 数据结构版本
  "agent_run_id": "arun_...",          // AgentRun ID
  "project_id": "proj_...",            // 所属 Project
  "conversation_id": "conv_...",       // 所属 Conversation
  "simulation_case_id": "sim_...",     // 当前关联 SimulationCase
  "workflow_step_id": "step_...",      // 当前关联 WorkflowStep
  "lifecycle_status": "running",       // queued / running / cancelling / completed / failed / cancelled / orphaned
  "trigger_type": "user_message",      // user_message / cli_message / retry / resume 等
  "trace_id": "trace_...",             // 对应 Trace
  "result_summary": "...",             // 运行结果摘要
  "error": null,                       // 错误信息
  "metadata": {},                      // 扩展信息
  "created_at": "...",                 // 创建时间
  "updated_at": "...",                 // 更新时间
  "started_at": "...",                 // 开始时间
  "completed_at": null                 // 完成时间
}
```

AgentRun 由 Runtime 和后台线程维护：`queued → running → completed/failed`，用户取消时经过 `cancelling → cancelled`，后端重启导致线程丢失时进入 `orphaned`。AgentRun 状态不由 LLM 修改。TraceEvent 保存 AgentRun 内部发生的 LLM、Tool、Skill、上下文和状态事件，但不替代 WorkflowStep 或 SoftwareRun 的业务状态。

```js
{
  "schema_version": 1,              // 数据结构版本
  "trace_id": "trace_...",          // Trace ID
  "project_id": "proj_...",         // 所属 Project
  "conversation_id": "conv_...",    // 所属 Conversation
  "agent_run_id": "arun_...",       // 所属 AgentRun
  "simulation_case_id": "sim_...",  // 关联 SimulationCase
  "workflow_step_id": "step_...",   // 关联 WorkflowStep
  "metadata": {},                   // 扩展信息
  "created_at": "...",              // 创建时间
  "updated_at": "..."               // 更新时间
}
```

TraceEvent 写在 `events.jsonl` 中：

```js
{
  "event_id": "event_...",       // TraceEvent ID
  "sequence": 1,                 // 事件序号
  "timestamp": "...",            // 事件时间
  "event_type": "tool_start",    // 事件类型
  "source": "runtime",           // 事件来源
  "payload": {}                  // 事件内容
}
```

## RuntimeContext

RuntimeContext 是 Agent 当前运行所需的上下文快照，不是生命周期事实来源。真正的状态仍由 Project、Conversation、SimulationCase、WorkflowStep 等模型分别维护。

```js
{
  "schema_version": 1,                  // 数据结构版本
  "project_id": "proj_...",             // 当前 Project
  "conversation_id": "conv_...",        // 当前 Conversation
  "simulation_case_id": "sim_...",      // 当前 SimulationCase
  "workflow_step_id": "step_...",       // 当前 WorkflowStep
  "active_skill_names": ["..."],        // 已激活 Skill
  "active_tool_groups": ["..."],        // 已激活 Tool Group
  "metadata": {},                       // 扩展信息
  "created_at": "...",                  // 创建时间
  "updated_at": "..."                   // 更新时间
}
```

RuntimeContext 只保存当前指针。Tool 返回新的 `simulation_case_id` 或 `workflow_step_id` 后，Runtime 自动更新该快照；Skill 动态加载后，Runtime 自动更新 `active_skill_names` 和 `active_tool_groups`。

## DownloadRun 与 ExternalRef

DownloadRun 记录一次数据下载任务，例如 ERA5 下载。ExternalRef 记录外部系统对象，例如下载服务任务 ID、Slurm 作业 ID、远程路径或第三方 API 对象。

```js
{
  "schema_version": 1,                 // 数据结构版本
  "download_run_id": "drun_...",       // DownloadRun ID
  "project_id": "proj_...",            // 所属 Project
  "conversation_id": "conv_...",       // 所属 Conversation
  "simulation_case_id": "sim_...",     // 所属 SimulationCase
  "workflow_step_id": "step_...",      // 关联 WorkflowStep
  "source_type": "ERA5",               // 数据源类型
  "source": {},                        // 数据源参数
  "description": "...",                // 下载说明
  "lifecycle_status": "pending",       // pending / running / completed / failed
  "output_artifact_ids": ["art_..."],  // 下载得到的产物
  "external_ref_ids": ["eref_..."],    // 外部下载任务引用
  "metadata": {},                      // 扩展信息
  "created_at": "...",                 // 创建时间
  "updated_at": "...",                 // 更新时间
  "started_at": null,                  // 开始时间
  "completed_at": null                 // 完成时间
}
```

DownloadRun 的主状态路径为 `pending → running → completed/failed`。提交下载时自动创建 ExternalRef 保存底层服务任务 ID；下载服务报告完成后，系统先确认输出目录包含真实文件并登记 Artifact，再进入 `completed`。没有可登记产物时进入 `failed`。Artifact ID 自动回填到 `output_artifact_ids` 和对应 WorkflowStep，重复查询进度不会重复创建 Artifact。

```js
{
  "schema_version": 1,              // 数据结构版本
  "external_ref_id": "eref_...",    // ExternalRef ID
  "project_id": "proj_...",         // 所属 Project
  "conversation_id": "conv_...",    // 所属 Conversation
  "simulation_case_id": "sim_...",  // 所属 SimulationCase
  "ref_type": "slurm_job",          // 引用类型
  "provider": "slurm",              // 外部系统或服务名
  "external_id": "123456",          // 外部对象 ID
  "uri": "...",                     // 外部对象路径或链接
  "description": "...",             // 说明
  "metadata": {},                   // 扩展信息
  "created_at": "...",              // 创建时间
  "updated_at": "..."               // 更新时间
}
```

ExternalRef 必须提供 `ref_type`、`provider`，并至少提供 `external_id` 或 `uri`。它只负责重新定位外部对象，不维护自己的生命周期状态；下载或软件运行状态分别查看 DownloadRun、SoftwareRun 和 Trace。

## 完整流程示例

```text
用户：帮我做成都 WRF 模拟
→ 创建或使用当前 Project
→ 创建或使用当前 Conversation
→ 记录 Message
→ 创建 AgentRun 和 Trace
→ 创建 SimulationCase
→ 创建 WorkflowStep：simulation-planning
→ 创建 WorkflowStep：data-preparation
→ 创建 DownloadRun，完成后自动登记 Artifact：ERA5
→ 登记 Artifact：雷达数据，并自动关联 WorkflowStep 输出
→ 创建 ConfigVersion：namelist.wps、namelist.input
→ 校验并激活两个 ConfigVersion
→ 创建 WorkflowStep：wrf-execution
→ 创建 SoftwareRun：绑定 active 配置和输入 Artifact 后执行 WRF/WPS
→ 记录远程 ExternalRef、日志 Artifact 和输出 Artifact
→ 收集结果后为同一输出 Artifact 补充本地位置
→ 验证用户要求；由 LLM 判断 WorkflowStep 和 SimulationCase 是否完成
→ Trace 和 readable.log 记录全过程
```

## 文件保存位置

```text
data/projects/{project_id}/project.json
data/projects/{project_id}/conversations/{conversation_id}/conversation.json
data/projects/{project_id}/conversations/{conversation_id}/messages.json
data/projects/{project_id}/conversations/{conversation_id}/runtime_context.json
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}.json
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/readable.log
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/trace/trace.json
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/trace/events.jsonl
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/case.json
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/workflow_steps.json
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/config_versions/{config_version_id}.json
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/artifacts/registry.json
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/artifacts/configs/{config_version_id}/
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/artifacts/config_validation/
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/artifacts/software_runs/{software_run_id}/
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/software_runs/{software_run_id}.json
```

## 如何查日志和结果

看一次 Agent 运行：

```text
project_id → conversation_id → agent_run_id → readable.log
```

看一次模拟案例：

```text
project_id → conversation_id → simulation_case_id → case.json / workflow_steps.json / artifacts / software_runs
```

看远程科学软件运行：

```text
simulation_case_id → software_runs/{software_run_id}.json → external_ref_ids / log_artifact_ids / output_artifact_ids
```

## 常见误解

```text
Project 不是一次聊天；它是更大的项目工作空间。
Conversation 不是一次模拟；它是一条对话线程。
SimulationCase 不是一次软件运行；它是一个模拟业务任务。
SoftwareRun 才是 WRF、PALM、WPS 等软件真正运行一次。
AgentRun 不是 WRF 运行；它是 Agent 响应用户消息的一次后台执行。
Trace 不是 readable.log；Trace 是结构化事件流，readable.log 更适合人查看。
Artifact 不一定是单个文件，也可以是一组文件或目录。
闲聊只记录 Message，不一定创建 SimulationCase。
```
