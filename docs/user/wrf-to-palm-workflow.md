# WRF→PALM 工作流

WRF→PALM 工作流用于把 WRF 中尺度输出转换为 PALM 微尺度模拟所需的动态驱动，并结合 GIS 数据生成 PALM 输入，最终运行 PALM。

## 适用场景

- 已完成 WRF 模拟，希望继续做 PALM。
- 需要 WRF 提供 PALM 边界和初始条件。
- 需要在城市局地范围开展 LES。
- 需要验证 WRF 输出是否足够支撑 PALM。

## 总体链路

```text
WRF output
→ WRF output validation
→ WRF4PALM dynamic driver
→ PALMPY / static driver preparation
→ PALM namelist
→ PALM run
→ PALM validation
→ report and experience
```

## 推荐提示词

```text
基于当前 SimulationCase 已完成并通过 L1/L2 验证的 WRF 输出，继续推进 WRF→PALM 流程。请先检查 WRF 输出是否满足 PALM 驱动要求，再生成 WRF4PALM dynamic driver、PALMPY/PALM 输入和 static driver，然后运行 5 分钟 PALM smoke test，完成输出收集和验证。
```

如果只想先检查可行性：

```text
先不要运行 PALM。请检查当前 WRF 输出是否足以生成 PALM dynamic driver，并列出缺失项、风险和下一步。
```

## WRF 输出要求

进入 WRF→PALM 前，WRF 输出应满足：

- 目标时间段完整。
- WRF domain 覆盖 PALM 区域。
- 必要变量存在。
- 输出间隔满足 PALM 驱动需求。
- L1／L2 验证通过。
- 如果用户要求 FDDA，应说明 FDDA 是否实际参与运行。

文件名注意：

远程 Linux 文件名可能包含冒号：

```text
wrfout_d01_2026-05-22_06:00:00
```

下载到 Windows 后可能变成：

```text
wrfout_d01_2026-05-22_06_00_00
```

查找本地文件必须读取 Artifact 真实路径，不要按远程文件名猜。

## WRF4PALM

WRF4PALM 负责把 WRF 输出转换为 PALM dynamic driver。

检查点：

- WRF 输出路径来自 Artifact。
- 时间覆盖 PALM 所需时段。
- 变量完整。
- PALM 区域在 WRF domain 内。
- 输出 dynamic driver 已保存并登记。

失败时，先判断是 WRF 输出问题还是 WRF4PALM 配置问题，不要直接重跑 WRF。

## PALMPY 和 static driver

PALMPY／static driver 处理通常涉及：

- 建筑数据。
- 地形数据。
- 土地利用。
- 投影转换。
- PALM 网格。

投影不能固定写死，应根据区域和输入数据判断。例如成都和北京可能使用不同 UTM 分区或其它投影策略。

## PALM smoke test

推荐先运行 5 分钟 smoke test。目标是确认：

- dynamic driver 能被 PALM 使用。
- static driver 和 namelist 能匹配。
- `palmrun` 能启动。
- 输出能收集。
- 验证工具能读取结果。

smoke test 通过后，再决定是否扩大到 30 分钟、1 小时或正式时长。

## 常见失败

| 阶段 | 现象 | 优先检查 |
|---|---|---|
| WRF 输出检查 | 找不到 wrfout | Artifact 路径、文件名冒号转换。 |
| WRF4PALM | dynamic driver 失败 | WRF 变量、时间覆盖、区域覆盖。 |
| PALMPY | static driver 失败 | GIS 路径、投影、建筑字段。 |
| PALM namelist | 配置校验失败 | 网格、时间步长、输出设置。 |
| PALM 执行 | palmrun 失败 | PALM 环境、配置标识、JOBS 目录。 |
| 输出收集 | 本地没有结果 | SoftwareRun 状态、下载工具和 Artifact。 |

## 成功标准

一次 WRF→PALM smoke test 完成应满足：

- WRF 输出已作为输入 Artifact 被识别。
- dynamic driver 已生成。
- static driver 已生成。
- PALM 配置已生成并校验。
- PALM 运行完成。
- PALM 输出已下载并登记 Artifact。
- L1／L2 验证通过。
- 报告说明当前只是 smoke test 还是正式结果。

## 下一步

smoke test 通过后，通常继续：

1. 扩展 PALM 时长或区域。
2. 完成正式 PALM 运行。
3. 生成正式图表和报告。
4. 进入 [优化工作流](optimization-workflow.md)。
5. 写入经验，沉淀可复用 WRF→PALM 链路配置。
