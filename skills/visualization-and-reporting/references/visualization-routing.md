# 可视化路由

本文件用于决定 `visualization-and-reporting` 阶段应该做什么，以及是否可以生成正式报告。

## 先读上下文

进入本阶段后先读取或确认：

- 当前 `SimulationCase`：目标区域、目标时段、成功标准和硬约束。
- 当前 `WorkflowStep`：是否为 `visualization-and-reporting`。
- 优化决策：标准模拟应确认前一 `simulation-optimization` 步骤已经完成；直接可视化任务除外。
- 已验证输出 Artifact：`wrf_output`、`palm_output`、`wrf_output_validation` 或 `palm_output_validation`。
- 验证进度：优先读取输出验证步骤 `metadata.validation_levels`，确认 L1/L2/L3/L4 状态。

## 路由判断

### 可生成正式报告

满足以下条件时，可以生成正式结果图表和报告：

- L1 数据完整性通过。
- L2 物理合理性通过或结论为可接受。
- L3 交叉验证已完成；若缺少参考数据，报告中必须明确限制，且不能宣称完整验证通过。
- 用户要求的 L4 专项验证已经完成或用户明确允许跳过。
- 当前输出覆盖用户目标时间、目标区域、目标 domain 和目标变量。

### 只能生成诊断图

以下情况只能生成诊断图或问题说明：

- 输出验证失败、缺失或结果不完整。
- 当前输出不满足用户硬约束，例如时间段不足、分辨率不足、FDDA 未确认。
- 输出来源不能确认属于当前 `SoftwareRun`。
- 用户要求先检查问题而不是生成最终报告。

### 需要回到前序阶段

以下情况应加载对应 Skill 或 `recovery-management`：

- 缺少输出 Artifact：回到 `wrf-output-collection` 或 `palm-output-collection`。
- 缺少验证 Artifact：回到 `wrf-output-validation` 或 `palm-output-validation`。
- 缺少参考数据导致 L3/L4 无法完成：回到 `data-preparation`。
- 输出或图表生成工具失败：加载 `recovery-management`。

## 图表选择原则

默认按用户目标选择图表，而不是按可画图表数量堆砌。

- 用户关注风场：优先 10m 风速/风向、风矢量、垂直剖面、时间序列。
- 用户关注热环境：优先 T2、TSK、热岛强度、空间差异和时间变化。
- 用户关注边界层：优先 PBLH、位温剖面、风廓线、时间高度图。
- 用户关注降水：优先累积降水、降水率、区域平均时间序列。
- 用户关注 FDDA：优先同化时段内的风廓线、目标区风场和观测一致性图。
- 用户关注 PALM：优先近地面风场、街区剖面、垂直廓线和 WRF/PALM 边界一致性。

## 交付范围

每次报告至少说明：

- 本次使用的输出 Artifact。
- 图表覆盖的 domain、时间和空间范围。
- 哪些图是用户目标范围，哪些只是计算背景。
- 验证状态是否支持这些结论。
