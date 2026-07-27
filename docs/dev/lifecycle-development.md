# 生命周期开发

生命周期模型位于 [app/common/](../../app/common/)，运行记录封装位于 [agent/records/](../../agent/records/)。

## 核心模型

| 模型 | 主要文件 | 作用 |
| --- | --- | --- |
| Project | [project.py](../../app/common/project.py) | 一个项目，可包含多个 Conversation。 |
| Conversation | [conversation.py](../../app/common/conversation.py) | 一条对话，可包含多个 SimulationCase。 |
| SimulationCase | [simulation_case.py](../../app/common/simulation_case.py) | 一次数值模拟目标。 |
| WorkflowStep | [workflow_step.py](../../app/common/workflow_step.py) | 模拟流程中的一个阶段。 |
| SoftwareRun | [software_run.py](../../app/common/software_run.py) | 一次 WRF、PALM、PALMPY 或 WRF4PALM 软件运行。 |
| ConfigVersion | [config_version.py](../../app/common/config_version.py) | 一版配置文件集合。 |
| Artifact | [artifact.py](../../app/common/artifact.py) | 文件、目录、图片、报告、配置等产物。 |
| AgentRun | [agent_run.py](../../app/common/agent_run.py) | 一条用户消息触发的 Agent 后台运行。 |
| Trace | [trace.py](../../app/common/trace.py) | AgentRun 过程事件。 |

## 生命周期数据保存位置

当前数据主要保存为 JSON 文件，位于：

```text
data/projects/{project_id}/
└── conversations/{conversation_id}/
    ├── conversation.json
    ├── messages.json
    ├── agent_runs/
    ├── traces/
    └── simulation_cases/
```

每个模型的 Manager 负责读写自己的 JSON，不应让 Runtime 直接拼接复杂路径。

## 状态修改边界

| 状态 | 谁可以改 |
| --- | --- |
| AgentRun 状态 | AgentRunExecutionManager 和运行收尾逻辑。 |
| WorkflowStep 状态 | LLM 可通过生命周期工具更新，Runtime 可在工具失败时兜底。 |
| SimulationCase 状态 | Runtime 可做内部同步，最终闭环应结合用户目标。 |
| SoftwareRun 状态 | 软件执行工具负责更新。 |
| ConfigVersion 状态 | 配置保存和校验工具负责更新。 |
| Artifact 状态 | 产物创建、验证、下载、发布工具负责更新。 |

## 代码自动同步与 LLM 更新

WPAgent 同时使用两种方式维护生命周期：

| 方式 | 用途 |
| --- | --- |
| 代码自动同步 | 保证 AgentRun、Trace、工具失败、运行结束等确定性状态不会丢。 |
| LLM 主动更新 | 处理 WorkflowStep、SimulationCase 等需要理解上下文和用户目标的状态。 |

原则是：确定性的状态由代码兜底，语义性的状态由 Skill 引导 LLM 更新。

## 开发注意事项

| 注意事项 | 说明 |
| --- | --- |
| 字段必须有用途 | 如果字段没有创建、读取、更新场景，就不要新增。 |
| 不兼容旧 Job/Session | 新主链路不再以旧 job/session 为中心。 |
| 不把日志当生命周期 | 日志可以解释过程，但不能替代结构化状态。 |
| Artifact 要可追踪 | 生成文件后要能知道它属于哪个 case、step、run 或 config。 |
