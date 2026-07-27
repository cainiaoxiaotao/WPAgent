# 架构总览

WPAgent 的后端可以按四层理解：

| 层级 | 代表目录 | 主要职责 |
| --- | --- | --- |
| 入口层 | [main.py](../../main.py)、[agent/api/](../../agent/api/) | 接收 CLI 或前端请求。 |
| 编排层 | [agent/services/](../../agent/services/)、[agent/records/](../../agent/records/) | 创建运行、连接消息、绑定日志、管理后台执行。 |
| Runtime 层 | [agent/runtime.py](../../agent/runtime.py)、[agent/runtime_core/](../../agent/runtime_core/) | 控制 LLM 循环、动态加载 Skill 和 Tool、执行工具、压缩上下文。 |
| 能力层 | [skills/](../../skills/)、[agent/tools/](../../agent/tools/) | 提供任务策略和确定性工具。 |

## agent 与 app 的区别

| 目录 | 定位 |
| --- | --- |
| [agent/](../../agent/) | Agent 运行时、API、工具、运行记录、LLM provider。它更接近“智能体外壳”。 |
| [app/](../../app/) | 业务模型、数据源、校验函数、服务函数和通用能力。它更接近“业务能力库”。 |

简单说：`agent/` 负责让智能体运行起来，`app/` 负责提供可复用的业务对象和确定性计算能力。

## 一次前端请求的后端路径

1. 前端调用 `/api/agent-runs`。
2. [agent/api/agent_runs.py](../../agent/api/agent_runs.py) 接收请求。
3. [agent/services/agent_run_service.py](../../agent/services/agent_run_service.py) 创建 AgentRun runner。
4. [agent/records/agent_run_records.py](../../agent/records/agent_run_records.py) 创建运行记录和 Trace。
5. [agent/runtime.py](../../agent/runtime.py) 执行 LLM 主循环。
6. Runtime 根据 Skill 暴露 Tool。
7. Tool 修改文件、远程环境或生命周期记录。
8. 运行结束后保存 assistant message，前端通过事件流看到结果。

## 一次 CLI 请求的后端路径

CLI 入口在 [main.py](../../main.py)。它现在也应进入 [agent/runtime.py](../../agent/runtime.py)，并创建 Project、Conversation 和 AgentRun 上下文。

CLI 与前端的差别主要在交互方式：

| 项目 | CLI | 前端 |
| --- | --- | --- |
| 输入方式 | 终端输入 | HTTP 请求 |
| 输出方式 | 终端日志 | SSE 事件和消息列表 |
| Project/Conversation | CLI 自动创建或恢复 | API 层创建或恢复 |
| AgentRun | 每条用户消息触发一次 | 每条用户消息触发一次 |

## 修改边界

| 需求 | 优先修改 |
| --- | --- |
| 改某个任务流程 | 对应 Skill。 |
| 改工具调用能力 | 对应 Tool group。 |
| 改运行循环 | `agent/runtime_core/`，尽量不继续加长 `runtime.py`。 |
| 改前端 API 协议 | `agent/api/` 和 `frontend/src/lib/api.ts`。 |
| 改生命周期字段 | `app/common/` 模型和对应 records。 |
