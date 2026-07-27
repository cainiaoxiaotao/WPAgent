# WRF 验证门控

本文件用于 WRF 输出的 L1/L2/L3/L4 分级验证、质量门控和进入后续 PALM、可视化或报告 `WorkflowStep` 的判断。

## 工具

- `validate_output`：统一验证入口，支持 L1/L2/L3/L4。
- `inspect_wrfout`：检查 wrfout 变量、维度和属性。
- `extract_metrics`：提取基础统计指标。
- `check_guard`：检查 NaN、CFL、物理范围等 guard。
- `check_requirement`：检查用户需求契约是否满足。

## L1：数据完整性

目标是确认 WRF 输出文件可读、变量齐全、时间覆盖合理。

检查项：

- wrfout 文件存在、非空、可用 xarray 打开。
- 时间维度连续且覆盖 `SimulationCase` 的模拟时段。
- 关键变量存在，例如 T2、U10、V10、PBLH、RAINC、RAINNC、PH、PHB、T、QVAPOR。
- 变量不是全 NaN、全零或明显损坏。
- rsl 日志中没有未处理的 FATAL、CFL 爆炸或异常终止。
- 输出文件属于当前 `SoftwareRun` 的归档目录，不能来自旧远程目录或其它 `SimulationCase`。

L1 不通过时，不继续 L2/L3，加载 `recovery-management` 进行恢复路由。

## 用户需求覆盖 Gate

目标是判断本次输出是否满足用户真正想要的结果。

必须检查：

- 时间范围：输出时间必须覆盖用户要求的起止时间和输出频率。
- 空间分辨率：必须存在用户要求的目标分辨率或目标 domain。
- 空间范围：目标区域必须被目标 domain 覆盖。
- 变量集合：后续分析、可视化、PALM 或 WRF4PALM 所需变量必须存在。
- 模型链路：如果用户要求完整 WRF、WRF4PALM 或 PALM，不得把 WPS 中间结果当成最终成功。
- 雷达融合：如果用户要求融合雷达数据，必须确认 FDDA / obs nudging 被启用且观测被 WRF 读入。

任一用户核心需求未满足时，验证结果应为 failed 或 incomplete，而不是 succeeded。

## 本次运行一致性 Gate

检查当前验证对象是否与当前生命周期一致：

- `project_id`、`conversation_id`、`simulation_case_id`、`software_run_id` 一致。
- 本地归档目录来自当前 `collect_wrf_outputs`。
- 远程来源目录来自当前 `SoftwareRun`。
- `wrfout`、`rsl.*`、`namelist.input` 的时间戳和路径不应指向旧运行。
- Artifact 已登记，并能追溯到当前 `WorkflowStep` 或 `SoftwareRun`。

如果一致性无法确认，应先回到 `wrf-output-collection` 或加载 `recovery-management`，不要继续 L2/L3。

## FDDA Gate

当用户要求雷达融合、CDWL 同化或 namelist 中启用 `obs_nudge_opt` 时，必须检查：

- 雷达 `.obs` 已登记为当前 `SimulationCase` 的数据 Artifact。
- `OBS_DOMAIN*` 文件由本次 `run_wrf` 根据本次 `met_em` 和 `.obs` 生成，并通过格式校验。
- `namelist.input` 含 FDDA / obs nudging 相关参数。
- WRF 日志确认观测被读入，例如出现有效站点数量或 obs nudging 读入记录。
- 输出时间范围覆盖雷达观测目标时段。

如果观测文件缺失、WRF 未读入观测或日志无法确认观测进入模型，不得声称雷达融合成功。

## L2：物理合理性

目标是判断结果是否违反基本物理常识。

常见检查：

- T2：区域和季节允许范围内，通常不应出现极端非物理值。
- 10m 风速：不应出现大范围异常超高风速。
- 降水：非负，累积量随时间不应反向跳变。
- PBLH：应为正值，时空变化不应完全异常。
- 三维场：温度、湿度、风场垂直廓线不应出现大面积 NaN 或突变。

L2 可返回 plausible / questionable / implausible。`implausible` 阻断后续流程；`questionable` 需要记录并视用户目标判断是否继续。

## L3：交叉验证

目标是与外部参考数据或观测对比。

常见模式：

- `check_type="era5"`：WRF vs ERA5。
- `check_type="radar"`：WRF vs 雷达风廓线。
- `check_type="custom"`：用户自定义观测或分析脚本结果。

WRF vs ERA5 时，不应只比较表面场。若目标包含风场或边界层过程，应尽量包含：

