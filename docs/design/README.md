# WPAgent 设计文档

本目录面向需要理解 WPAgent 系统设计的人。用户文档回答“怎么用”，设计文档回答“为什么这样组织、边界在哪里、各对象如何协作”。

## 推荐阅读顺序

1. [生命周期模型](lifecycle.md)
2. [身份模型](identity-model.md)
3. [动态 Skill 加载](skill-loading.md)
4. [Tool Group 暴露](tool-loading.md)
5. [Artifact 管理](artifact-management.md)
6. [恢复路由](recovery-routing.md)
7. [优化闭环](optimization-loop.md)
8. [PALM 流程差异分析](palm-workflow-gap-analysis.md)
9. [经验沉淀与进化](experience-evolution.md)

## 设计原则

- 聊天不是唯一状态，所有数值模拟任务都要落到可追踪生命周期对象。
- LLM 负责语义判断，代码负责 ID、校验、持久化和确定性事实。
- Skill 提供阶段知识，Tool 执行具体动作，Runtime 只控制流程。
- Artifact 是长期证据，远程目录和临时工作文件不是最终交付物。
- 失败优先进入 `blocked` 和恢复路由，不直接把案例判死。
- 优化必须基于评价合同和证据比较，不能黑盒调参。
- 经验沉淀必须有证据和边界，不能把单次观察变成全局规则。

## 当前术语

正式设计文档使用这些术语：

```text
Project
Conversation
SimulationCase
WorkflowStep
SoftwareRun
ConfigVersion
Artifact
RuntimeContext
AgentRun
Trace
DownloadRun
ExternalRef
```

历史 `job`、旧 `session`、旧 `plan` 不作为当前主概念。
