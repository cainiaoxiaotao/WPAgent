# PALM 优化

本文件只用于主对象为 `PALM` 的优化。PALM 优化关注城市微尺度 LES 的物理响应、driver 一致性和输出是否回答研究目标。

## PALM 优化对象

PALM 优化主要面向微尺度结构和 LES 过程：

- static driver：地形、建筑、高度、土地利用、surface fraction、植被、水体和材料类型。
- dynamic driver：WRF4PALM 生成的边界和初始驱动、时间覆盖、变量完整性、插值和高度基准。
- PALM namelist：domain、网格、时间、输出、湍流、辐射、LSM、边界条件、初始化和数值稳定设置。
- 运行预算：spin-up、输出频率、模拟时长、小区域或短时段低成本 Candidate。
- 结果诊断：街区风、湍流强度、垂直运动、温度结构、热舒适、污染扩散或过程演化。

## 常见评价目标

- 城市风环境：近地面风速、通风廊道、建筑尾流、湍流强度。
- 热环境：`theta`、地表热响应、RRTMG／LSM 过程、热舒适代理指标。
- 驱动一致性：PALM 边界随时间变化是否继承 WRF 背景趋势。
- 工程闭环：PALM 能否稳定运行并产生目标输出。
- 过程诊断：低成本 Candidate 是否产生可解释的微尺度响应。

如果只有模式内部指标，通常只能支持 `sensitivity_or_process`，不能直接声明“更准确”。需要独立观测时，应使用站点、雷达、通量塔、遥感或用户提供数据。

## 参数调整原则

- 不要为了制造变化而随意改 PALM 参数。每个参数必须有物理机制和证伪条件。
- static driver 问题优先修数据和分类，不优先改 namelist 掩盖。
- dynamic driver 问题优先回到 WRF4PALM 链路，不直接修改 PALM 输出文件。
- LSM、RRTMG、边界条件和热通量参数之间可能互相约束；改前必须确认 PALM 版本和当前配置允许。
- smoke test 通过只代表工程可运行，不代表科学优化完成。
- 低成本 Candidate 如果只缩短时间或只延长时间，通常不能证明结果更优。

## PALM Candidate 需要加载的 Skill 链

按实际修改选择：

- 修改 PALM namelist：加载 `palm-namelist-generation`、`palm-namelist-validation`、`palm-execution`、`palm-output-validation`。
- 修改 static driver：加载 `palmpy-workflow`，然后重新验收 static driver，再进入 PALM namelist 和执行链。
- 修改 dynamic driver：加载 `wrf4palm-workflow`，然后重新验收 dynamic driver，再进入 PALM namelist 和执行链。
- 运行或 driver 失败：加载 `recovery-management`。

## 可用优化策略

- 单 Candidate：适合明确问题，例如输出时间不足、driver 已修复、某个静态字段错误。
- 低成本 Candidate：适合先检查某个 PALM 参数或 driver 修正是否会产生响应。
- 敏感性筛选：适合建筑高度、粗糙度、下垫面类别、输出时间、初始化或边界设置等多个因素不明确。
- 贝叶斯优化：可以用于 PALM，但成本高，必须先缩小参数空间，通常结合低成本短时段或小区域运行。
- 多目标优化：适合风环境和热环境目标冲突时。

## 禁止事项

- 不把 PALM 单次随机湍流波动当成确定性改善。
- 不用 30 分钟小区域 Candidate 直接替代 3 小时正式 Baseline。
- 不在没有独立证据时接受 Candidate 为最终更优结果。
- 不因为 PALM 出错就重新跑 WRF，除非证据显示 WRF 驱动本身不合格。
- 不覆盖 Baseline 输出和 driver Artifact。
