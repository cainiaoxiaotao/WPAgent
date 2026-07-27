# 前端使用

前端用于查看 Project、Conversation、消息、运行日志和产物。它更适合观察长流程、回看历史和打开报告；命令行更适合调试和快速复现。

## 适用场景

- 查看历史对话。
- 观察 WRF／PALM 长时间运行。
- 查看 `AgentRun` 日志。
- 打开图表、报告和 Artifact。
- 删除不再需要的 Conversation。
- 查看知识库、文档和经验候选。

## 基本对象

![User Data Layout](../assets/images/user-data-layout.svg)

| 前端对象 | 后端对象 | 说明 |
|---|---|---|
| 项目 | `Project` | 一组相关对话。 |
| 对话 | `Conversation` | 一次连续交互。 |
| 消息 | `Message` | 用户和助手的对话记录。 |
| 运行 | `AgentRun` | 一次用户消息触发的后台执行。 |
| 模拟案例 | `SimulationCase` | 一次 WRF／PALM／WRF→PALM 任务。 |
| 产物 | `Artifact` | 输出、报告、图片、日志包等。 |

## 推荐使用流程

1. 打开前端。
2. 在侧边栏选择 Project。
3. 选择或新建 Conversation。
4. 输入任务。
5. 观察消息区和日志区。
6. 如果任务创建了 SimulationCase，查看案例状态和产物。
7. 完成后打开报告或图片 Artifact。

## 如何判断当前是否还在运行

优先看：

- 最新 `AgentRun` 是否仍在运行。
- 日志中是否持续出现 `[SOFTWARE]`、`[DOWNLOAD]`、`[TOOL_START]`。
- `WorkflowStep` 是否处于 `running` 或 `blocked`。
- 最后回复是否明确说明等待用户确认。

不要只根据“前端消息暂时没有更新”判断运行结束。长时间软件运行时，LLM 可能不会频繁回复，但日志仍会记录状态。

## 删除对话

前端删除 Conversation 后，正常情况下重启后不应再次出现。如果重启后又出现，说明后端持久化目录或前端状态没有同步删除，应检查：

```text
data/projects/{project_id}/conversations/{conversation_id}/
```

## 文档显示

前端文档只显示正式目录：

```text
docs/user/
docs/design/
docs/runbooks/
docs/dev/
```

旧文档和备份文档不作为前端入口显示。

## 常见问题

### 日志没显示出来

先刷新会话。如果仍然没有，直接打开：

```text
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/readable.log
```

### 图表打不开

正式图表应通过 Artifact 的内容 URL 打开。如果 WPAgent 只给出本地裸路径，说明产物没有正确发布，应让它使用 Artifact 重新发布。

### 状态看起来不一致

以生命周期记录和 Artifact 为准。远程目录可能被清理，不能用远程目录是否存在判断本地结果是否有效。

## 下一步

如果你要跑长任务，建议同时打开前端和命令行：命令行看实时日志，前端看历史、报告和产物。
