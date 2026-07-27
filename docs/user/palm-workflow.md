# PALM 工作流

PALM 用于大涡模拟，适合城市街区风环境、热环境、湍流结构、边界层过程和微尺度扩散研究。WPAgent 可以运行短时 smoke test，也可以在输入准备充分后运行正式 PALM 案例。

## 适用场景

- 运行 PALM smoke test。
- 使用建筑、地形、土地利用等 GIS 数据生成 static driver。
- 基于 WRF dynamic driver 运行 PALM。
- 查看 PALM 输出、图表和报告。
- 对 PALM 结果做验证或优化。

## 用户需要提供什么

| 信息 | 示例 | 说明 |
|---|---|---|
| 区域 | 成都某中心区域 | PALM 区域通常小于 WRF d04。 |
| 网格 | `dx=10m`、`nx=400`、`ny=400` | 如果不确定，可让 WPAgent 先建议。 |
| 模拟时长 | `5 分钟 smoke test`、`30 分钟测试` | 先短后长更稳。 |
| GIS 数据 | `data/sources/gis/...` | 用于 static driver。 |
| dynamic driver | 来自 WRF4PALM | WRF→PALM 时需要。 |
| 输出目标 | 风场、温度、湍流、报告 | 决定后续验证和绘图。 |

## 推荐提示词

单独 PALM smoke test：

```text
请基于当前配置运行一个 PALM smoke test，模拟 5 分钟，使用已有 GIS 数据生成 static driver，检查 namelist、palmrun、输出收集和 L1/L2 验证是否能打通。先不要扩大区域和时长。
```

基于 WRF 结果继续 PALM：

```text
基于当前 SimulationCase 已完成的 WRF 输出，继续准备 PALM 输入，生成 static driver 和 dynamic driver，运行一个 5 分钟 PALM smoke test，并完成输出收集和验证。
```

## 标准阶段

| 阶段 | WPAgent 应做什么 | 成功标志 |
|---|---|---|
| 规划 | 确认 PALM 区域、网格、时长和目标。 | 目标和约束明确。 |
| static driver | 处理 GIS、投影、建筑、地形等输入。 | static driver 文件存在并覆盖目标网格。 |
| dynamic driver | 如需 WRF 驱动，使用 WRF4PALM 生成。 | dynamic driver 覆盖 PALM 时段和边界。 |
| namelist | 生成 PALM 配置。 | 配置文件保存为 ConfigVersion。 |
| 校验 | 检查网格、时间步长、输出频率和输入文件。 | 配置校验通过。 |
| 执行 | 调用 `palmrun`。 | 作业启动并正常结束。 |
| 监控 | 读取 PALM 日志和输出。 | 没有 fatal 错误。 |
| 收集 | 下载输出并登记 Artifact。 | PALM 输出 Artifact 可用。 |
| 验证 | 检查输出完整性和物理合理性。 | L1／L2 通过。 |
| 报告 | 生成图表和报告。 | 报告 Artifact 可打开。 |

## Smoke Test

smoke test 是 PALM 链路测试，不是正式科学结论。建议设置：

- 时间短，例如 5 分钟。
- 区域小。
- 输出频率适中。
- 优先确认配置、driver、运行、下载和验证链路。

smoke test 通过后，再逐步扩大：

```text
请基于刚才通过的 PALM smoke test，评估是否可以扩大到 30 分钟模拟。先说明需要改变哪些配置和风险，不要直接运行。
```

## GIS 和投影

PALM static driver 常依赖 GIS 数据。注意：

- 建筑数据、地形和土地利用必须覆盖 PALM 区域。
- 投影应根据研究区域选择，不应固定使用某一个 EPSG。
- 如果用户提供的数据已经是目标投影，应先识别再决定是否重投影。
- 处理结果应保存为 Artifact 或可追踪工作文件。

## 成功标准

PALM 主流程完成应满足：

- static driver 和必要输入文件存在。
- PALM 配置校验通过。
- `palmrun` 正常结束。
- 输出文件已下载并登记 Artifact。
- L1／L2 验证通过。
- 如果用户要求报告，报告和图表 Artifact 已生成。

## 常见失败

| 现象 | 常见原因 | 应先检查 |
|---|---|---|
| static driver 生成失败 | GIS 缺失、投影错误、建筑字段不匹配。 | GIS 路径、投影、字段名。 |
| PALMPY 失败 | 输入目录、配置版本或依赖环境问题。 | PALMPY 配置和日志。 |
| palmrun 启动失败 | PALM 环境、配置标识或作业脚本问题。 | `palmrun_path`、`.palm.config`、JOBS 目录。 |
| 输出缺失 | 运行时间太短、输出频率错误或作业失败。 | PALM 日志和输出目录。 |

## 下一步

PALM smoke test 通过后，可以选择：

1. 扩大区域或时长。
2. 完成正式 PALM 运行。
3. 进入 [优化工作流](optimization-workflow.md)。
4. 进行经验沉淀，记录可复用配置和排错经验。
