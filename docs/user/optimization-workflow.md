# 优化工作流

优化工作流用于判断当前模拟结果是否满足研究目标，并在证据支持下提出可验证的改进方案。它不是“让 LLM 随便调参数”，而是“基于物理假设、评价指标和 Candidate 对比”的闭环流程。

## 适用场景

- WRF 或 PALM 已经生成结果。
- L1／L2 验证通过，但用户希望结果更好。
- 用户对某些变量、区域或时段不满意。
- 需要比较 Baseline 和 Candidate。
- 需要判断某个优化方案是否被证据支持。

## 不适用场景

以下情况先不要进入优化：

- 软件还没跑完。
- 输出缺失或 L1／L2 未通过。
- namelist、driver、下载或验证工具本身有错误。
- 用户只是想修复程序报错。

这些情况应先进入 `recovery-management` 或对应业务 Skill。

## 基本流程

```text
Baseline review
→ Evaluation contract
→ Supplementary validation
→ Hypothesis cards
→ User confirmation
→ Candidate run or reuse
→ Metric packages
→ Candidate comparison
→ Evidence and decision
→ Experience capture
```

## 推荐提示词

先分析，不运行：

```text
基于当前 SimulationCase 已完成并验证的结果，判断是否需要优化。请先说明当前场景的合理结果应该是什么，已有验证说明了什么，可能的问题和物理原因是什么。请提出评价合同、指标、保护指标和 Candidate 假设卡，先不要运行 Candidate，等我确认。
```

确认运行 Candidate：

```text
我确认运行你提出的 Candidate 方案。请创建新的配置版本和运行记录，按标准流程运行 Candidate，并用同一指标口径比较 Baseline 和 Candidate。
```

只复用已有结果：

```text
不要重新运行求解器。请复用当前已有 Baseline 和 Candidate 输出，做离线同口径比较，并生成优化证据和决策记录。
```

## 优化对象

先确定主对象，只能选一个：

| 对象 | 说明 |
|---|---|
| `WRF` | 优化 WRF 结果、配置、同化或物理方案。 |
| `PALM` | 优化 PALM LES 结果、配置、driver 或输出设置。 |
| `WRF_TO_PALM` | 优化 WRF 作为 PALM 驱动的链路质量。 |

不要在同一轮中同时优化 WRF 和 PALM。若 PALM 结果不好，先判断是 PALM 配置问题、static driver 问题、dynamic driver 问题，还是上游 WRF 驱动问题。

## 评价合同

评价合同定义“什么叫更好”。它应包含：

- 目标变量。
- 指标路径。
- 优化方向，例如 minimize、maximize、target 或 compare。
- 最小有效改善幅度。
- 保护指标。
- 证据范围。
- 是否需要独立观测。

没有评价合同的优化，容易变成黑盒调参。

## 假设卡

每个 Candidate 应对应一张假设卡：

- 问题是什么。
- 物理机制是什么。
- 修改什么。
- 预期响应是什么。
- 如何证伪。
- 可能副作用是什么。
- 成本和风险是什么。

如果一个 Candidate 被证伪，不代表失败；它说明该假设在当前证据下不成立。

## 用户需要确认什么

WPAgent 可以建议方案，但这些动作需要用户确认：

- 是否运行 Candidate。
- 是否复用已有 Candidate。
- 是否接受 Candidate。
- 是否保留 Baseline。
- 是否继续下一轮迭代。

如果用户只说“分析一下”，WPAgent 不应擅自运行新的模拟。

## 产物

一次 Candidate 比较通常应产生：

```text
evaluation_contract.json
hypothesis_cards.json
experiment_plan.json
metric_package_baseline.json
metric_package_candidate.json
optimization_evidence.json
optimization_decision.json
bundle_validation.json
```

这些文件应进入优化工作目录，并作为 Artifact 或优化包保存。

## 成功标准

优化流程完成不等于 Candidate 一定更好。完成标准是：

- Baseline 和 Candidate 使用同一指标口径。
- 比较脚本生成证据。
- 决策文件说明证据状态。
- 用户知道结果是 supported、rejected、inconclusive 还是 invalid_experiment。
- 若需要最终接受或继续迭代，用户已明确确认。

## 常见问题

### Candidate 全部被证伪

这可能说明：

- 假设方向不对。
- 指标不敏感。
- 优化目标与保护指标冲突。
- 低成本试验不能代表正式时段。
- 问题根因不在当前模型参数，而在输入数据、边界条件或观测代表性。

### WPAgent 想直接调参数

应要求它先写评价合同和假设卡：

```text
先不要调参数。请说明依据什么指标、什么物理机制和什么证伪条件提出优化方案。
```

### 低成本试验能否作为最终结果

通常不能。短时、小区域 Candidate 适合筛选方向和排错，不能直接证明正式目标范围更好。

## 下一步

优化流程结束后，建议进入 [经验与知识库](experience-and-knowledge.md)，沉淀哪些假设有效、哪些被证伪、哪些指标需要改进。
