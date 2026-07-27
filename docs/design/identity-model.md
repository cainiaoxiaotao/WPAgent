# 身份模型

身份模型定义 WPAgent 中各种 ID 的层级和边界。它的目标是让每个对象都有唯一身份，并能追溯来源，而不是靠目录名、显示标题或旧日志猜测。

## 设计目标

- 区分业务对象、执行对象、产物对象、接口对象和外部引用。
- 支持恢复会话和跨案例复用。
- 避免把旧案例的运行记录复制到新案例中冒充当前结果。
- 让前端、日志和 Artifact 都能定位同一个对象。

## 身份分类

| 分类 | 典型 ID | 含义 |
|---|---|---|
| 业务身份 | `project_id`、`conversation_id`、`simulation_case_id`、`workflow_step_id` | 描述用户任务和业务阶段。 |
| 执行身份 | `agent_run_id`、`software_run_id`、`download_run_id` | 描述一次 Agent、软件或下载执行。 |
| 产物身份 | `artifact_id`、`config_version_id` | 描述可追踪文件、目录或配置快照。 |
| 接口身份 | `message_id`、`trace_id` | 描述对话消息和事件轨迹。 |
| 外部身份 | `external_ref_id` | 描述跨案例或外部系统引用。 |

## 层级关系

```text
project_id
└── conversation_id
    ├── message_id
    ├── agent_run_id
    │   └── trace_id
    └── simulation_case_id
        ├── workflow_step_id
        ├── software_run_id
        ├── config_version_id
        ├── artifact_id
        ├── download_run_id
        └── external_ref_id
```

## 创建时机

| ID | 创建时机 |
|---|---|
| `project_id` | CLI 或前端创建项目时。 |
| `conversation_id` | 新建对话时。 |
| `message_id` | 保存用户或 assistant 消息时。 |
| `agent_run_id` | 一次用户消息触发 Runtime 执行时。 |
| `simulation_case_id` | 用户提出明确模拟任务并创建 SimulationCase 时。 |
| `workflow_step_id` | 规划工作流步骤时批量创建。 |
| `config_version_id` | 生成一版新配置时。 |
| `software_run_id` | 启动一次 WRF、PALM、PALMPY、WRF4PALM 等软件运行时。 |
| `download_run_id` | 开始一次下载任务时。 |
| `artifact_id` | 需要长期保存和追踪产物时。 |
| `trace_id` | 记录 AgentRun 内部事件时。 |
| `external_ref_id` | 引用其它 SimulationCase 或外部对象时。 |

## ExternalRef 的作用

`ExternalRef` 用于跨案例复用已有结果。例如当前 SimulationCase 要复用另一个案例的 Candidate 输出做离线比较，不能复制旧 `SoftwareRun` 后把 `simulation_case_id` 改成当前案例。正确方式是：

```text
current SimulationCase
└── ExternalRef
    ├── source_simulation_case_id
    ├── software_run_id
    ├── config_version_id
    └── artifact_ids
```

这样既能在当前案例中引用旧结果，又不会破坏旧结果的真实归属。

## 命名原则

- ID 由代码生成，不由 LLM 编造。
- 文件名、标题、候选名称不能替代生命周期 ID。
- 用户确认、优化决策和 Artifact 引用必须使用真实 ID。
- 不同对象 ID 不可混用，例如 `agent_run_id` 不是 `software_run_id`。

## 边界和限制

- `Conversation` 可以闲聊，不一定有 `SimulationCase`。
- 一个 `SimulationCase` 可以有多个 `SoftwareRun` 和 `ConfigVersion`。
- 一个 `AgentRun` 可以推进多个 WorkflowStep，但应有当前活跃上下文。
- 一个 Artifact 可以表示多个文件或目录，但必须有清单和来源。

## 后续演化

后续可进一步统一 ID 前缀、时间戳精度和短随机长度，并在创建时强制写入来源对象，减少人工排查成本。
