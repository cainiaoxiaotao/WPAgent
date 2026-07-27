# 优化闭环手册

本文用于检查 WPAgent 的模拟优化流程是否真正闭环，而不是只画图、写建议或盲目重跑。

## 适用场景

当用户对 WRF、PALM 或 WRF→PALM 结果不满意，或希望 WPAgent 主动评估是否需要优化时，应使用本手册。

## 推荐提示词

```text
请基于当前 SimulationCase 已完成的结果进入 simulation-optimization。先判断优化对象是 WRF、PALM 还是 WRF_TO_PALM，再建立评价合同和假设卡。不要直接调参或重跑。请先给出当前结果是否满足研究目标、可能的物理问题、可证伪假设和候选优化方案，等待我确认后再运行 Candidate。
```

## 优化对象

进入优化前必须只选择一个主对象：

| 对象 | 优化重点 |
| --- | --- |
| WRF | 中尺度风、温度、边界层、FDDA 效果、domain 和物理方案。 |
| PALM | LES 结果、城市冠层、湍流结构、静态和动态驱动使用方式。 |
| WRF_TO_PALM | WRF 输出作为 PALM driver 的适配性和误差传递。 |

如果对象不明确，应先澄清，不应混合处理。

## 标准闭环

优化流程应按以下顺序推进：

1. 确认优化对象和研究目标。
2. 建立 `evaluation_contract.json`。
3. 补充场景证据。
4. 形成 `hypothesis_cards.json`。
5. 选择优化策略。
6. 给用户 Candidate 方案。
7. 用户确认后生成 `experiment_plan.json`。
8. 运行 Candidate。
9. 生成 baseline 和 candidate 指标包。
10. 运行确定性比较脚本。
11. 生成 `optimization_evidence.json`。
12. 生成 `optimization_decision.json`。
13. 通过优化包门禁。
14. 等待用户接受、保留或继续迭代。

没有用户确认前，不应自动启动 Candidate。

## 必需文件

| 文件 | 作用 |
| --- | --- |
| `evaluation_contract.json` | 冻结研究目标和评价标准。 |
| `hypothesis_cards.json` | 记录物理假设、预期响应和证伪条件。 |
| `experiment_plan.json` | 用户确认后的 Candidate 试验计划。 |
| `metric_package_baseline.json` | Baseline 标准化指标包。 |
| `metric_package_candidate.json` | Candidate 标准化指标包。 |
| `optimization_evidence.json` | 同口径比较证据。 |
| `optimization_decision.json` | 当前证据下的决策。 |
| `bundle_validation.json` | 优化包门禁结果。 |

## 优化策略选择

| 策略 | 使用场景 |
| --- | --- |
| 单假设 Candidate | 已有明确根因，例如 domain 偏移、FDDA 半径不合理。 |
| 敏感性分析 | 不确定哪些参数主导结果。 |
| 多 Candidate 对比 | 有多个互斥物理假设。 |
| 贝叶斯优化 | 指标明确、可自动评估、运行成本可接受。 |
| 保留 Baseline | 现有结果已满足研究目标，继续优化收益很低。 |

优化策略不是越复杂越好。小样本、强物理约束场景下，优先使用假设驱动和少量 Candidate。

## 成功判据

优化闭环完成不等于 Candidate 一定更好。完成的意思是：

| 判据 | 说明 |
| --- | --- |
| 评价合同明确 | 知道优化依据是什么。 |
| 假设可证伪 | 不是泛泛地说“调参优化”。 |
| Candidate 有用户确认 | 不擅自消耗算力。 |
| 比较同口径 | Baseline 和 Candidate 使用同一指标、时段、区域。 |
| 门禁通过 | `valid=true` 且 `completion_allowed=true`。 |
| 决策清晰 | 接受 Candidate、保留 Baseline 或继续迭代。 |

## 常见问题

| 问题 | 处理方向 |
| --- | --- |
| 只画图就说优化完成 | 必须生成评价合同、假设卡和决策文件。 |
| Candidate 全部被证伪 | 说明假设不成立，应总结证据而不是继续盲调。 |
| 用不同区域或时间比较 | 比较无效，需重做同口径指标包。 |
| LLM 自己生成脚本但没保存 | 场景化脚本必须保存到优化工作目录再执行。 |
| 复用其它 case 的结果 | 必须登记 ExternalRef，不复制旧生命周期记录。 |
