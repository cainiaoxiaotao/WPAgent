# WPAgent 用户文档

本目录面向 WPAgent 使用者，说明如何配置、启动、运行、查看结果和处理常见问题。读者不需要了解全部代码，但需要知道如何把模拟需求说清楚、如何判断流程是否完成、以及结果和日志在哪里。

![WPAgent User Workflow](../assets/images/user-workflow.svg)

## 先看哪篇

如果你第一次使用 WPAgent，按下面顺序阅读：

1. [Release Zip Quickstart](release-zip-quickstart.md)：如果你下载的是 zip 包，先按这个文档安装和启动。
2. [快速开始](quickstart.md)：确认项目能启动，并完成一次最短对话。
3. [配置说明](configuration.md)：检查 LLM、SSH、WRF、PALM 和数据目录。
4. [命令行使用](cli-usage.md)：学习如何新建、恢复和列出对话。
5. [前端使用](frontend-usage.md)：学习如何查看对话、日志和产物。

如果你要运行真实模拟，按任务类型阅读：

1. [WRF 工作流](wrf-workflow.md)：单独运行 WRF，含 ERA5、嵌套网格、FDDA、验证和报告。
2. [PALM 工作流](palm-workflow.md)：单独运行 PALM，含 static driver、namelist、smoke test 和输出收集。
3. [WRF→PALM 工作流](wrf-to-palm-workflow.md)：把 WRF 输出转换为 PALM 输入，并推进 PALM。
4. [优化工作流](optimization-workflow.md)：基于已验证结果提出假设、运行 Candidate、比较 Baseline 和 Candidate。

如果你要查结果或排错：

1. [数据与产物](data-and-artifacts.md)：理解 Project、Conversation、SimulationCase、Artifact 的保存位置。
2. [日志与排错](logs-and-troubleshooting.md)：根据日志标签定位问题。
3. [经验与知识库](experience-and-knowledge.md)：把成功经验、失败修复和无效尝试沉淀为知识。

## 一句话理解 WPAgent

WPAgent 是一个面向 WRF、PALM 和 WRF→PALM 多尺度微气象仿真的智能体。用户用自然语言描述模拟目标，系统通过 Skill 规划流程，通过 Tool 执行文件、远程、下载、配置、运行、验证、报告和经验沉淀，并用生命周期记录追踪全过程。

## 核心对象

| 对象 | 含义 | 用户什么时候会看到 |
|---|---|---|
| `Project` | 一个项目，可以包含多个对话。 | 前端侧边栏、恢复会话、查看历史。 |
| `Conversation` | 一次连续对话，可以包含多个模拟案例。 | 继续对话、查看消息、删除对话。 |
| `SimulationCase` | 一次具体模拟任务。 | 查看某次 WRF／PALM／WRF→PALM 案例。 |
| `WorkflowStep` | 模拟案例中的阶段。 | 判断当前卡在数据准备、配置、运行、验证还是报告。 |
| `SoftwareRun` | 一次具体软件运行。 | 查看 WRF、WPS、PALM、PALMPY、WRF4PALM 是否运行完成。 |
| `ConfigVersion` | 一版配置文件。 | 比较 namelist 或 PALM 配置版本。 |
| `Artifact` | 被登记的长期产物。 | 下载结果、图表、报告、日志包、优化包。 |
| `AgentRun` | 一次用户消息触发的后台运行。 | 查本轮日志和执行结果。 |

## 常用路径

```text
项目根目录：code/V4
用户配置：config/user_config.yaml
本地输入数据：data/sources/
运行数据：data/projects/
知识库：knowledge/
Skill：skills/
日志：data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/readable.log
```

## 推荐使用习惯

- 任务描述尽量包含区域、时间、目标分辨率、数据源和交付物。
- 长流程不要只看最后回复，要同时查看日志和 Artifact。
- 如果遇到错误，优先让 WPAgent 继续诊断，不要手工改远程运行目录。
- 成功运行或修复后，建议让 WPAgent 做一次经验沉淀。
- 后续要继续同一案例时，使用原 `Project` 和 `Conversation`，不要盲目新开对话。

## 下一步

首次使用建议先完成 [快速开始](quickstart.md)，然后根据任务选择 WRF、PALM 或 WRF→PALM 工作流文档。
