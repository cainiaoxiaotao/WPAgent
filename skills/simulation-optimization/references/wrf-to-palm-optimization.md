# WRF→PALM 优化

本文件用于主对象为 `WRF_TO_PALM` 的优化。它关注 WRF 结果作为 PALM 驱动是否合格，以及 WRF4PALM、PALMPY 和 PALM 之间的链路一致性。

## 链路对象

WRF→PALM 优化不是简单地“优化 WRF”或“优化 PALM”，而是判断误差出现在链路哪一段：

- WRF 输出：目标时段、domain、变量、垂直层、物理合理性和同化状态。
- WRF4PALM 输入：WRF 文件列表、时间覆盖、坐标、高度基准和变量映射。
- dynamic driver：边界变量、时间插值、空间范围、垂直覆盖和文件元数据。
- PALMPY static driver：投影、地形、建筑、下垫面和 PALM 网格匹配。
- PALM namelist：domain、driver 引用、边界条件、时间设置和输出。
- PALM 输出：是否能反映 WRF 背景趋势并产生合理微尺度结构。

## 归因顺序

出现 PALM 结果不满意时，按顺序排查：

1. PALM 输出是否完整、可读、时间正确。
2. PALM namelist 是否实际使用正确 static／dynamic driver。
3. static driver 是否覆盖目标区域，投影和地物字段是否合格。
4. dynamic driver 是否覆盖 PALM 时空范围，变量和边界是否连续。
5. WRF 输出是否覆盖目标时段和区域，目标 domain 是否合理。
6. WRF 本身是否需要优化。

只有前四项证据显示链路无问题，才把 PALM 问题上溯为 WRF 优化问题。

## 评价指标

- WRF→dynamic driver：时间覆盖、边界连续性、变量完整性、垂直覆盖。
- static driver→PALM：投影一致、网格对齐、建筑和 surface fraction 合法。
- dynamic driver→PALM：PALM 边界随时间变化是否跟随 WRF 背景。
- PALM→研究目标：近地面风、湍流、热环境或污染扩散指标。

不能用 WRF 的 ERA5 偏差直接证明 PALM 微尺度结果更好。也不能用 PALM 内部湍流增强直接证明 WRF 驱动更好。

## Candidate 类型

- `driver_repair_candidate`：修正 static／dynamic driver 问题，主要是工程和链路一致性。
- `palm_response_candidate`：driver 不变，只测试 PALM 配置对微尺度过程的影响。
- `wrf_driver_candidate`：重新运行 WRF 以改善 PALM 驱动，成本高，必须有证据支持。
- `chain_budget_candidate`：调整时间窗、输出频率、spin-up 或小区域，判断正式复跑价值。

## 需要加载的 Skill 链

- static driver 问题：加载 `palmpy-workflow`。
- dynamic driver 问题：加载 `wrf4palm-workflow`。
- PALM 配置问题：加载 `palm-namelist-generation`、`palm-namelist-validation`。
- PALM 运行和输出问题：加载 `palm-execution`、`palm-output-validation`。
- WRF 驱动问题：加载 WRF 相关 Skill，但必须先说明为什么不是 PALM 或 driver 问题。
- 失败恢复：加载 `recovery-management`。

## 策略选择

WRF→PALM 链路优化优先使用诊断和单 Candidate。贝叶斯优化只有在链路已经稳定、参数空间清晰、运行预算允许时才使用；否则会把 driver 错误、PALM 配置错误和 WRF 物理误差混成一个不可解释的黑盒问题。
