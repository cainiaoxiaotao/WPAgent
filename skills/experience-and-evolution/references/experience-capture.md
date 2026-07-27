# 经验沉淀

## 适用场景

用于工作流完成后，或诊断、修复、验证、可视化阶段产生了可复用经验时。目标是把一次 `SimulationCase` 中真实发生的经验沉淀为可查询、可评测、可追溯的知识。

## 触发节点

必须在以下节点执行一次经验沉淀判断：

- `SimulationCase` 准备设置为 `completed`、`failed` 或 `cancelled` 前。
- 一个关键 `SoftwareRun` 成功完成，且产生了可复用配置、运行环境或数据处理经验。
- 一个 `WorkflowStep` 从 `blocked` 恢复并最终完成，且修复过程有复用价值。
- WRF／PALM 输出验证、报告或优化迭代产生了明确结论。
- 用户明确要求沉淀、记住、总结或加入知识库。

经验沉淀判断不等于一定写入。没有稳定证据、没有复用价值、只是一次临时路径操作或用户尚未确认结论时，不调用 `write_experience`；只在回复中说明本轮不新增经验及原因。

## 流程

1. 收集证据：读取 `SimulationCase`、`WorkflowStep`、`SoftwareRun`、`ConfigVersion`、trace、validation reports、diagnosis reports、run manifest、artifacts 和用户反馈。
2. 区分事实与推测：日志、报告、工具输出和用户确认属于事实；未验证原因只能写为推测。
3. 搜索已有知识：用 `search_knowledge` 查询相似问题、参数、错误症状或修复策略。
4. 提取经验候选：识别成功策略、失败模式、参数经验、流程经验、无效修复和适用边界。
5. 判断是否值得写入：没有证据、没有复用价值、只是临时操作的内容不写入。
6. 写入经验：使用 `write_experience`，并尽量提供 title、content、tags、conditions_json、recommended_params_json、evidence。
7. 记录结论：说明该经验是 case-specific、hypothesis，还是可进入评测的 candidate。

## 经验内容要求

经验应尽量包含：

- `scenario`：适用场景，例如 WRF、PALM、WRF-PALM、阶段、数据源、分辨率。
- `symptom`：触发迹象，例如 CFL、NaN、metgrid failure、L2 validation fail。
- `cause`：原因；如果只是推测，必须标注。
- `action`：采取的修复、参数调整或流程改动。
- `outcome`：成功、失败、部分改善或未验证。
- `evidence`：`simulation_case_id`、`workflow_step_id`、`software_run_id`、artifact、日志、报告、trace。
- `confidence`：low、medium、high。
- `scope`：适用范围和不适用条件。

## 写入前检查

调用 `write_experience` 前必须确认：

1. 已用 `search_knowledge` 搜索相似经验。
2. 内容包含真实生命周期 ID 或 Artifact／日志／报告路径。
3. 经验边界清楚，例如模型、区域、分辨率、数据源、错误症状或软件版本。
4. 没有把单次修复写成必然规律。
5. 没有把用户未确认的优化结论写成已接受方案。

## 置信度

- `low`：单次观察、证据有限、尚未复现。
- `medium`：至少一次明确修复成功，证据完整，但泛化能力未知。
- `high`：多个 case 或评测任务中重复成立，边界清楚。

不要把 low confidence 经验写成硬规则。不要把“修复后成功”直接等同于“根因已确认”。

## 禁止事项

- 不写没有证据的猜测。
- 不把单次经验泛化为全局规则。
- 不覆盖已有冲突知识。
- 不只记录成功经验；无效修复和失败边界也要记录。
