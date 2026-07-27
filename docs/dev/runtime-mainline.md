# Runtime 主链路

Runtime 是 WPAgent 的执行核心，主文件是 [agent/runtime.py](../../agent/runtime.py)，拆分模块位于 [agent/runtime_core/](../../agent/runtime_core/)。

![Runtime loop](../assets/images/runtime-loop.svg)

## Runtime 负责什么

| 职责 | 说明 |
| --- | --- |
| 管理消息 | 维护 system、user、assistant、tool 消息。 |
| 调用 LLM | 将 messages 和 tool schemas 送入 provider。 |
| 执行工具 | 根据 LLM 返回的 tool calls 调用真实工具。 |
| 动态能力加载 | 根据 intent、Skill 和 load_skill 更新可用能力。 |
| 生命周期上下文 | 将当前 Project、Conversation、SimulationCase、WorkflowStep 写入上下文。 |
| 上下文压缩 | 当上下文接近窗口限制时压缩历史。 |
| 输出 final response | 将最终回答返回 CLI 或前端。 |

## 运行流程

一次 `run()` 大致是：

1. 准备运行上下文。
2. 追加或确认用户消息。
3. 根据意图加载初始 Skill 和 tool group。
4. 注入生命周期上下文。
5. 检查上下文是否需要压缩。
6. 调用 LLM。
7. 如果 LLM 返回 tool calls，执行工具并追加 tool message。
8. 如果工具改变 Skill 或 Tool，下一轮更新可见能力。
9. 如果 LLM 返回最终文本，整理 final response。
10. 同步 AgentRun、WorkflowStep、SimulationCase 状态。

## runtime_core 模块

| 文件 | 作用 |
| --- | --- |
| [capability_loading.py](../../agent/runtime_core/capability_loading.py) | 根据 Skill 和 tool group 计算当前可见能力。 |
| [context_compaction.py](../../agent/runtime_core/context_compaction.py) | 压缩上下文，避免超过模型上下文窗口。 |
| [events.py](../../agent/runtime_core/events.py) | 发送 Runtime 事件。 |
| [final_responses.py](../../agent/runtime_core/final_responses.py) | 处理最终回答。 |
| [lifecycle_context.py](../../agent/runtime_core/lifecycle_context.py) | 构造和持久化生命周期上下文。 |
| [llm_calls.py](../../agent/runtime_core/llm_calls.py) | 封装 LLM 调用和输入输出日志。 |
| [messages.py](../../agent/runtime_core/messages.py) | 消息追加和孤儿 tool call 清理。 |
| [preparation.py](../../agent/runtime_core/preparation.py) | 每次输入前的意图分类和能力准备。 |
| [tool_execution.py](../../agent/runtime_core/tool_execution.py) | 工具执行、开始和结束事件。 |
| [tool_results.py](../../agent/runtime_core/tool_results.py) | 工具结果后处理。 |
| [workflow_recovery.py](../../agent/runtime_core/workflow_recovery.py) | 工具失败后的 WorkflowStep 状态处理。 |

## 修改建议

| 修改目标 | 建议 |
| --- | --- |
| 新增日志 | 优先改 `llm_calls.py`、`tool_execution.py` 或输出模块。 |
| 新增压缩策略 | 改 `context_compaction.py`，不要把逻辑塞回 `runtime.py`。 |
| 新增生命周期注入 | 改 `lifecycle_context.py`。 |
| 新增工具结果裁剪 | 改 `tool_results.py`。 |
| 新增最终回答规则 | 改 `final_responses.py`。 |
