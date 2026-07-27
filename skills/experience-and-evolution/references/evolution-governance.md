# 进化治理

本文件用于受控经验沉淀、进化候选评测和发布边界。

## 原则

- 每条经验必须基于真实 `SimulationCase`、`WorkflowStep`、`SoftwareRun`、`Artifact`、日志、验证结果、报告或用户确认。
- 事实、推测和建议必须分开写。
- 单次观察不能直接升级为全局规则。
- 用户明确提供的知识优先级高于自动提炼候选。
- LLM 不能自行发布、回滚或修改生产 Skill。

## 工具

- `write_experience`：保存经验并创建候选。
- `list_evolution_candidates`：列出候选。
- `evaluate_evolution_candidate`：运行确定性回归评测。
- `list_skills` / `match_skills`：查询和匹配已发布 Skill。

## 候选经验要求

候选经验应包含：

- 来源 `SimulationCase`、`WorkflowStep`、`SoftwareRun`、`Artifact` 或 `Trace`。
- 触发条件。
- 观察到的问题或成功模式。
- 可复用建议。
- 适用边界和不适用场景。
- 证据路径或摘要。

## 禁止行为

- 不得声称“已发布到 Skill”或“已在线训练模型”。
- 不得用未评测候选覆盖用户明确参数。
- 不得把失败案例中的临时 workaround 写成通用规则。
- 不得删除用户知识，除非用户明确要求。
