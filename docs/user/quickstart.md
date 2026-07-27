# 快速开始

本页用于完成第一次启动和最短运行验证。目标不是立刻跑完整科学实验，而是确认配置、LLM、SSH、日志和对话保存链路都能正常工作。

## 适用场景

- 第一次使用 WPAgent。
- 重构后想确认系统能启动。
- 准备跑正式 WRF／PALM 前，先做一次轻量检查。
- 想知道怎么恢复上一次对话。

## 前置条件

进入项目目录：

```powershell
cd D:\workspace_2026\20260518_WPAgent\code\V4
```

确认这些内容已经配置：

- `config/user_config.yaml` 存在。
- `ai` 配置能访问 LLM API。
- `server` 配置能通过 SSH 访问远程服务器。
- `wrf`、`palm`、`data` 路径根据实际环境设置。
- 本地输入数据放在 `data/sources/` 下，例如雷达数据放在 `data/sources/radar/`。

不要把真实 API Key、token 或密码写入文档、截图和公开日志。

## 第一次启动

运行：

```powershell
python main.py
```

如果启动成功，终端会显示 WPAgent 标题、远程连接状态和新建的 `project_id`、`conversation_id`。例如你会看到类似：

```text
[REMOTE] action=connect target=user@host alias=wrf-server status=success
[RUN_CONTEXT] action=created entry=cli project_id=proj_... conversation_id=conv_...
```

这表示：

- 后端入口正常。
- SSH 配置可用。
- 当前对话已创建。
- 后续日志会写到本轮 `AgentRun` 下。

## 最短测试提示词

第一次不要直接跑长任务。先输入：

```text
你好，请简单说明你当前能做哪些 WRF 和 PALM 相关工作，并告诉我如果要运行一次 WRF 模拟需要提供哪些信息。
```

成功标志：

- WPAgent 能正常回复。
- 没有 LLM API 连接错误。
- 对话可以继续输入。
- `data/projects/` 下出现新的 Project 和 Conversation。

## 轻量 WRF 测试提示词

如果你想测试 WRF 主链路，可以使用短时段任务：

```text
做成都区域的 WRF 短时测试，时间为 2026 年 5 月 22 日 12:00 到 15:00（UTC），4 层嵌套 27-9-3-1km，中心点 30.54°N / 104.31°E，使用已有 ERA5 数据。如果检测到 CDWL 雷达数据可用，请按 FDDA 流程处理。请先规划并检查数据和远程环境。
```

建议第一次只让它先规划和检查，不要一上来要求“必须跑完所有流程”。确认规划合理后，再输入：

```text
按刚才的规划继续执行 WRF 流程。
```

## 恢复会话

恢复最近会话：

```powershell
python main.py --resume
```

恢复指定会话：

```powershell
python main.py --resume --project-id proj_xxx --conversation-id conv_xxx
```

列出已有 Project 和 Conversation：

```powershell
python main.py --list
```

## 结果在哪里

对话和生命周期记录：

```text
data/projects/{project_id}/conversations/{conversation_id}/
```

本轮日志：

```text
data/projects/{project_id}/conversations/{conversation_id}/agent_runs/{agent_run_id}/readable.log
```

模拟案例：

```text
data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/
```

## 常见启动问题

### LLM API 连接失败

现象：

```text
LLM API 连接失败
```

先检查：

- `config/user_config.yaml` 中 `ai.base_url` 是否正确。
- API Key 是否有效。
- 网络是否可访问服务商。
- 账户余额或限流是否正常。

### SSH 连接失败

现象：

```text
[REMOTE] action=connect ... status=failed
```

先检查：

- `server.username`
- `server.host`
- `server.port`
- SSH key 或密码是否可用。
- 本机是否能通过普通 SSH 连接远程服务器。

### 路径找不到

用户提供相对路径时，默认相对于 `code/V4`。例如：

```text
data/sources/radar/
```

实际对应：

```text
D:\workspace_2026\20260518_WPAgent\code\V4\data\sources\radar\
```

## 下一步

启动验证通过后，继续阅读 [配置说明](configuration.md)。如果准备跑成都 WRF＋FDDA，直接阅读 [WRF 工作流](wrf-workflow.md)。
