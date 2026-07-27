# 需求解析

本文件用于把用户自然语言需求整理成可创建 case 和 plan 的结构化信息。需要同时参考 [追问策略](clarification-policy.md)，判断哪些缺失信息必须先追问。

## 目标

识别用户要做的是 WRF、PALM、WRF-PALM 耦合，还是只是在询问能力。只有用户明确要求启动、配置或推进模拟任务时，才进入规划。

## 需要抽取的信息

优先抽取以下字段：

- `simulation_type`：`wrf`、`palm`、`wrf_to_palm`、`data_preparation`、`visualization` 或诊断类任务。
- `target_area`：用户关心的地理区域，例如城市、站点、经纬度框、行政区。
- `simulation_domain`：模式计算区域。它通常比 `target_area` 更大，用于边界缓冲、嵌套和物理过程发展。
- `domain_requirement`：供程序校验的结构化空间目标。用户指定中心点时使用 `mode=center`；只要求目标区域被覆盖时使用 `mode=coverage`。不得只把经纬度写进自然语言字段。
- `target_time`：用户关心的分析时段。
- `simulation_time`：模式实际运行时段，通常包含 spin-up。
- `objective`：模拟目的，例如天气过程复盘、风场评估、城市热环境、边界层结构、污染扩散、WRF 驱动 PALM。
- `resolution`：水平分辨率、嵌套层数、垂直层设置，如用户提供。
- `data_constraints`：已有数据、期望数据源、是否允许自动下载、是否有参考观测。
- `runtime_constraints`：计算平台、远程环境、时间成本、是否需要交互确认。
- `existing_context`：已有 project、case、plan、artifact、job 或历史经验。
- `hard_constraints`：用户明确要求且不能自动降级的内容，例如雷达融合、目标分辨率、目标时段、完整 WRF、WRF4PALM/PALM 后续用途。
- `success_criteria`：判断任务真正完成所需满足的条件，例如输出覆盖时段、domain、分辨率、变量集合、FDDA 日志确认观测读入。
- `forbidden_downgrades`：未经用户确认不得执行的降级，例如 FDDA 改普通 WRF、完整 WRF 改 WPS-only、1km 改 3km。

## 模拟类型判断

- 用户说“跑 WRF”“做一次 WRF 模拟”“启动 WRF”时，通常是 `wrf`。
- 用户说“跑 PALM”“做 LES”“城市街区大涡模拟”时，通常是 `palm`。
- 用户说“用 WRF 结果驱动 PALM”“区域降尺度到 PALM”“WRF 给 PALM 边界条件”时，是 `wrf_to_palm`。
- 用户只是问“你能跑 WRF 吗”“你有哪些 WRF 知识”时，不应创建 case 或 plan。
- 用户只要求准备输入数据时，使用 `data_preparation`。
- 用户只要求看已有结果或画图时，使用 `visualization`。

## 硬约束识别

以下表达必须记录为硬约束，并参考 [执行约束与禁止降级](execution-constraints.md) 写入 `SimulationCase.metadata`：

- 用户说“必须”“一定要”“不要省略”“完整运行”。
- 用户指定分辨率、domain、时间范围、输出变量或后续用途。
- 用户要求融合雷达数据、同化观测、使用 FDDA 或 obs nudging。
- 用户要求 WRF4PALM、PALM 驱动场或其它后续链路。

如果这些条件缺失或失败，不能自行改成更容易完成的任务。只能报告阻塞或询问用户是否接受降级。

## 输出给后续步骤的信息

完成需求解析后，应形成一段简洁的规划摘要，用于 [Case 管理](case-management.md) 和 [Plan 创建与维护](plan-creation.md)：

```json
{
  "simulation_type": "wrf",
  "target_area": "",
  "simulation_domain": "",
  "domain_requirement": {
    "target_domain": "d04",
    "mode": "center",
    "latitude": 30.54,
    "longitude": 104.31,
    "tolerance_km": 2
  },
  "target_time": "",
  "simulation_time": "",
  "objective": "",
  "known_constraints": [],
  "hard_constraints": [],
  "success_criteria": [],
  "forbidden_downgrades": [],
  "missing_required_info": [],
  "recommended_template": "wrf"
}
```

不需要把这个 JSON 原样回复给用户，但创建 `metadata_json` 和 `description` 时应使用其中的信息。
