# Skill 进化候选

## 适用场景

用于从已写入经验中查看、匹配和评测 Skill 进化候选。该流程只处理 candidate，不直接发布或回滚生产 Skill。

## 真实边界

LLM 可调用：

- `list_evolution_candidates`
- `evaluate_evolution_candidate`
- `list_skills`
- `match_skills`

LLM 不可直接调用发布或回滚工具。发布和回滚必须通过受控 HTTP API 或管理员流程完成。

## 候选来源

`write_experience` 会在保存经验时创建待评测 evolution candidate。候选必须来自真实 `SimulationCase` 的 artifacts、报告、诊断记录、日志、Trace 或用户确认，不能凭空创建。

使用 `project_id`、`conversation_id`、`simulation_case_id` 和可选 `workflow_step_id` 定位证据。候选内容和用户表述统一使用当前生命周期标识，不得编造或沿用旧 Case、Plan、Job 标识。

候选应说明：

- 关联 `SimulationCase` 和证据。
- 目标 Skill 或工作流阶段。
- 建议新增、修改或禁止的规则。
- 适用条件和不适用条件。
- 潜在风险。

## 候选查看

使用 `list_evolution_candidates` 查看候选。可按 status 过滤，例如 pending、approved、published、rejected，具体状态以工具返回为准。

## 候选评测

使用 `evaluate_evolution_candidate(candidate_id)` 运行确定性回归评测。评测通过只表示该候选可提交审核，不代表自动发布。

评测前检查：

1. 候选是否有 evidence。
2. 候选是否有明确适用条件。
3. 候选是否与已有 Skill 或知识冲突。
4. 候选是否会影响关键参数或执行路径。
5. 候选是否来自单次 `SimulationCase`；单次案例默认不能直接变成高置信度规则。

## 已发布 Skill 匹配

- 使用 `list_skills` 查看已发布 Skill。
- 使用 `match_skills(context_json)` 根据任务上下文匹配已发布 Skill。
- `match_skills` 只返回匹配结果，不修改配置。

## 禁止事项

- 不直接发布 candidate。
- 不直接回滚 Skill。
- 不把评测通过解释为已经上线。
- 不让未经评测的 candidate 影响后续自动决策。
- 不为缺少 evidence 的候选补造证据。
