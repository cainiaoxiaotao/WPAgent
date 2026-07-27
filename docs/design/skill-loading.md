# 动态 Skill 加载

动态 Skill 加载让 WPAgent 不必在每轮都把所有提示词和工具暴露给 LLM。Runtime 根据意图和阶段先加载少量 Skill，后续由 LLM 调用 `load_skill` 进入下一阶段。

![Dynamic Skill Loading](../assets/images/skill-loading.svg)

## 设计目标

- 降低上下文长度和工具数量。
- 让 LLM 在正确阶段看到正确提示词。
- 避免 WRF、PALM、优化、恢复等规则混杂。
- 支持运行中根据工具结果加载下一 Skill。

## Skill 结构

每个 Skill 是 `skills/{skill_name}/SKILL.md`：

```text
skills/
└── simulation-planning/
    ├── SKILL.md
    └── references/
```

`SKILL.md` frontmatter 主要包含：

- `name`
- `description`
- `requires_skills`
- `step_patterns`
- `tool_groups`

正文负责说明职责、路由、工具边界和完成条件。详细内容放入 `references/`，按需读取。

## 初始加载

用户输入进入分类器后，分类器输出：

```json
{
  "intent": "wrf_simulation",
  "stage": "planning",
  "skills_to_load": ["simulation-planning"]
}
```

WRF 等长流程即使分类器列出多个候选 Skill，Runtime 也应先只加载 `simulation-planning`。后续由规划阶段创建 WorkflowStep，再按阶段加载。

## 运行中加载

LLM 在需要进入下一阶段时调用：

```text
load_skill(skill_name="data-preparation", mode="stage")
```

加载后：

1. Runtime 读取 `SKILL.md`。
2. 将 Skill 正文作为 tool message 返回。
3. 读取该 Skill 的 `tool_groups`。
4. 更新当前可见工具列表。
5. 下一轮 LLM 同时看到新 Skill 指令和新工具。

## mode 语义

| mode | 含义 |
|---|---|
| `stage` | 切换主阶段，通常替换当前主 Skill。 |
| `append` | 临时增加辅助能力，例如恢复、经验、文档。 |

主流程阶段切换用 `stage`。补充诊断、恢复、经验沉淀、文档维护可用 `append`。

## 依赖加载

`requires_skills` 表示加载目标 Skill 前应先加载依赖。例如文档 Skill 依赖 `lifecycle-management`，因为正式文档必须使用当前生命周期术语。

SkillLoader 会递归展开依赖，并让依赖排在目标 Skill 前面。

## 与 Tool Group 的关系

Skill 的 `tool_groups` 决定 Runtime 暴露哪些工具。比如：

- `simulation-planning` 暴露 `simulation_control`、`knowledge`、`remote`、`skill_control`。
- `wpagent-documentation` 暴露 `file_control`、`knowledge`、`execution`。
- `experience-and-evolution` 暴露 `knowledge`、`evolution`。

## 边界和限制

- 加载 Skill 不等于执行该阶段。
- 读取 `SKILL.md` 不等于读取全部 `references/`。
- LLM 必须按 Skill 的路由说明选择必要 reference。
- 如果工具列表中没有某工具，不得假装可以调用。
- 加载失败时不能继续声称已获得该 Skill 能力。

## 后续演化

后续可记录 Skill 加载事件到 Trace，并在前端显示当前已加载 Skill 和可见工具组，方便调试运行为什么走偏。
