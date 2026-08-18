# 日志与调试

WPAgent 当前使用可读日志帮助调试 Runtime、LLM、工具和远程执行。

## 日志目标

日志不是为了保留所有内部细节，而是为了回答：

| 问题 | 日志应提供的信息 |
| --- | --- |
| LLM 看到了什么 | LLM 输入摘要、工具数量、上下文规模。 |
| LLM 输出了什么 | stop reason、是否调用工具、最终内容摘要、真实 token 消耗（usage）。 |
| 调用了什么工具 | 工具名、关键参数、耗时、错误。 |
| 生命周期怎么变了 | entity、id、action、status。 |
| 远程命令做了什么 | 用户、地址、命令摘要、返回状态。 |
| 产物是否产生 | 文件路径、大小、类型、登记状态。 |

## 常见日志类别

| 类别 | 含义 |
| --- | --- |
| `[RUN_CONTEXT]` | 当前 Project、Conversation、AgentRun、SimulationCase、WorkflowStep。 |
| `[LLM_LOOP_Input]` | LLM 主循环输入摘要。 |
| `[LLM_LOOP_Output]` | LLM 主循环输出摘要。 |
| `[LLM_COMPACT_Input]` | 上下文压缩输入摘要。 |
| `[LLM_COMPACT_Output]` | 上下文压缩输出摘要。 |
| `[TOOL_START]` | 工具开始执行。 |
| `[TOOL_END]` | 工具执行完成。 |
| `[TOOL_ERROR]` | 工具执行失败。 |
| `[LIFECYCLE]` | 生命周期对象创建或状态改变。 |
| `[REMOTE]` | SSH 连接和远程执行。 |
| `[DOWNLOAD]` | 数据下载进度。 |
| `[SOFTWARE]` | WRF、PALM 等软件运行进度。 |

## 调试步骤

遇到一次异常运行时，建议按顺序看：

1. 找到 Project ID、Conversation ID、AgentRun ID。
2. 查看 readable log。
3. 查 `[RUN_CONTEXT]`，确认生命周期范围是否正确。
4. 查最近一次 `[LLM_LOOP_Input]` 和 `[LLM_LOOP_Output]`。
5. 查失败前的 `[TOOL_START]`、`[TOOL_ERROR]`。
6. 如果是软件运行失败，先看远程日志，不直接猜 namelist。
7. 如果是验证失败，区分模拟结果问题和验证工具问题。
8. 如果是 LLM API 问题，保留进度，恢复后继续。

## 日志开发建议

| 修改目标 | 建议位置 |
| --- | --- |
| LLM 输入输出格式 | [agent/runtime_core/llm_calls.py](../../agent/runtime_core/llm_calls.py) |
| 工具开始和结束 | [agent/runtime_core/tool_execution.py](../../agent/runtime_core/tool_execution.py) |
| 终端输出样式 | [agent/output.py](../../agent/output.py) |
| AgentRun 日志绑定 | [agent/services/agent_run_service.py](../../agent/services/agent_run_service.py) |
| Trace 事件 | [agent/records/agent_run_records.py](../../agent/records/agent_run_records.py) |

## 注意事项

| 注意事项 | 说明 |
| --- | --- |
| 不在前端显示全部大文本 | 前端只需要摘要，完整内容看日志文件。 |
| 敏感信息要脱敏 | API key、token、密码不能写入日志。 |
| 工具日志要包含关键参数 | 例如 read_file 应记录 path，SSH 应记录 target。 |
| 进度应稳定 | 长任务如下载、WRF、PALM 应有周期性进度。 |
