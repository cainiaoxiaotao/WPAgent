# Skill 与 Tool 开发

WPAgent 的能力由 Skill 和 Tool 共同构成。

| 类型 | 作用 |
| --- | --- |
| Skill | 告诉 LLM 在某类任务中应该怎样思考和推进。 |
| Tool | 执行确定性动作，如读文件、SSH、下载、校验、保存产物。 |

## Skill 开发

Skill 位于 [skills/](../../skills/)。

一个推荐结构是：

```text
skills/{skill-name}/
├── SKILL.md
└── references/
    ├── workflow.md
    ├── validation.md
    └── recovery.md
```

`SKILL.md` 应说明：

| 内容 | 说明 |
| --- | --- |
| 适用场景 | 什么时候应该加载这个 Skill。 |
| 执行目标 | 这个阶段要完成什么。 |
| 加载参考文件 | 按需读取哪些 `references/` 文件。 |
| 需要的 tool group | 运行时应暴露哪些工具组。 |
| 生命周期要求 | 当前阶段应怎样维护 WorkflowStep、Artifact、ConfigVersion 等。 |
| 失败路由 | 失败时加载 `recovery-management`，不要独自绕路。 |

## 动态 Skill 加载

Runtime 初始通常只加载规划类 Skill。后续由 LLM 调用 `load_skill`。

动态加载流程是：

1. LLM 调用 `load_skill`。
2. Runtime 读取目标 Skill 的 `SKILL.md`。
3. Skill 正文作为 tool message 返回。
4. Runtime 读取 Skill 声明的 tool groups。
5. Runtime 更新当前 `self._tools` 和 `self._tool_schemas`。
6. 下一轮 LLM 同时看到新提示词和新工具。

## Tool 开发

Tool 位于 [agent/tools/](../../agent/tools/)。

推荐结构是：

```text
agent/tools/{tool_group}/
├── __init__.py
└── tools.py
```

Tool 应该：

| 要求 | 说明 |
| --- | --- |
| 参数清晰 | 输入 schema 能让 LLM 明确知道怎么调用。 |
| 返回结构化结果 | 尽量返回 dict，而不是长字符串。 |
| 记录日志 | 使用统一日志装饰器或输出函数记录开始、结束、错误和关键参数。 |
| 登记产物 | 生成文件后应创建 Artifact 或 ConfigVersion。 |
| 不隐藏错误 | 失败时返回清晰错误，必要时抛出异常让 recovery 接管。 |

## Tool group 注册

Tool group 注册在 [agent/tools/group_registry.py](../../agent/tools/group_registry.py)。

新增工具组时需要：

1. 新建 `agent/tools/{group}/tools.py`。
2. 在 `tools.py` 中暴露 `{GROUP}_TOOLS`。
3. 在 `group_registry.py` 的 `_load_group_sources()` 中导入。
4. 在返回字典中添加 group 名称。
5. 在相关 Skill 中声明需要的 tool group。
6. 添加测试，确认动态加载后工具可见。

## 不推荐的做法

| 做法 | 问题 |
| --- | --- |
| 一开始暴露所有工具 | 会增加 LLM 误调用概率。 |
| 在 Tool 里写大段策略提示 | 策略应放 Skill，Tool 只做动作。 |
| Skill 写不存在的工具名 | 会导致 LLM 按错误路径推进。 |
| Tool 静默吞掉异常 | Runtime 和用户都无法判断发生了什么。 |
