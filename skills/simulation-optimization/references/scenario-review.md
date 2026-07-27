# 场景评价

本阶段回答：“当前研究场景下，什么结果才算满足需求？”暂不提出参数修改。

## 建立评价合同

从用户目标、SimulationCase、Baseline、配置、基础验证和参考数据中建立 `evaluation_contract.json`。合同至少明确：

- 研究问题和目标模型。
- 评价目的：`predictive_skill`、`assimilation_fit`、`process_diagnosis`、`sensitivity_analysis` 或 `engineering_constraint`。
- 评价时间窗、空间范围、高度范围、变量和尺度。
- 目标指标、方向、聚合方式、单位和最小有效变化。
- 硬约束及失败后应归为试验无效还是 Candidate 被拒绝。
- 保护指标和允许退化范围。
- 参考数据的角色、路径或 Artifact ID、变量、单位、时空覆盖和代表性限制。
- 是否要求独立证据才能接受 Candidate。
- 停止条件和计算预算。

完整字段见 [数据契约](data-contracts.md)。

## 数据角色

每类参考数据必须属于以下一种角色：

- `assimilated`：用于当前运行的数据同化或约束。
- `independent`：未用于运行，可评价独立预测能力。
- `held_out`：从可用观测中预先留出的验证部分。
- `model_internal`：模式自身变量、诊断量或其他运行结果。

同一数据不能在同一评价中同时标为 `assimilated` 和 `independent`。

## 指标选择

指标必须服务于研究问题。例如：

- 中尺度背景场：环流、温湿风结构、边界层演变或降水对象。
- PALM 驱动适用性：边界连续性、目标高度风温湿和时间变化。
- 城市微气象：街区风环境、热舒适、湍流、热通量或污染扩散。
- 数据同化：观测覆盖、同化拟合、独立验证和对保护指标的影响。

不得把“容易计算”当作“值得优化”。每个目标必须写明
`scientific_rationale` 和 `success_interpretation`，解释指标为什么回答研究
问题，以及达到阈值究竟能证明什么、不能证明什么。

模式内部均值、最大值或标准差增大不天然代表改善：

- 用户只要求比较或判断参数是否产生响应时，优先使用 `direction="compare"`，只判断变化是否超过阈值，不使用“改善”措辞。
- 只有研究目标、物理依据或独立参考明确给出优劣方向时，才使用 `minimize`、`maximize` 或 `target`。
- `sensitivity_analysis` 和 `process_diagnosis` 可以支持或证伪响应假设，但不能仅凭模式内部指标选择“更优”运行。
- 声称预测质量提高时，`evaluation_purpose` 必须是 `predictive_skill`，且至少包含独立或留出数据目标。

## 冻结规则

合同通过 `validate_contract.py` 后将 `status` 设为 `frozen`。Candidate 运行后不得为了迎合结果修改方向、阈值或数据角色。确需修改时，创建新合同并说明原因，不覆盖旧合同。

合同必须在查看 Candidate 结果前冻结。已有 Candidate 的回顾性比较也必须先根据用户研究问题和已有先验建立合同，不能从 Candidate 的变化反推“越大越好”的目标。

## 输出

输出经过校验的 `evaluation_contract.json`，并发布为 `scenario_evaluation` Artifact。
