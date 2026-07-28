# 命令行使用

命令行入口适合长流程调试、观察日志和恢复对话。正式实验初期建议优先用命令行，因为它能直接显示 LLM、Tool、Lifecycle、Remote 和 SoftwareRun 日志。

## 基本命令

进入项目：

```powershell
cd D:\workspace_2026\20260518_WPAgent\code\V4
```

启动新对话：

```powershell
python main.py
```

查看帮助：

```powershell
python main.py --help
```

查看版本：

```powershell
python main.py --version
```

## 参数说明

| 参数 | 作用 | 示例 |
|---|---|---|
| `-h` / `--help` | 查看命令行帮助。 | `python main.py --help` |
| `-V` / `--version` | 查看版本。 | `python main.py --version` |
| `-l` / `--list` | 列出所有 Project 及其 Conversation。 | `python main.py --list` |
| `-r` / `--resume` | 恢复会话；不提供 ID 时恢复最近会话。 | `python main.py --resume` |
| `-pid` / `--project-id` | 指定 Project ID。 | `--project-id proj_xxx` |
| `-cid` / `--conversation-id` | 指定 Conversation ID。 | `--conversation-id conv_xxx` |

`--project-id` 和 `--conversation-id` 只能和 `--resume` 一起使用。只提供 `conversation_id` 不提供 `project_id` 是无效的，因为 Conversation 隶属于 Project。

## 新建对话

```powershell
python main.py
```

新建后，系统会创建：

- 一个 `Project`。
- 一个 `Conversation`。
- 每次用户输入会创建一个 `AgentRun`。
- 如果用户提出模拟任务，会进一步创建 `SimulationCase` 和 `WorkflowStep`。

## 列出历史对话

```powershell
python main.py --list
```

适合在忘记 ID 时使用。列表会显示 Project 和 Conversation，后续可以复制 ID 恢复。

## 恢复最近对话

```powershell
python main.py --resume
```

适合网络中断、后端重启或 LLM API 临时失败后继续工作。

恢复后常用输入：

```text
继续
```

或者更明确：

```text
继续刚才的 SimulationCase，从上一次未完成的 WorkflowStep 开始，不要重新创建新的案例。
```

## 恢复指定对话

```powershell
python main.py --resume --project-id proj_xxx --conversation-id conv_xxx
```

适合多个实验同时存在时精准恢复。恢复后建议先问：

```text
先查看当前对话中最新 SimulationCase、WorkflowStep、SoftwareRun 和 Artifact 状态，不要启动新的运行。
```

## 推荐任务写法

WRF：

```text
做成都区域的 WRF 模拟，2026 年 5 月 22 日 12:00 到 15:00（UTC），4 层嵌套 27-9-3-1km，中心点 30.54°N / 104.31°E，使用已有 ERA5 数据和 data/sources/radar/209-1/20260522/ 下的 CDWL 雷达数据。请完成规划、数据准备、配置、运行、收集、验证和报告。
```

PALM：

```text
基于当前案例已有输入，运行一个 5 分钟 PALM smoke test，确认 static driver、namelist、palmrun 和输出收集链路能打通。
```

WRF→PALM：

```text
基于当前已完成并验证的 WRF 结果，继续生成 WRF4PALM dynamic driver 和 PALMPY/PALM 所需输入，然后运行 PALM smoke test，完成输出收集和验证。
```

优化：

```text
基于当前 SimulationCase 的已验证结果，分析是否需要优化。请先提出评价合同、物理假设和 Candidate 方案，等我确认后再运行。
```

## 什么时候不要新建对话

以下情况建议恢复原 Conversation：

- 同一个 SimulationCase 还没完成。
- 你只是让 WPAgent “继续”“修复”“查看状态”。
- 你要基于已有 WRF 结果继续做 PALM。
- 你要基于已有结果做优化。

新建对话更适合：

- 完全新的研究区域。
- 完全独立的模拟目标。
- 不希望引用旧案例和旧产物。

## 日志提示

命令行看到的关键行：

```text
[RUN_CONTEXT] project_id=... conversation_id=... agent_run_id=... simulation_case_id=... workflow_step_id=...
[LIFECYCLE] entity=...
[TOOL_START] ...
[TOOL_ERROR] ...
[SOFTWARE] ...
```

如果出现错误，复制 `project_id`、`conversation_id` 和 `agent_run_id`，然后查看 [日志与排错](logs-and-troubleshooting.md)。

## 下一步

如果命令行已经能正常启动，继续阅读 [前端使用](frontend-usage.md)，用前端查看历史对话和产物会更直观。
