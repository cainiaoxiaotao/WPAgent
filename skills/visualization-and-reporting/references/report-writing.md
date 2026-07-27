# 报告写作

本文件用于生成可追踪的结果报告、诊断报告和图表说明。

## 报告类型

### 正式结果报告

用于模拟输出已经满足用户需求时。必须包含：

- 任务目标和用户要求。
- 使用的 `SimulationCase`、`SoftwareRun` 和输出 Artifact。
- 验证状态摘要：L1/L2/L3/L4 哪些完成，哪些限制仍存在。
- 图表清单：每张图的变量、单位、domain、时间和输入文件。
- 核心结论：围绕用户目标，不扩写无关内容。
- 限制说明：例如参考数据缺失、domain 中心偏移或 L4 未完成。

### 诊断报告

用于验证未通过、图表生成失败或输出不满足目标时。必须包含：

- 问题现象。
- 涉及文件和 Artifact。
- 失败的验证 gate 或缺失条件。
- 建议回到哪个 WorkflowStep 修复。

### 快速摘要

用于用户只想快速了解结果时。可以短，但仍必须引用当前输出 Artifact 和验证状态。

## 写作原则

- 结论必须来自已验证数据、图表或工具结果。
- 不要把“程序运行完成”等同于“模拟任务成功”。
- 用户目标范围和计算扩展范围必须分开写。
- 若用户要求雷达 FDDA，同化是否成功必须单独说明。
- 若存在不确定性，用“限制”或“待确认”说明，不要写成成功结论。

## 报告 Artifact

使用 `generate_simulation_report` 生成 Markdown 报告 Artifact。调用时应传入用于报告的核心输出 Artifact ID，并尽量提供：

- `title`：报告标题。
- `summary_markdown`：围绕用户目标的摘要。
- `figure_artifact_ids_json`：已通过 `publish_artifact` 发布的图表 Artifact ID 数组。
- `findings_json`：关键发现 JSON array，每项可包含 `title`、`description`、`path`。
- `limitations_markdown`：限制说明，例如 L3 参考数据不足、domain 偏移或 L4 未完成。

如果 `execute_python` 生成了图表文件，必须先调用 `publish_artifact`。报告只接受图表 Artifact ID，并从 Artifact API 生成稳定链接，不接受裸图片路径。

## 最终回复

最终回复给用户时，简要说明：

- 报告保存位置。
- 生成了哪些图表或分析。
- 是否已经满足用户原始目标。
- 若没有完成，下一步应回到哪个步骤。
