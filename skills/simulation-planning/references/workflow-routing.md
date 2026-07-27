# Workflow 路由

本文件用于根据用户自然语言选择高层 workflow template 和下一步 `WorkflowStep`，不负责执行具体工具。

## WRF 新模拟

用户说“跑 WRF”“做一次 WRF 模拟”“模拟某次天气过程”时，通常选择 `template="wrf"`。

规划阶段需要确认或记录：

- 模拟目标区域和目标时间。
- 模式计算区域和模拟时间是否已知。
- 是否已有气象输入数据。
- 是否需要后续验证、可视化或报告。

标准下一步通常是 `data-preparation`。如果用户明确已有完整输入数据，可以在 `SimulationCase.metadata` 或下一步 `WorkflowStep.description` 中说明可直接进入 `wrf-namelist-generation`。

## PALM 新模拟

用户说“跑 PALM”“做大涡模拟”“做城市街区 LES”时，通常选择 `template="palm"`。

规划阶段需要判断 PALM 输入来源：

- 只需静态驱动：后续进入 `palmpy-workflow` 或 `palm-driver-generation`。
- 需要 WRF 动态边界：应使用 `wrf_to_palm` 流程或明确前置 WRF 输出要求。
- 用户已有 PALM driver：记录 artifact，后续可进入 `palm-namelist-generation`。

## WRF 驱动 PALM

用户说“用 WRF 结果驱动 PALM”“WRF-PALM 耦合”“区域降尺度到 PALM”时，选择 `template="wrf_to_palm"`。

关键约束：

- WRF 输出必须先完成收集和验证，才能进入 WRF4PALM。
- WRF4PALM dynamic driver 由 `wrf4palm-workflow` 处理。
- PALMPY static driver 由 `palmpy-workflow` 处理。

不要在 planning `WorkflowStep` 承诺已经执行 WRF、WRF4PALM 或 PALM。

## 非完整模拟任务

- 用户只要求准备数据：使用 `template="data_preparation"`。
- 用户只要求诊断 WRF：使用 `template="wrf_diagnosis"`。
- 用户只要求诊断 PALM：使用 `template="palm_diagnosis"`。
- 用户只要求看结果、画图或写报告：使用 `template="visualization"`。
- 用户已有 WRF／PALM 结果，要求评价、改进、调参或重新优化：使用 `template="optimization"`。

## 模拟后的优化路由

标准 WRF、PALM 和 WRF→PALM 流程在最终模型输出验证后进入 `simulation-optimization`。该步骤负责场景化科学审阅、补充验证和优化方案，不替代前面的 L1～L4 验证。

- 用户接受当前结果时，完成该步骤并继续可视化、报告和经验沉淀。
- 用户确认重跑时，由 `simulation-optimization` 追加新的配置、校验、执行、收集、验证和前后对比步骤。
- WRF→PALM 工作流只在最终 PALM 输出验证后执行整体优化审阅；中途 WRF 输出若不适合驱动 PALM，仍由 `wrf-output-validation` 阻断并处理。

## 输出要求

规划回复只说明：

1. 已创建或复用的 `SimulationCase`。
2. 已规划的 workflow template。
3. 高层 `WorkflowStep` 列表或下一步 `WorkflowStep`。
4. 仍缺失的信息。

不要把工作流写成逐条工具调用脚本；具体执行由各 `WorkflowStep` 对应的 Skill 负责。
