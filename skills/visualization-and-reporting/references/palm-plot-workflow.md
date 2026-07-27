# PALM 绘图流程

本文件用于从当前 PALM 输出 Artifact 生成图表和分析结果。

## 输入来源

必须使用当前 `SimulationCase` 下的 `palm_output`、`palm_static_driver`、`palm_dynamic_driver` 或相关 PALM Artifact。不要凭旧 trial 名称猜路径。

## 开始前检查

1. 确认 PALM 输出文件存在且验证通过。
2. 确认图表覆盖用户指定街区、目标高度层和目标时段。
3. 确认变量单位和网格坐标含义。
4. 如果图表依赖 WRF 边界或动态驱动，确认对应 WRF 输出 Artifact 可追溯。

## 推荐图表

- 近地面风速和风向水平分布。
- 温度或位温水平分布。
- 建筑或街区剖面图。
- 垂直廓线和时间高度图。
- 湍流统计量，例如 TKE、通量或标准差。
- WRF 与 PALM 边界或目标区一致性图。

## 报告关注点

PALM 报告应说明：

- 使用的 static driver、dynamic driver 和 PALM 输出 Artifact。
- 目标区域是否覆盖用户关心的街区或点位。
- 输出时间是否覆盖用户目标时段。
- 微尺度结果和 WRF 背景场的关系。

## 不可接受做法

- 用 WRF 图替代 PALM 微尺度图。
- 未说明高度层就展示水平图。
- 未说明建筑、地形或下垫面数据来源。
- PALM 验证失败时生成正式成功报告。
