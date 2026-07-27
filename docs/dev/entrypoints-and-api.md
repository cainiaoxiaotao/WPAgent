# 入口与 API

本文说明 CLI、前端 API 和后台 AgentRun 是如何衔接的。

## CLI 入口

CLI 入口是 [main.py](../../main.py)。

它负责：

| 职责 | 说明 |
| --- | --- |
| 读取配置 | 加载模型、远程服务器、日志和 CLI 参数。 |
| 创建运行范围 | 创建或恢复 Project 和 Conversation。 |
| 创建 AgentRun | 每次用户输入触发一次 AgentRun。 |
| 调用 Runtime | 进入 `agent.run(user_input)`。 |
| 打印日志 | 把终端输出同步写入 readable log。 |

CLI 不应该自己实现一套和 Runtime 平行的执行逻辑。

## 前端 API 入口

前端相关 API 在 [agent/api/](../../agent/api/)。

| 文件 | 作用 |
| --- | --- |
| [agent_runs.py](../../agent/api/agent_runs.py) | 创建、查询和控制 AgentRun。 |
| [conversations.py](../../agent/api/conversations.py) | 管理 Project 下的 Conversation。 |
| [artifacts.py](../../agent/api/artifacts.py) | 查询或读取产物。 |
| [traces.py](../../agent/api/traces.py) | 查询运行轨迹。 |
| [docs.py](../../agent/api/docs.py) | 提供文档列表和文档内容。 |
| [config.py](../../agent/api/config.py) | 配置读写接口。 |

API route 应保持薄。复杂逻辑应放在 Service 或 Record 层。

## Service 层

Service 层位于 [agent/services/](../../agent/services/)。

例如 [agent_run_service.py](../../agent/services/agent_run_service.py) 负责：

| 职责 | 说明 |
| --- | --- |
| 确认 Project/Conversation | 后端入口保证运行范围存在。 |
| 构造事件回调 | Runtime 事件转给前端。 |
| 构造确认回调 | 昂贵或危险工具需要用户确认时使用。 |
| 保存用户消息 | AgentRun 开始前写入 conversation。 |
| 加载历史消息 | 将 Conversation 历史恢复为 Runtime 上下文。 |
| 保存助手消息 | AgentRun 完成或失败后都要保存可见回复。 |

## AgentRunExecutionManager

AgentRun 的后台执行管理在 [agent/records/agent_run_records.py](../../agent/records/agent_run_records.py)。

它负责：

| 职责 | 说明 |
| --- | --- |
| 创建 AgentRun | 记录一次用户消息触发的后台运行。 |
| 创建 Trace | 记录运行过程中的事件。 |
| 后台线程执行 | 避免 HTTP 请求阻塞。 |
| 取消运行 | 接收前端或 CLI 的中断请求。 |
| 事件流 | 前端可以持续读取运行事件。 |
| 终态更新 | completed、failed、cancelled、orphaned。 |

## 前端协议开发注意事项

当前新协议应围绕：

| 概念 | 说明 |
| --- | --- |
| Project | 一个项目，可包含多个 Conversation。 |
| Conversation | 一条对话，可包含多个 SimulationCase。 |
| AgentRun | 一条用户消息触发的一次后台执行。 |
| Trace | AgentRun 的事件轨迹。 |
| Artifact | 文件、目录、报告、图片、配置等产物。 |

不应重新引入旧的 `job`、`session`、`caseId`、`planId` 作为主协议。
