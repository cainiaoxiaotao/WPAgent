# 数据与产物

WPAgent 会把对话、模拟案例、软件运行、配置版本、产物和日志保存为可追踪记录。理解这些目录，能帮助你恢复会话、定位错误和复用结果。

![User Data Layout](../assets/images/user-data-layout.svg)

## 顶层结构

运行数据位于：

```text
data/projects/
```

典型结构：

```text
data/projects/
└── {project_id}/
    ├── project.json
    └── conversations/
        └── {conversation_id}/
            ├── conversation.json
            ├── messages.json
            ├── agent_runs/
            └── simulation_cases/
```

## Conversation

`Conversation` 保存一次对话的消息和后台运行记录。

关键文件：

```text
conversation.json
messages.json
agent_runs/
simulation_cases/
```

`messages.json` 是恢复上下文的重要依据。不要手工删除其中部分消息，否则后续“继续”可能失去上下文。

## AgentRun

一次用户输入会触发一个 `AgentRun`。日志通常在：

```text
agent_runs/{agent_run_id}/readable.log
```

排错时优先查看最新 `AgentRun` 的 `readable.log`。

## SimulationCase

一次模拟任务对应一个 `SimulationCase`。典型结构：

```text
simulation_cases/{simulation_case_id}/
├── case.json
├── workflow_steps.json
├── software_runs/
├── config_versions/
├── artifacts/
├── external_refs/
└── work/
```

不要把一个 Conversation 和一个 SimulationCase 混为一谈。一个 Conversation 可以包含多个 SimulationCase。

## ConfigVersion

`ConfigVersion` 表示一版配置。比如：

- `namelist.wps`
- `namelist.input`
- PALM 配置文件
- PALMPY 配置
- WRF4PALM 配置

配置被修改时应产生新的 ConfigVersion，而不是覆盖旧版本。这样后续优化和复盘才能知道哪一版配置对应哪一次运行。

## Artifact

Artifact 是长期保存和可追踪的产物。常见类型：

| 类型 | 示例 |
|---|---|
| 配置产物 | namelist、PALM 配置。 |
| 模型输出 | `wrfout`、PALM 输出。 |
| 验证产物 | L1／L2／L3／L4 验证报告。 |
| 可视化产物 | 图片、表格、绘图脚本。 |
| 报告产物 | Markdown 报告。 |
| 优化产物 | evaluation contract、hypothesis cards、candidate comparison bundle。 |
| 日志产物 | 软件运行日志、错误诊断包。 |

同名文件不代表同一个 Artifact。重新生成或重新绘图应产生新的 Artifact。

## work 目录

`work/{agent_run_id}/` 保存当前 AgentRun 的工作文件。这里的文件不一定是长期产物。需要保留或展示时，必须发布为 Artifact。

用户查看正式结果时，应优先查看 Artifact，而不是 `work/` 中的临时文件。

## 本地输入数据

用户提供的输入数据建议放在：

```text
data/sources/
```

常用目录：

```text
data/sources/radar/
data/sources/gis/
data/sources/wrf_input/
data/sources/building/
data/sources/terrain/
data/sources/landuse/
```

给 WPAgent 提示词时可以使用相对路径，例如：

```text
雷达 CSV 文件在 data/sources/radar/{station}/{date}/
```

## 远程目录和本地产物的关系

远程服务器用于运行 WRF、WPS、PALM、PALMPY 和 WRF4PALM。远程目录可能在成功收集后被清理。因此：

- 判断结果是否存在，应看本地 Artifact。
- 判断软件是否运行成功，应看 SoftwareRun 和日志。
- 不要因为远程运行目录被清理就认定结果丢失。

## 下一步

如果你找不到结果，先阅读 [日志与排错](logs-and-troubleshooting.md)，用 `project_id`、`conversation_id`、`simulation_case_id` 和 `agent_run_id` 定位日志。
