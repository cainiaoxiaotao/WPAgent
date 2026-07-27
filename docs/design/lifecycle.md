# 生命周期模型

生命周期模型用于把一次自然语言模拟任务拆成可追踪对象。它让 WPAgent 能回答：任务属于哪个项目、哪条对话、哪个模拟案例，当前阶段是什么，配置是哪一版，软件是否运行，结果和报告保存在哪里。

![Lifecycle Model](../assets/images/lifecycle-model.svg)

## 设计目标

- 支持长流程模拟任务恢复。
- 区分聊天、业务案例、软件运行、配置版本和产物。
- 让前端、Runtime、Skill 和 Tool 读取同一套状态。
- 避免旧式 `job/session/plan` 混用导致日志和结果不可追踪。
- 支持同一对话下多个 SimulationCase。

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

## 核心对象

| 对象 | 作用 | 不负责什么 |
|---|---|---|
| `Project` | 项目级工作空间。 | 不直接保存模拟状态。 |
| `Conversation` | 对话线程和当前案例指针。 | 不等于一次模拟任务。 |
| `SimulationCase` | 一次明确数值模拟业务任务。 | 不保存每个工具调用细节。 |
| `WorkflowStep` | 案例内的业务阶段。 | 不等于单个 Tool 或软件进程。 |
| `SoftwareRun` | 一次 WRF、PALM、PALMPY、WRF4PALM 等软件运行。 | 不表示整个案例完成。 |
| `ConfigVersion` | 一版配置快照。 | 不覆盖旧配置。 |
| `Artifact` | 长期产物和证据。 | 不代表远程临时目录。 |
| `AgentRun` | 一次用户消息触发的后台运行。 | 不等于科学软件运行。 |
| `Trace` | AgentRun 内部事件。 | 不替代可读日志。 |
| `DownloadRun` | 一次下载任务。 | 不代表下载内容一定已登记为 Artifact。 |
| `ExternalRef` | 跨案例或外部对象引用。 | 不复制外部对象身份。 |

## 状态责任

代码负责确定性事实：

- 生成 ID。
- 保存 JSON。
- 校验引用。
- 记录时间。
- 保存 Artifact。
- 同步保守状态。

LLM 负责语义判断：

- 用户目标是否已满足。
- 阻塞是否可恢复。
- 某阶段是否真正完成。
- 是否允许跳过或继续。
- 是否需要进入优化或经验沉淀。

## 状态关系

`SimulationCase.lifecycle_status` 描述整个案例：

```text
planning → ready → running → completed
                    ↓
                 blocked → running
                    ↓
                  failed

cancelled 可由用户明确触发。
```

`WorkflowStep.lifecycle_status` 描述单个阶段：

```text
pending → running → completed
             ↓
          blocked → running
             ↓
           failed

pending → skipped
```

遇到错误时，优先把当前步骤设为 `blocked` 并加载 `recovery-management`。只有确认不可恢复后，才设为 `failed`。

## 与 Runtime 的关系

Runtime 在每轮用户消息中创建或恢复 `RuntimeContext`，记录当前：

- `project_id`
- `conversation_id`
- `agent_run_id`
- `simulation_case_id`
- `workflow_step_id`

Runtime 不应把所有状态判断写死。它只负责将 Skill 和 Tool 的结果写回生命周期，并在必要时同步当前上下文。

## 与 Skill 和 Tool 的关系

- Skill 说明阶段完成、阻塞和交接规则。
- Tool 执行具体动作，并保存确定性事实。
- `simulation_control` 工具维护 SimulationCase 和 WorkflowStep。
- `execution`、`wrf`、`palm`、`data` 等工具生成 Artifact、SoftwareRun 或 DownloadRun。
- `experience-and-evolution` 在生命周期关键节点判断是否沉淀经验。

## 边界和限制

- 所有 WorkflowStep 完成不自动等于 SimulationCase 完成。
- SoftwareRun 成功不自动等于 WorkflowStep 完成。
- 远程目录存在或消失不决定本地 Artifact 是否有效。
- 日志是排错依据，但长期交付应以 Artifact 为准。

## 后续演化

后续可以把更多状态转换做成确定性校验，例如：

- Artifact 缺失时阻止步骤完成。
- ConfigVersion 未激活时阻止 SoftwareRun 启动。
- 输出验证未通过时阻止 SimulationCase 自动闭环。
