# 追问策略

本文件用于判断规划前是否必须追问。追问的目标是补齐创建可靠 `SimulationCase` 和 `WorkflowStep` 所需的最小信息，而不是把用户变成配置专家。

## 必须追问的情况

以下信息缺失时，通常不要直接创建执行性 `WorkflowStep`：

- 模拟类型不明确：无法判断 WRF、PALM 还是 WRF-PALM 耦合。
- 目标区域缺失：不知道模拟哪里。
- 目标时间缺失：不知道模拟哪个时段。
- 目标目的缺失：不知道用户要分析什么问题。

如果用户只说“帮我跑 WRF”，应先追问区域、时间和目标，而不是立即创建完整执行计划。

## 可以默认但要说明的情况

以下信息可以在规划中作为待定项或采用默认建议，但要明确标注：

- 嵌套层数和分辨率。
- spin-up 时长。
- 物理参数化方案。
- 数据源选择。
- 输出变量和输出频率。
- 是否需要可视化和报告。

这些内容可以写入 `SimulationCase.metadata` 或 `WorkflowStep.description`，后续由对应 `WorkflowStep` 处理。

## 追问方式

一次最多问 3 个核心问题。优先使用用户能回答的语言：

- “你想模拟哪个区域？”
- “要模拟哪个时间段？”
- “主要想看什么结果，例如降水、风场、温度、城市热环境还是给 PALM 做驱动？”

不要一次性询问完整 namelist 参数、复杂物理方案或远程集群细节。

## 什么时候可以先建 SimulationCase

如果用户已经明确要启动一个模拟任务，但缺少少量参数，可以先创建 `SimulationCase` 记录需求，再把当前或下一 `WorkflowStep` 保持在 `simulation-planning` 或 `pending` 状态。

适合先建 `SimulationCase` 的情况：

- 用户已经明确 simulation_type。
- 用户给出至少一个目标区域或已有 `SimulationCase`。
- 用户表达了持续推进任务的意图。

不适合先建 `SimulationCase` 的情况：

- 用户只是在询问能力。
- 用户只是闲聊。
- 用户没有表达实际操作意图。

## 与其他文件的关系

- 追问前先按 [需求解析](requirement-analysis.md) 抽取已有信息。
- 信息足够后，进入 [SimulationCase 管理](case-management.md)。
- 创建 `WorkflowStep` 时，遵循 [WorkflowStep 创建与维护](plan-creation.md)。