- surface_temperature
- surface_wind
- wind_profiles

### 尺度一致性 Gate

L3 的结论必须区分“模拟结果错误”和“验证方法不成立”。当 WRF 输出与参考数据水平分辨率差异显著时，不能把直接误差阈值失败等同于 WRF 模拟失败。

执行规则：

- ERA5 更适合验证 WRF 外层 domain 或大尺度背景场；用户目标是 1 km 细网格时，不要默认用 ERA5 直接判定 d04 失败。
- 如果存在多个 WRF domain，优先选择与 ERA5 分辨率最接近的 domain 做 ERA5 L3 对比，例如 27 km ERA5 对 27 km d01。
- 如果必须评价高分辨率 domain，应先说明采用的尺度处理方法：将 WRF 聚合到参考数据代表尺度、将参考数据插值后仅作为辅助背景、或改用站点/雷达观测做主验证。
- 对 1 km 城市细网格，雷达、站点、剖面或用户定义 L4 专项验证通常比 ERA5 直接对比更有解释力。
- 如果 `validate_output(level=3)` 返回 `status="incomplete"` 且 `plausibility.scale_mismatch > 0`，下一步不是重跑 WRF，而是补做匹配尺度验证。

推荐处理顺序：

1. 先检查当前本地归档中有哪些 `wrfout_d01/d02/d03/d04` 文件。
2. ERA5 L3 优先选最接近 ERA5 分辨率的 domain。
3. 用户关心最内层 1 km 时，使用雷达/站点/L4 验证作为目标 domain 的主要证据。
4. 如果必须和 ERA5 比较 1 km 输出，先生成聚合后的诊断结果，并在报告中写清楚“这是代表尺度比较，不是逐点精度验证”。

缺少参考数据时，记录缺失原因并回到 data-preparation，不要声称已完成完整 L3。

## L4：用户自定义验证

目标是覆盖用户提出的任务特定验证，不把 WPAgent 限死在固定的 L1/L2/L3 框架里。

触发条件：

- 用户明确要求专项验证，例如热岛强度、指定站点时间序列、风向一致性、边界层日变化、有无 FDDA 对比、特定变量阈值、目标区平均量或 PALM 驱动适用性。
- 当前 `SimulationCase.metadata.success_criteria` 中包含 L1/L2/L3 不能直接覆盖的成功标准。
- 前序验证发现了需要专项确认的现象，例如 domain 中心偏移、局地风场异常或雷达同化影响不明显。

执行要求：

- L4 不替代 L1/L2/L3。除非用户明确只要求专项检查，否则必须先完成基础验证。
- 先写清楚 `validation_goal`、所需变量、空间范围、时间范围、参考数据和判定标准。
- 优先使用已下载到本地的当前 `SoftwareRun` 输出 Artifact，不得混用旧案例或旧运行目录。
- 如果需要额外参考数据，应先确认数据是否已登记为 Artifact；缺失时将当前步骤设为 `blocked`，并说明需要回到 data-preparation 补齐什么。
- 如果需要自定义分析脚本，脚本输出应保存为 JSON，再用 `validate_output(level=4)` 登记验证报告。
- L4 结果必须形成 validation Artifact，metadata 中至少包含 `validation_goal`、`method`、`passed`、`evidence_files` 或 `results_file`。

L4 结论：

- `succeeded`：专项目标明确通过，并有证据文件或可复现检查结果。
- `incomplete`：能完成部分检查，但缺变量、缺时间段、缺参考数据或证据不足。
- `failed`：专项目标明确未满足。
- `blocked`：缺少必要输入或外部条件，无法判断。

如果 L4 是用户硬性成功标准，则 L4 未通过时不能把 `SimulationCase` 标记为 completed。

## WRF→PALM 门控

WRF 输出用于 WRF4PALM 前，必须至少完成：

1. L1 数据完整性验证。
2. L2 物理合理性验证。
3. 与 ERA5、雷达或用户指定参考数据的 L3 适用性检查。

如果用户指定了 L4 专项验证，还必须完成对应 L4。

任一关键 gate 不通过时，不进入 `wrf4palm-workflow`，应进入诊断或补齐数据。

## 结果处理

- 验证通过：WRF 独立模拟进入 `simulation-optimization`；WRF→PALM 中间结果进入 `palm-driver-generation`。
- 验证失败：记录失败 gate、变量、文件路径和建议诊断方向。
- 参考数据不足：进入 data-preparation，而不是跳过 L3。
- L4 缺少证据：将当前 `WorkflowStep` 设为 `blocked`，不要用文字报告冒充完成。
