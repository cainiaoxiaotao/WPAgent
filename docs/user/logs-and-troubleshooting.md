# 日志与排错

WPAgent 的日志用于回答三个问题：现在运行到哪一步、为什么失败、下一步应该继续还是修复。排错时不要只看最后一条回复，应同时查看 `readable.log`、生命周期状态和 Artifact。

## 日志位置

```text
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/readable.log
```

如果你只知道 Project 和 Conversation，可以在前端或目录中找到最新 `agent_run_id`。

## 常见日志标签

| 标签 | 含义 | 你该怎么看 |
|---|---|---|
| `[REMOTE]` | SSH 连接和远程目标。 | 确认是否使用了正确用户和服务器。 |
| `[RUN_CONTEXT]` | 当前生命周期上下文。 | 确认是否指向正确 SimulationCase 和 WorkflowStep。 |
| `[LIFECYCLE]` | 生命周期对象创建或状态变化。 | 查看状态是否变成 running、blocked、completed。 |
| `[LLM_CLASSIFY]` | 意图分类结果。 | 判断是否加载了正确 Skill。 |
| `[LLM_LOOP_Input]` | 主循环输入摘要。 | 查看上下文是否异常膨胀。 |
| `[LLM_LOOP_Output]` | 主循环输出摘要。 | 查看 LLM 是回复、调用工具还是空输出。 |
| `[TOOL_START]` | 工具开始执行。 | 判断当前正在做什么。 |
| `[TOOL_END]` | 工具执行完成。 | 查看耗时和结果。 |
| `[TOOL_ERROR]` | 工具执行失败。 | 排错入口。 |
| `[SOFTWARE]` | WRF、PALM 等软件运行状态。 | 看进度、运行状态和完成情况。 |
| `[DOWNLOAD]` | 下载进度。 | 看文件下载到第几个。 |
| `[CONTEXT_CHECK]` | 上下文检查。 | 判断是否触发压缩。 |

## 排错步骤

1. 记录当前 `project_id`、`conversation_id`、`agent_run_id`。
2. 打开 `readable.log`。
3. 搜索 `[TOOL_ERROR]`。
4. 如果没有工具错误，搜索 `[SOFTWARE]`。
5. 如果是连接问题，搜索 `[REMOTE]`。
6. 如果是流程走偏，搜索 `[LLM_CLASSIFY]` 和 `load_skill`。
7. 如果是结果找不到，检查 Artifact，不要先猜远程目录。

## 典型问题

### LLM API 连接失败

现象：

```text
LLM API 连接失败，已自动尝试 3 次。
```

处理：

- 检查网络。
- 检查 API 服务商状态。
- 检查余额或限流。
- 恢复后在同一会话输入“继续”。

如果只是临时连接错误，不一定需要修改代码。

### 意图分类失败

现象：

```text
KeyError: 'intent'
```

正常逻辑应是重试分类，重试失败后使用 fallback，不应导致整个对话崩溃。如果仍然崩溃，说明分类兜底逻辑需要修复。

### 找不到本地文件

先确认用户给的是文件还是目录。路径规则：

- 相对路径默认相对于 `code/V4`。
- 输入数据建议在 `data/sources/`。
- 正式结果应通过 Artifact 查找。

提示词：

```text
请先列出并检查 data/sources/radar/{station}/{date}/ 下的文件，不要猜文件名。
```

### 远程运行成功但本地没有结果

先检查：

- SoftwareRun 是否完成。
- 收集步骤是否运行。
- 下载日志是否有 `[DOWNLOAD]`。
- Artifact 是否登记。
- 远程文件名到本地文件名是否发生 `:` 到 `_` 的转换。

不要只看远程运行目录。远程目录可能已被清理。

### WRF `real.exe` 或 `wrf.exe` 失败

先让 WPAgent 加载 `recovery-management`，并检查：

- `rsl.error.*`
- `rsl.out.*`
- `namelist.input`
- `met_em` 文件数量和垂直层。
- 最近一次 ConfigVersion。

不要让它直接搜索 Agent 源码来绕过工具失败。

### PALM 失败

先检查：

- `palmrun` 是否可执行。
- `.palm.config` 或配置标识。
- PALM JOBS 目录。
- static driver 和 dynamic driver 是否存在。
- 输出频率和模拟时长。

## 如何判断该继续还是停止

继续运行：

- 只是 LLM API 临时失败。
- 等待用户确认。
- 软件仍在正常运行。
- 下载正在进行。
- WPAgent 已进入 recovery-management 并有明确修复动作。

应该暂停并修复：

- 同一错误反复出现。
- LLM 不断绕开标准工具链。
- 生命周期状态明显错乱。
- 工具代码 bug 导致无法完成。
- 产物没有登记却被声称完成。

## 给 WPAgent 的排错提示词

状态查询：

```text
请查看当前 SimulationCase 的 WorkflowStep、SoftwareRun、Artifact 和最新 AgentRun 日志，判断现在流程卡在哪。只读取状态，不要启动新的运行。
```

错误诊断：

```text
请根据最新 readable.log 中的 TOOL_ERROR、SOFTWARE 和 LIFECYCLE 日志，判断失败根因。如果属于业务流程错误，请加载 recovery-management；如果属于工具代码 bug，请明确说明需要开发者修复。
```

结果查找：

```text
请从 Artifact 记录查找当前案例的正式输出和报告，不要按远程目录或文件名猜路径。
```

## 下一步

如果你已经定位到错误属于 WRF、PALM 或下载问题，回到对应工作流文档查看失败分支。如果错误已经修复，建议进入 [经验与知识库](experience-and-knowledge.md) 做一次经验沉淀。
