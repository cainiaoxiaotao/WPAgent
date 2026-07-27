# 优化闭环

优化闭环用于让 WPAgent 从“黑盒调参”变成“基于物理假设和证据比较的迭代”。它适用于 WRF、PALM 和 WRF→PALM 链路。

![Optimization Loop](../assets/images/optimization-loop.svg)

## 设计目标

- 先定义什么叫更好，再提出 Candidate。
- 区分独立验证、同化拟合和模型内部指标。
- 让用户确认是否运行 Candidate。
- 比较 Baseline 和 Candidate 时使用同一指标口径。
- 保留所有优化证据和决策文件。

## 核心对象

| 文件 | 作用 |
|---|---|
| `evaluation_contract.json` | 冻结研究目标、指标、方向、最小效应和保护指标。 |
| `hypothesis_cards.json` | 记录物理假设、预期响应和证伪条件。 |
| `experiment_plan.json` | 记录 Baseline、Candidate、用户确认和执行模式。 |
| `metric_package_baseline.json` | Baseline 指标包。 |
| `metric_package_candidate.json` | Candidate 指标包。 |
| `optimization_evidence.json` | 稳定脚本生成的同口径证据。 |
| `optimization_decision.json` | 基于证据和用户决定形成的结论。 |
| `bundle_validation.json` | 优化包门禁结果。 |

## 流程

```text
Baseline review
→ evaluation contract
→ supplementary evidence
→ hypothesis cards
→ user confirmation
→ Candidate run or reuse
→ metric packages
→ deterministic comparison
→ decision
→ experience capture
```

## Candidate 执行模式

| 模式 | 含义 |
|---|---|
| `planned_candidate_run` | 用户确认后创建并运行新 Candidate。 |
| `existing_candidate_run` | 复用已有 Candidate 输出做离线比较，不重新运行求解器。 |

跨 SimulationCase 复用已有结果时，必须使用 `ExternalRef`，不能复制旧 SoftwareRun、ConfigVersion 或 Artifact 后改 ID。

## 证据状态

| 状态 | 含义 |
|---|---|
| `supported` | 证据支持 Candidate 在合同范围内改善。 |
| `rejected` | Candidate 明确破坏硬约束或保护指标。 |
| `inconclusive` | 有效比较但证据不足或改善不达阈值。 |
| `invalid_experiment` | 试验配置、输出或比较流程无效。 |

## 边界和限制

- L1／L2 通过后主 SimulationCase 可以闭环，优化是后续可选流程。
- 短时低成本 Candidate 不能直接作为正式科学结论。
- 用户没有确认时，不应擅自运行 Candidate。
- Candidate 被证伪也是有效结果，应沉淀为经验。

## 后续演化

后续可在优化框架中逐步加入敏感性分析、贝叶斯优化、多目标优化和多保真试验，但这些方法必须受评价合同和物理约束控制。
