# PALM 验证门控

本文件用于 PALM 输出的 L1/L2/L3/L4 分级验证、质量门控和进入场景化优化或诊断 `WorkflowStep` 的判断。

## 工具

- `validate_palm_output`：PALM 输出验证。
- `validate_palm_era5`：PALM 与 ERA5 或参考数据比较。
- `validate_output`：统一验证入口（如当前 runtime 暴露）。
- `inspect_palm_output`：检查 PALM NetCDF 变量、维度和属性。
- `check_guard`：检查 NaN、日志、变量物理范围。
- `check_requirement`：检查输出时间间隔和变量需求。

## L1：数据完整性

检查项：

- PALM 输出文件存在、非空、可读。
- 关键变量存在，符合用户目标，例如风、温度、湍流统计量、地表或建筑相关变量。
- 时间维度覆盖目标时段。
- 没有全 NaN、全零或损坏变量。
- RUN_CONTROL 和 PALM 日志没有未处理错误。

L1 不通过时，不继续 L2/L3，加载 `recovery-management` 进行恢复路由。

## L2：物理合理性

检查项：

- 风速、温度、湍流量处于合理范围。
- 垂直廓线符合边界层基本结构。
- 建筑和地表相关变量不应出现明显非物理值。
- 输出频率和时段满足用户分析目标。

L2 结果可分为 plausible / questionable / implausible。`implausible` 阻断后续流程。

## L3：交叉验证

常见模式：

- `check_type="palm_vs_wrf"`：PALM 与驱动它的 WRF 输出对比。
- `check_type="era5"`：PALM 与 ERA5 或大尺度参考数据对比，仅适用于尺度匹配的诊断。
- `check_type="custom"`：用户自定义观测或分析脚本。

PALM vs WRF 时应注意尺度差异。PALM 是 LES，高频局地波动不应机械要求逐点等于 WRF；重点检查边界、背景场和统计量是否一致。

## L4：用户自定义验证

用于登记当前 PALM 研究场景特有的验证，例如街区通风、热舒适、污染物分布、湍流统计收敛、风机尾流或指定观测对比。先明确目标、变量、时空范围、参考数据和方法，再使用 `validate_output(level=4, stage="palm")` 保存证据。

## 结果处理

- 验证通过：进入 `simulation-optimization`，完成场景化科学审阅后再决定是否进入可视化或 Candidate 迭代。
- 数据完整性失败：进入 `palm-output-collection` 或加载 `recovery-management`，视原因决定。
- 物理不合理或交叉验证偏差过大：加载 `recovery-management` 进行恢复路由。
- 参考数据不足：记录缺失信息，不要声称完成完整 L3。
