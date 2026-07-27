# 优化诊断与决策

本阶段把评价合同和诊断证据转化为可证伪的物理假设与用户决策。

## 气象学推理

按以下顺序推理：

1. 事实：文件、指标、图表、日志和元数据直接说明了什么。
2. 过程：哪些物理过程与异常共同变化。
3. 归因：边界驱动、domain、下垫面、物理方案、同化、PALM 设置或代表性误差中，哪些解释更可信。
4. 反证：还有什么替代解释，哪些证据能区分它们。
5. 假设：选择最少、最可解释且能被证伪的修改。

不得把工具错误、缺文件、路径错误或诊断脚本错误归因于模式物理。

## 假设卡

每张假设卡必须包含：

- 与评价合同关联的目标或问题。
- 证据 Artifact ID 和简明事实。
- 物理机制与替代解释。
- 明确的配置或数据修改。
- 预期响应及对应目标指标。
- 证伪条件。
- 保护指标。
- 置信度、计算成本和风险。
- 需要重新执行的 Skill。

优先使用 OFAT。只有物理机制要求联动修改时，才允许一个 Candidate 同时改变多个因素。

## 自我批判

提交用户前删除或降级：

- 没有证据的方案。
- 参数含义未经官方资料或知识库确认的方案。
- 修改过多、无法归因的方案。
- 只追求模式内部变化、不能回答研究目标的方案。
- 可能破坏硬约束或保护指标的方案。
- 成本明显超过预期信息收益的方案。

## 决策边界

`optimization_decision.json` 必须忠实继承 `optimization_evidence.json`：

- `invalid_experiment`：修复试验，不作科学判断。
- `inconclusive`：补充证据、调整设计或保留 Baseline。
- `rejected`：保留 Baseline，或基于新假设继续。
- `supported`：仅在证据范围内支持 Candidate。

对用户汇报的比较数值必须逐项来自 Evidence 中对应目标或保护指标，连同该
指标自己的时间样本数一起解释。不得使用指标提取摘要中的均值，却使用
Evidence 中的百分比；不得把不同时间频率、domain 或统计窗口的数值拼成同一
结论。

证据结论和用户决策必须分开。比较已经完成但用户尚未选择时，使用
`decision="request_user_decision"`，如实汇报各方案证据，把 WorkflowStep
保持为 `blocked`。不得为了让门禁通过而替用户写成 `keep_baseline`、
`accept_candidate` 或 `continue_iteration`。

`assimilation_fit` 或 `sensitivity_or_process` 范围的 `supported` 不能写成独立预测能力提高。接受 Candidate 是否需要独立证据，由冻结的评价合同决定。

`sensitivity_or_process` 的 `supported` 只表示“观察到与假设方向一致的可检测响应”，不表示 Candidate 更准确、更合理或应被接受。除纯工程约束目标外，该范围的证据必须选择 `request_more_evidence`、`continue_iteration` 或保留现状，不能选择 `accept_candidate`。

用户不运行 Candidate 并确认保留当前结果时，使用 `decision_basis="baseline_review"`；此分支引用 Baseline 审阅 Artifact，不伪造 Candidate、ExperimentPlan 或比较证据。已经运行 Candidate 时使用 `decision_basis="candidate_comparison"`。

用户确认前，不启动高成本 Candidate。用户是否接受方案和科学证据状态是两件事，均需记录。

用户确认必须引用 Conversation 中真实存在的 `role="user"` 消息，并原样记录消息正文和 SHA-256。确认分为两个作用域：

- `candidate_execution`／`run_candidate`：授权运行某个 Candidate。
- `optimization_decision`／具体决策：授权接受 Candidate、保留 Baseline 或继续迭代。

“比较”“分析”“画图”“生成报告”和之前授权运行 Candidate，都不能替代最终接受决策。不得构造 Message ID，也不得把 Assistant 建议写成用户确认。

门禁会保守检查确认消息的语义。只有消息明确说出接受 Candidate、保留
Baseline、继续迭代或运行 Candidate，才能授权对应动作。包含“不替我决定”
“只比较”“暂不选择”“先分析”或同义否定／延后表达的消息，必须视为没有
最终确认。
