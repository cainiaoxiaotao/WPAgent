# WRF 到 PALM 运行手册

本文描述从已有 WRF 输出推进到 WRF4PALM、PALMPY 和 PALM 的流程。

## 适用场景

当用户已经得到 WRF 结果，并希望继续做微尺度 PALM 模拟时，应使用本手册。

典型表达包括：

| 用户表达 | 含义 |
| --- | --- |
| 继续运行 PALM | 使用当前 WRF 结果作为上游输入。 |
| 生成 PALM 驱动 | 需要走 WRF4PALM 或 PALMPY。 |
| 做城市微尺度模拟 | 需要检查 GIS、静态驱动和动态驱动。 |

## 推荐提示词

```text
基于当前 SimulationCase 已完成的 WRF 结果，继续生成 PALM 所需的动态驱动和静态驱动。请不要重新运行 WRF；先检查已有 wrfout、GIS 建筑数据和目标 PALM 区域，再运行 WRF4PALM/PALMPY，最后进行 PALM smoke test。
```

## 应加载 Skill

| 阶段 | Skill |
| --- | --- |
| 上游产物确认 | `lifecycle-management`、`wrf-output-validation` |
| WRF 到 PALM 转换 | `wrf4palm-workflow`、`palmpy-workflow` |
| PALM 配置 | `palm-namelist-generation`、`palm-namelist-validation` |
| PALM 执行 | `palm-execution`、`palm-job-monitoring` |
| PALM 结果收集 | `palm-output-collection`、`palm-output-validation` |
| 失败处理 | `recovery-management` |

## 关键输入

| 输入 | 说明 |
| --- | --- |
| WRF 输出 | 必须来自已完成或已验证的 SoftwareRun。 |
| PALM 区域 | 应位于 WRF 最内层或可用高分辨率域内。 |
| GIS 建筑数据 | 用于生成 PALM 静态驱动。 |
| 投影信息 | 应根据模拟区域选择，不应固定成某一个城市的 UTM 分区。 |
| PALM namelist | 控制网格、模拟时长、输出间隔和物理设置。 |

## 成功判据

| 判据 | 说明 |
| --- | --- |
| 不重复运行 WRF | 如果上游 WRF 已满足要求，不能重新启动 WRF。 |
| driver 文件生成 | 动态驱动和静态驱动都应登记为 Artifact。 |
| PALM 配置可追踪 | PALM 配置应登记为 ConfigVersion。 |
| PALM smoke test 完成 | 至少能完成短时模拟并产生输出。 |

## 常见问题

| 问题 | 处理方向 |
| --- | --- |
| 又准备重新跑 WRF | 强制回到 Artifact 检查，确认已有 WRF 输出。 |
| 投影固定为某个 EPSG | 根据经纬度和区域自动判断投影。 |
| PALMPY 输入数据不清楚 | 先人工或工具列出所需输入，再运行转换。 |
| 文件版本混乱 | 所有 driver 和 namelist 都应有 ConfigVersion/Artifact 记录。 |
