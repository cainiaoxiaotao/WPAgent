# 证据与决策

本文件定义优化结果如何解释、发布和等待用户决策。不要把科学证据状态与用户最终选择混为一谈。

## 证据边界

- 参数写入且实际运行，只证明执行成功。
- Baseline 与 Candidate 结果不同，只证明参数敏感性。
- 低成本 Candidate 如果缩短了时间、缩小了区域或降低了保真度，只能支持该低成本窗口内的敏感性或过程响应。除非用户另行确认并完成正式时空范围复跑，否则不能写成最终科学结论。
- 使用同化观测比较，只能评价 `assimilation_fit`。
- 使用独立或留出观测比较，才可以评价 `independent_skill`。
- 模式内部指标只能支持过程合理性或敏感性，不自动代表结果更准确。
- 时间不对齐、配置未生效、文件不完整、单位不明或脚本失败时，证据状态必须是 `invalid_experiment`。
- 有效试验但变化低于阈值或证据冲突时，证据状态通常是 `inconclusive`。
- 不因单项指标改善就接受 Candidate；必须同时满足硬约束和保护指标。

## Decision 规则

`optimization_decision.json` 必须忠实继承 `optimization_evidence.json`：

- `evidence_status` 原样进入 Decision。
- `evidence_scope` 原样进入 Decision。
- Evidence 中的限制必须进入 `limitations`。
- 报告中的 Baseline、Candidate、差值、百分比、时间样本数必须来自 Evidence。

Candidate 比较分支必须使用：

```json
{
  "decision_basis": "candidate_comparison",
  "decision": "request_user_decision",
  "user_confirmation_required": true
}
```

除非用户已经明确作出终局选择，否则不要写成 `accept_candidate`、`keep_baseline` 或 `continue_iteration`。

## 用户确认

确认分两类：

- `candidate_execution`／`run_candidate`：用户允许运行某个 Candidate。
- `optimization_decision`／具体决策：用户接受 Candidate、保留 Baseline 或继续迭代。

“继续运行 Candidate”不能替代“接受 Candidate 为最终方案”。“比较”“分析”“画图”“生成报告”“完成后等我决定”都不能作为终局确认。

确认必须引用当前 Conversation 中真实存在的 `role="user"` 消息，记录原文和 SHA-256。不得构造 Message ID，也不得把 Assistant 建议写成用户确认。

## 发布要求

门禁通过后发布完整优化包：

- JSON 文件。
- 实际运行脚本。
- 指标包。
- 证据和决策。
- 门禁报告。
- 图表和面向用户报告。

发布 `optimization_bundle` 时把完整优化包目录交给 `publish_artifact`；不要只发布摘要文件，也不要删减 Candidate 比较目录。

回顾历史 Evidence 或 Decision 时，优先从当前 WorkflowStep metadata 中读取
`optimization_bundle_artifact_id`，再读取 Artifact 的 `locations` 和 manifest。
不要从历史消息中复制旧的 workdir，也不要把当前 AgentRun 的
`optimization_workdir` 当作历史包位置。

## 状态建议

- 只完成 Baseline 审阅，且用户接受当前结果：WorkflowStep 可设为 `completed`。
- Candidate 已跑完、证据包门禁通过，但用户未决定：WorkflowStep 设为 `blocked`。
- Candidate 试验无效：WorkflowStep 设为 `running` 或 `blocked`，加载 `recovery-management` 修复，不作科学结论。
- 用户决定继续迭代：创建新假设卡、ExperimentPlan、ConfigVersion、SoftwareRun 和证据文件，不覆盖旧结果。
