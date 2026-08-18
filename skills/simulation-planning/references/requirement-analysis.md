# 需求解析

本文件用于把用户自然语言需求整理成可创建 case 和 plan 的结构化信息。需要同时参考 [追问策略](clarification-policy.md)，判断哪些缺失信息必须先追问。

## 目标

识别用户要做的是 WRF、PALM、WRF-PALM 耦合，还是只是在询问能力。只有用户明确要求启动、配置或推进模拟任务时，才进入规划。

## 规划入口的必要信息

执行新的 WRF、PALM 或 WRF→PALM 模拟前，必须能够确定：

- 模拟类型。
- 目标区域。
- 目标时间的开始、结束和时区。
- 目标水平分辨率；如果用户不熟悉数值分辨率，也可以先获得用户明确说明的研究对象及其特征尺度，再由 Agent 提出建议并等待确认。

任一项缺失时，当前回复直接询问缺失项并停止规划。不要先读取其它参考文件、检索历史经验、检查输入数据、检查远程环境或创建生命周期对象。

区域覆盖范围不是水平分辨率。`100×100 km` 表示模拟区域大小，不能替代 WRF 的 `1 km` 等目标网格尺度；`1×1 km` 表示 PALM domain 大小，也不能替代 `10 m` 等目标网格尺度。输入 ERA5、WRF dynamic driver、GIS 栅格或历史配置的原始分辨率只能作为后续数据适配依据，不能被静默继承为用户目标。

## 需要抽取的信息

优先抽取以下字段：

- `simulation_type`：`wrf`、`palm`、`wrf_to_palm`、`data_preparation`、`visualization` 或诊断类任务。
- `target_area`：用户关心的地理区域，例如城市、站点、经纬度框、行政区。
- `simulation_domain`：模式计算区域。它通常比 `target_area` 更大，用于边界缓冲、嵌套和物理过程发展。
- `domain_requirement`：供程序校验的结构化空间目标。用户指定中心点时使用 `mode=center`；只要求目标区域被覆盖时使用 `mode=coverage`。不得只把经纬度写进自然语言字段。
- `target_time`：用户关心的分析时段。
- `target_timezone`：用户所述时段采用的时区。不得根据雷达、ERA5 或文件名时区反推用户意图。
- `simulation_time`：模式实际运行时段。默认与已确认的 `target_time` 相同；只有用户明确要求或确认后才增加 spin-up。
- `source_timezones`：各输入数据自身的时间基准，例如雷达文件名时区、ERA5 的 UTC。它只用于数据时间转换，不得改写 `target_time`。
- `objective`：模拟目的，例如天气过程复盘、风场评估、城市热环境、边界层结构、污染扩散、WRF 驱动 PALM。用户已明确要求执行某类模拟时，目标描述可以在后续细化，不要机械重复追问。
- `resolution`：用户要求的目标水平分辨率，或由用户明确研究对象及其特征尺度支持的待确认建议。仅有区域范围、输入数据网格或已有驱动网格时，该字段仍属于缺失。嵌套层数、网格数量、垂直层设置和时间步长由 Agent 后续规划，不属于用户必须填写的入口信息。
- `data_constraints`：已有数据、期望数据源、是否允许自动下载、是否有参考观测。
- `runtime_constraints`：计算平台、远程环境、时间成本、是否需要交互确认。
- `existing_context`：已有 project、case、plan、artifact、job 或历史经验。
- `hard_constraints`：用户明确要求且不能自动降级的内容，例如雷达融合、目标分辨率、目标时段、完整 WRF、WRF4PALM/PALM 后续用途。
- `success_criteria`：判断任务真正完成所需满足的条件，例如输出覆盖时段、domain、分辨率、变量集合、FDDA 日志确认观测读入。
- `forbidden_downgrades`：未经用户确认不得执行的降级，例如 FDDA 改普通 WRF、完整 WRF 改 WPS-only、1km 改 3km。
- `parameter_provenance`：关键参数的来源，取值为 `user_explicit`、`verified_data`、`derived` 或 `proposed`。
- `assumptions`：Agent 采用但尚待后续数据或配置校验的科学假设；不得伪装为用户要求，也不自动表示需要用户确认。

## 参数来源规则

- 当前用户输入是需求事实的首要来源。
- 当前文件、当前远程环境和当前生命周期记录只有经过工具检查后，才能作为已验证事实。
- 已有数据和产物的生成来源也必须来自用户明确说明、Artifact 或工具检查。不得根据文件用途猜测它由 PALMPY、WRF4PALM 或其它程序生成。
- 由中心点、范围、分辨率等计算出的参数必须标记为 `derived`，并保存计算依据。
- 历史经验、知识库、模板和成功案例只能提出 `proposed` 候选值。
- 不得从一个历史案例复制站点、时段、嵌套层数、spin-up、物理方案或远程文件路径。
- 用户只指定最内层分辨率时，不能把历史案例的嵌套层数写成用户硬约束；应交给 domain 设计阶段计算，并以 `derived` 或 `proposed` 记录依据和校验结果。
- 配置层面的技术参数由 Agent 自主确定。物理方案、嵌套结构、网格数量、垂向设置和时间步长应给出来源或选择依据，并交给后续校验；不得因为存在多个合理选项就阻塞规划。

## 时间规则

- 用户给出日期和时刻但未说明时区时，在执行前必须确认时区，或使用项目中已经明确配置且已向用户说明的默认时区。
- WRF、ERA5 和 `OBS_DOMAIN` 通常使用 UTC；雷达原始文件可能使用当地时间。两者必须分别记录和转换。
- 雷达源时间从当地时间转换为 UTC，只改变观测记录时间，不改变用户要求的模拟起止时刻。
- spin-up 是额外计算时段，不是从目标时段自动推导出的事实。用户未指定时，初始 `simulation_time` 与 `target_time` 相同；后续阶段只有在有明确科学依据且不违反用户硬约束时才提出调整，不要在规划入口机械追问。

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
    "target_domain": null,
    "mode": null,
    "latitude": null,
    "longitude": null,
    "extent_km": null,
    "tolerance_km": null
  },
  "target_time": "",
  "target_timezone": "",
  "simulation_time": "",
  "source_timezones": {},
  "objective": "",
  "known_constraints": [],
  "hard_constraints": [],
  "success_criteria": [],
  "forbidden_downgrades": [],
  "parameter_provenance": {},
  "assumptions": [],
  "missing_required_info": [],
  "recommended_template": "wrf"
}
```

不需要把这个 JSON 原样回复给用户，但创建 `metadata_json` 和 `description` 时应使用其中的信息。

形成用户可见方案前，应逐项回查原始需求：区域与中心点、开始和结束时刻、时区、模拟持续时间、目标分辨率、输出间隔、指定输入和禁止操作。在参数表、工作流描述和成功标准中重复出现的数值必须完全一致；不得把 smoke test 时长、历史案例时长或示例数值误写成正式模拟时长。
