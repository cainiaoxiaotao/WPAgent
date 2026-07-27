# Tool Group 暴露

Tool group 是 Runtime 控制工具可见性的机制。WPAgent 不把所有工具一次性给 LLM，而是根据当前 Skill 暴露必要工具组。

![Tool Group Exposure](../assets/images/tool-groups.svg)

## 设计目标

- 降低 LLM 工具选择复杂度。
- 减少误调用旧工具或无关工具。
- 让不同阶段只看到相关能力。
- 保留基础文件、知识、远程、执行等通用能力。

## 注册位置

工具组映射在：

```text
agent/tools/group_registry.py
```

核心函数：

- `get_tool_group_mapping()`
- `validate_tool_group_names()`
- `collect_tools_for_groups()`
- `get_tool_names_for_groups()`

如果 Skill 声明了不存在的 `tool_groups`，Runtime 应报错，而不是静默忽略。

## 当前主要工具组

| 工具组 | 作用 |
|---|---|
| `file_control` | 读文件、列目录、搜索文本、受控编辑文件。 |
| `knowledge` | 查询和写入知识库。 |
| `data` | 数据准备、下载、雷达和 GIS 相关数据工具。 |
| `wrf` | WRF、WPS、namelist、验证和相关工具。 |
| `palm` | PALM、PALMPY、WRF4PALM、验证和相关工具。 |
| `remote` | SSH 连接和远程环境检查。 |
| `web` | Web 搜索和网页读取。 |
| `execution` | 执行本地 Python、发布 Artifact。 |
| `plot` | 绘图、指标提取和报告生成。 |
| `evolution` | 经验候选、Skill 匹配和评测。 |
| `skill_control` | 动态加载 Skill。 |
| `simulation_control` | 创建和更新 SimulationCase、WorkflowStep 等生命周期对象。 |

## 暴露流程

```text
Skill metadata
→ tool_groups
→ group_registry
→ Function list
→ Runtime tool schemas
→ LLM visible tools
```

`self._tools` 保存可调用工具对象，`self._tool_schemas` 保存给 LLM 看的工具 schema。二者必须同步维护。

## 基础工具和阶段工具

基础工具应少而稳定，例如：

- 读取文件和列目录。
- 查询状态。
- 加载 Skill。
- 必要的远程只读检查。

阶段工具由当前 Skill 决定。例如 WRF 执行阶段才暴露 WRF 运行工具，文档写作阶段只暴露文件、知识和执行工具。

## 边界和限制

- `_ALWAYS_ALLOWED_TOOLS` 不应成为“所有工具都一直可见”的借口。
- LLM 不应通过 `ssh_execute` 手工替代标准 WRF／PALM 工具链。
- Tool 成功只表示该操作成功，不表示 WorkflowStep 完成。
- 工具失败应通过 `recovery-management` 或开发者修复处理，不能简单跳过。

## 后续演化

后续可以在日志中记录每轮可见工具组和工具数量，同时隐藏冗长工具描述，便于调试但不污染终端。
