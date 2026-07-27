# 经验沉淀与进化

经验沉淀用于把真实运行中的成功配置、失败修复、无效尝试和优化结论保存为可追溯知识。进化候选用于评估这些经验是否值得进入 Skill。

![Experience Evolution](../assets/images/experience-evolution.svg)

## 设计目标

- 让 WPAgent 从真实 SimulationCase 中学习可复用经验。
- 保留事实、推测、建议和证据边界。
- 避免把单次经验直接升级为全局规则。
- 让候选经验经过评测和受控发布，而不是由 LLM 自动改生产 Skill。

## 触发节点

以下节点应加载 `experience-and-evolution` 判断是否沉淀：

- SimulationCase 准备闭环。
- 关键 SoftwareRun 成功完成。
- blocked 步骤被修复并完成。
- 验证、报告或优化形成明确结论。
- 用户明确要求总结或加入知识库。

## 经验内容

一条经验应包含：

- 场景。
- 条件。
- 现象。
- 原因或推测原因。
- 动作。
- 结果。
- 证据。
- 适用范围。
- 不适用范围。
- 置信度。

## 工具边界

- `write_experience` 保存经验并创建待评测候选。
- `list_evolution_candidates` 查看候选。
- `evaluate_evolution_candidate` 运行评测。
- `list_skills` 和 `match_skills` 查询已发布 Skill。

LLM 不能自行声称候选已经发布，不能自行回滚或修改生产 Skill。

## 与 Artifact 的关系

经验必须引用真实证据，例如：

- `simulation_case_id`
- `workflow_step_id`
- `software_run_id`
- `artifact_id`
- 日志路径
- 验证报告
- 优化证据包

没有证据的内容只能作为对话建议，不应写入经验库。

## 后续演化

后续可以把经验候选和测试集绑定，让高价值候选在多案例回归评测通过后进入人工审核流程。
