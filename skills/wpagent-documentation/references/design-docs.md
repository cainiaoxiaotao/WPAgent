# 设计文档写作

## 目标读者

设计文档面向需要理解 WPAgent 架构的人，包括开发者、研究人员和后续维护者。

## 必须覆盖

设计文档不只是列字段，必须说明：

- 设计目标。
- 核心概念。
- 生命周期或数据流。
- 组件边界。
- 谁负责创建、读取、更新。
- 与 Skill、Tool、Runtime、Artifact 的关系。
- 不做什么，以及为什么不做。
- 典型流程伪代码。
- 已知限制和后续演化方向。

## 当前重点设计主题

- 生命周期模型。
- ID 与身份模型。
- 动态 Skill 加载。
- Tool group 动态暴露。
- Artifact 不可变产物管理。
- RuntimeContext。
- AgentRun 与 Trace。
- 失败路由和 `recovery-management`。
- 优化闭环。
- 经验沉淀和进化候选。

## 推荐结构

```markdown
# 标题

## 设计目标

## 核心概念

## 数据结构

## 生命周期

## 与 Runtime 的关系

## 与 Skill 和 Tool 的关系

## 典型流程

## 边界和限制

## 后续演化
```

## 术语约束

使用当前术语：

- `Project`
- `Conversation`
- `SimulationCase`
- `WorkflowStep`
- `SoftwareRun`
- `ConfigVersion`
- `Artifact`
- `RuntimeContext`
- `AgentRun`
- `Trace`
- `DownloadRun`
- `ExternalRef`

不要把历史 `job/session/plan` 写成当前设计。
