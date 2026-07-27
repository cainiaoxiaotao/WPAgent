# 远程环境检测

本文件用于 planning 阶段检查远程连接和基础模拟环境。它只服务于规划可行性判断，不负责提交软件运行、修改环境、删除文件或执行模拟。

## 真实工具

当前 `remote` tool group 通常暴露以下工具，具体以 Runtime 实际工具列表为准：

- `remote_connection_status(ssh_alias="")`
- `check_remote_env()`
- `ssh_execute(...)`
- `list_remote_files(...)`
- `upload_file(...)`
- `download_file(...)`
- `delete_remote_files(...)`

Planning 阶段优先使用 `remote_connection_status` 和 `check_remote_env`。其他远程工具只有在用户明确要求查看文件、上传已有资料或读取远程状态时才考虑使用。

## 什么时候检查远程环境

适合检查远程环境的情况：

- 用户明确要求启动 WRF、PALM 或 WRF-PALM 工作流。
- 用户关心是否能在远程服务器上运行。
- 创建 `WorkflowStep` 前需要判断环境是否具备基本可行性。
- 当前 `SimulationCase` 已明确，但不确定远程连接是否可用。

不需要检查远程环境的情况：

- 用户只是询问系统能力。
- 用户只是在补充区域、时间、目标等需求信息。
- 用户只要求创建初步规划，不要求判断执行条件。

## 推荐流程

1. 先通过 [需求解析](requirement-analysis.md) 判断任务是否确实需要远程执行。
2. 如果已有 `project_id / conversation_id / simulation_case_id`，在上下文明确后再检查环境。
3. 使用 `remote_connection_status` 查看连接状态。
4. 使用 `check_remote_env` 获取 WRF/PALM 基础环境检查结果。
5. 将环境检查结论写入规划描述或状态原因，保留关键地址、软件和错误证据。
6. 如果环境不可用，不要继续承诺执行类步骤；将当前 `WorkflowStep` 标记为 `blocked`，说明缺失条件。

## 结果记录建议

环境检查结果应记录为规划约束，例如：

```json
{
  "remote_environment": {
    "checked": true,
    "connection_status": "ok",
    "wrf_env_status": "ok",
    "notes": []
  }
}
```

如果环境检查失败，记录：

```json
{
  "remote_environment": {
    "checked": true,
    "status": "blocked",
    "error": "连接失败或环境缺失",
    "required_action": "需要配置 SSH 或安装依赖"
  }
}
```

## 安全边界

Planning 阶段不要做以下操作：

- 不要删除远程文件。
- 不要修改远程环境。
- 不要提交 WRF/PALM 软件运行。
- 不要运行长时间命令。
- 不要访问当前模拟案例工作目录之外的路径。

`ssh_execute` 只应用于轻量检查、诊断和只读命令。涉及执行、下载、生成、验证的动作应交给后续 `WorkflowStep`。

## 与其他文件的关系

- 是否需要远程检查，先参考 [需求解析](requirement-analysis.md)。
- 如果远程环境失败并影响规划，参考 [追问策略](clarification-policy.md) 向用户说明需要补充的连接或环境信息。
- 环境结果应写入 [SimulationCase 管理](case-management.md) 的 metadata 或 [WorkflowStep 创建与维护](plan-creation.md) 的步骤 metadata。
- 交接下一步时，在 [WorkflowStep 交接](stage-handoff.md) 中说明远程环境状态。
