# WRF 雷达 FDDA 跨阶段流程

本文件用于用户明确要求“融合雷达数据”“雷达同化”“CDWL 同化”“把雷达数据加入 WRF”时的跨阶段工作流规划。

雷达 FDDA 不是普通 WRF 的附加说明，而是一条跨越 data-preparation、wrf-namelist-generation、wrf-namelist-validation、wrf-execution、wrf-output-validation 的连续流程。用户提出雷达融合后，不得自动降级为非 FDDA WRF。

## 相关文件

执行本流程时，按阶段读取或参考以下文件：

- 数据准备 Skill：[data-preparation/SKILL.md](../../data-preparation/SKILL.md)
- 雷达数据说明：[data-preparation/references/radar-data.md](../../data-preparation/references/radar-data.md)
- WRF namelist 生成 Skill：[wrf-namelist-generation/SKILL.md](../../wrf-namelist-generation/SKILL.md)
- WRF namelist 校验 Skill：[wrf-namelist-validation/SKILL.md](../../wrf-namelist-validation/SKILL.md)
- WRF 执行 Skill：[wrf-execution/SKILL.md](../../wrf-execution/SKILL.md)
- WRF 输出验证门控：[wrf-output-validation/references/validation-gates.md](../../wrf-output-validation/references/validation-gates.md)
- FDDA 参数知识：[knowledge/namelist/fdda.md](../../../knowledge/namelist/fdda.md)
- 雷达工具实现：[agent/tools/radar/tools.py](../../../agent/tools/radar/tools.py)
- OBS_DOMAIN 工具实现：[agent/tools/obsgrid/tools.py](../../../agent/tools/obsgrid/tools.py)
- WRF 工具实现：[agent/tools/wrf/tools.py](../../../agent/tools/wrf/tools.py)
- 雷达数据处理底层实现：[app/data_sources/handlers/radar/](../../../app/data_sources/handlers/radar/)

## 本地与远程边界

雷达 FDDA 的数据处理默认在 WPAgent 本地环境完成，不要把雷达转换代码、Python 脚本或临时处理程序上传到远程服务器执行。

本地处理包括：

- 读取用户提供的雷达 CSV / PPI 原始数据。
- 调用 `register_radar_source`，实现位置：[agent/tools/radar/tools.py](../../../agent/tools/radar/tools.py)。
- 调用 `convert_radar_to_obs`，实现位置：[agent/tools/radar/tools.py](../../../agent/tools/radar/tools.py)。
- 调用 `prepare_radar_obsgrid` 或由 `run_wrf` 间接调用该逻辑，生成 `OBS_DOMAIN*`，实现位置：[agent/tools/obsgrid/tools.py](../../../agent/tools/obsgrid/tools.py)。
- 使用本地底层模块处理 CDWL、little_r、OBS_DOMAIN 和气压插值，位置：[app/data_sources/handlers/radar/](../../../app/data_sources/handlers/radar/)。

远程服务器只负责数值模式运行和必要文件放置：

- WPS：生成本次 `met_em`。
- WRF：在 `runs/{software_run_id}/wrf` 中运行 `real.exe` 和 `wrf.exe`。
- 远程只接收本次运行需要的 `namelist.input`、`namelist.wps`、`OBS_DOMAIN*` 和 WRF 运行文件。

禁止行为：

- 不要使用 `ssh_execute` 在远程服务器上临时编写雷达转换 Python 脚本。
- 不要把 [agent/tools/radar/tools.py](../../../agent/tools/radar/tools.py)、[agent/tools/obsgrid/tools.py](../../../agent/tools/obsgrid/tools.py) 或底层处理模块上传到远程运行。
- 不要在远程目录中手工伪造 `.obs` 或 `OBS_DOMAIN*`。
- 不要绕过标准工具链直接拼接 FDDA 输入文件。

## 总体时序

标准时序如下：

```text
确认用户要融合雷达数据
→ 本地调用 register_radar_source 注册雷达数据源
→ 先跨当前案例、当前对话、当前项目和其它项目查找可复用 radar_obs / little_r .obs
→ 若没有可复用 .obs，再本地调用 convert_radar_to_obs 转换雷达 CSV / PPI 为 little_r .obs
→ 生成启用 obs nudging 的 namelist.input
→ 校验 namelist 和 FDDA 数据条件
→ 调用 run_wrf(mode="real")
   → WPS 生成 met_em
   → 本地根据 met_em + .obs 生成 OBS_DOMAIN*
   → 上传 OBS_DOMAIN* 到本次远程 runs/{software_run_id}/wrf
   → real.exe
   → wrf.exe
   → 检查 WRF 日志确认观测被读入
→ 收集本次输出
→ 验证输出是否满足用户的时间、分辨率、domain 和雷达融合目标
```

`OBS_DOMAIN*` 依赖本次 WPS 生成的 `met_em`，所以不能要求 data-preparation 在 WPS 之前就完成最终 `OBS_DOMAIN*`。data-preparation 的核心产物是可追踪的雷达 `.obs` 和元数据；`run_wrf` 会在 WPS 后、real.exe 前完成 `OBS_DOMAIN*` 准备。

## 阶段 1：需求识别

当用户出现以下表达时，必须进入 FDDA 路径：

- 融合雷达数据
- 雷达同化
- CDWL 同化
- lidar / wind profiler assimilation
- 把雷达风场加入 WRF
- 利用雷达观测改进 WRF 风场

进入 FDDA 路径后，必须记录以下约束：

- 雷达数据必须参与 WRF 运行，而不只是后处理验证。
- 如果缺少关键数据或参数，当前流程应 blocked / failed，并向用户说明缺失项。
- 不允许自动改成普通 WRF 运行。

## 阶段 2：雷达数据准备

在 data-preparation 阶段完成：

1. 确认雷达原始数据路径存在，不能杜撰路径。
2. 使用 `register_radar_source` 登记数据源并读取全部站点清单、位置、文件数量和源时间范围。工具实现见 [agent/tools/radar/tools.py](../../../agent/tools/radar/tools.py)。
3. 按当前案例的实际空间范围、已确认 UTC 时段和用户明确站点选择筛选站点。多站点根目录不得默认选择第一个子目录，也不得从历史案例指定“主站点”。
4. 调用 `convert_radar_to_obs` 前，先查找已有可复用 `radar_obs` / `.obs` Artifact。查找顺序为当前 `SimulationCase`、当前 `Conversation` 的其它案例、当前 `Project` 的其它对话、其它 `Project`。只有原始数据源、站点集合、UTC 时间覆盖、空间覆盖、转换参数和同化用途均满足当前需求时，才能复用；复用后必须关联为当前 `SimulationCase` Artifact。不能复用 `OBS_DOMAIN*`，它依赖本次 WRF 网格和本次 `met_em`。
5. 找不到可复用 `.obs` 时，使用 `convert_radar_to_obs` 将筛选后的原始 CSV / PPI 转换为 little_r `.obs`。多站点输入使用 `station_ids`、`domain_bbox`、`source_timezone` 和 UTC `time_start/time_end`。工具实现见 [agent/tools/radar/tools.py](../../../agent/tools/radar/tools.py)。
6. 检查整体及各站点 `.obs` 覆盖时间是否满足用户要求。
7. 检查观测高度、风速、风向或 u/v 分量是否足够支撑目标同化。
8. 将 `.obs`、metadata、时间覆盖、站点信息登记为当前 `SimulationCase` 的 Artifact。

`convert_radar_to_obs` 是没有可复用 `.obs` 时的 FDDA 数据准备门控工具。只有当它返回 `status="ok"` 且 `coverage.ok=true` 时，才能认为新生成的 `.obs` 已满足当前案例要求。公共目录、历史运行或其他案例下已有的 `radar_*.obs` 不能自动替代本次转换产物；只有完成复用核对并登记到当前案例后，历史 `.obs` 才能作为当前 FDDA 输入。若转换失败或覆盖不足，当前步骤保持 blocked，并转入 `recovery-management`。

雷达文件名时区只用于把观测时间转换到 WRF 使用的 UTC，不得据此改变用户
给出的模拟时间。用户时区未确认时应先澄清；spin-up 未经用户确认时不得扩展
模拟时段或触发额外 ERA5 下载。

雷达数据准备必须在本地完成。除非用户明确要求上传原始雷达文件，否则不要把原始 CSV、转换脚本或中间处理代码上传到远程服务器。

data-preparation 完成时，必须能回答：

- 雷达源路径是什么。
- 生成的 `.obs` 文件在哪里。
- 观测覆盖哪些时间。
- 观测站点和高度层是否有效。
- 目标 FDDA domain 是哪个。
- 是否还缺少生成 `OBS_DOMAIN*` 所需的信息。

## 阶段 3：FDDA namelist 生成

在 [wrf-namelist-generation/SKILL.md](../../wrf-namelist-generation/SKILL.md) 阶段完成。FDDA 参数参考 [knowledge/namelist/fdda.md](../../../knowledge/namelist/fdda.md)。

1. 根据当前案例实际 domain 设计选择同化 domain。雷达/CDWL 风廓线通常作用于目标精细网格；不要从历史案例推断 domain 数量，也不要默认对所有 domain 启用。
2. 设置 `obs_nudge_opt`。数组长度必须等于当前案例实际 `max_dom`，只在已确认的目标 domain 上设置为 1：

```text
obs_nudge_opt = {按当前 domain 顺序生成；目标 domain 为 1，其余为 0}
```

3. 设置同化时段：

```text
fdda_start = {每个 domain 的同化开始分钟；数组长度等于 max_dom}
fdda_end   = {每个 domain 的同化结束分钟；数组长度等于 max_dom}
```

`fdda_start` 和 `fdda_end` 的单位都是分钟。目标 domain 的结束值应按
“已确认同化结束 UTC 时刻减去已确认模拟起始 UTC 时刻”的总分钟数计算，
不能写成小时数或秒数。

4. 对雷达风场，默认 nudging 风，不默认 nudging 温度和水汽：

```text
obs_nudge_wind = {目标 domain 为 1，其余为 0}
obs_coef_wind  = {目标 domain 使用有依据的系数，其余为 0}
obs_nudge_temp = {只有当前观测包含温度且任务明确需要时才启用}
obs_nudge_mois = {只有当前观测包含水汽且任务明确需要时才启用}
```

5. 设置影响半径和时间窗口：

```text
obs_rinxy  = {每个 domain 的有依据影响半径；未启用 domain 为 0}
obs_rinsig = 0.1
obs_twindo = {每个 domain 的时间半窗口，单位小时}
obs_ionf   = {每个 domain 的 nudging 计算频率}
max_obs    = {依据当前观测数量和目标 WRF 版本确定}
```

`obs_twindo` 的单位是小时，表示观测生效时间窗的半宽；30 分钟必须写为
`0.5`，不能写为 `30.0`。标记为逐 domain 的参数必须显式提供
`max_dom` 个值，即使只在一个目标 domain 启用，也不要依赖 WRF 对缺失数组项的默认值或继承行为。
`obs_rinxy` 必须依据当前雷达代表性和 domain 尺度确定，不能把任何历史案例值
当成通用默认值。`obs_rinsig` 是单值，而且官方详细指南指出当前
WRF 实现不使用它，不得通过调整它声称改变了垂直同化范围。

6. 设置 `&time_control` 中的观测输入检查参数。参数名必须与单位一致：

```text
auxinput11_interval_s = {将 check_interval_seconds 按 max_dom 显式展开}
auxinput11_end_h      = {将每个 domain 的 assimilation_end_hours 按 max_dom 显式展开}
```

不得把 `1800` 秒写成 `auxinput11_interval = 1800`。如果选择不带单位后缀的
`auxinput11_interval`，必须遵循目标 WRF 版本指南和模板，不能自行解释其单位。

7. 只有同化在模拟结束前停止时才配置动态初始化退坡：

```text
obs_idynin = 1
obs_dtramp = {signed_ramp_minutes}
```

如果同化持续到模拟结束，默认使用 `obs_idynin = 0`、`obs_dtramp = 0.0`。
`obs_dtramp` 的正负含义必须查目标版本指南后确定。

8. 如果用户要求调试同化增量，可开启 `obs_ipf_*` 输出；否则默认不应把这些调试输出当成核心结果。参数是否受支持以远程目标构建的 Registry、README 或实际 namelist 解析为准。

## 阶段 4：namelist 校验

在 [wrf-namelist-validation/SKILL.md](../../wrf-namelist-validation/SKILL.md) 阶段检查：

- `obs_nudge_opt` 与目标 domain 一致。
- `obs_nudge_wind` 已对目标 domain 启用。
- `fdda_start` / `fdda_end` 使用分钟，并覆盖计划同化时段。
- `obs_twindo` 按小时设置；30 分钟应为 `0.5`，不能误写为 `30.0`。
- 所有逐 domain 的 FDDA 参数长度与 `max_dom` 一致，不依赖嵌套域回退。
- `max_obs`、`obs_rinsig`、`obs_idynin`、`obs_dtramp` 和 `obs_ipf_*` 保持单值。
- `auxinput11_end_h` 使用小时，不能直接复制以分钟表示的 `fdda_end`。
- `auxinput11_interval_s` 与 `auxinput11_interval` 没有被混用，也没有把秒数写入无 `_s` 后缀的参数。
- 启用温度或水汽 nudging 时，同时提供正值 `obs_coef_temp` 或 `obs_coef_mois`。
- data-preparation 已提供 `.obs` 文件或已有有效 `OBS_DOMAIN*`。
- 如果只有 `.obs` 没有 `OBS_DOMAIN*`，不能判定失败；这是正常状态，因为 `OBS_DOMAIN*` 要等本次 WPS 生成 `met_em` 后才能创建。
- 如果 `.obs` 和 `OBS_DOMAIN*` 都没有，则不能进入 wrf-execution。

## 阶段 5：WRF 执行

标准执行必须使用 `run_wrf(mode="real")`，工具实现见 [agent/tools/wrf/tools.py](../../../agent/tools/wrf/tools.py)。不要用 `ssh_execute` 手动拼接 WPS、real.exe 和 wrf.exe。

`run_wrf` 在 FDDA 场景中的标准内部顺序是：

```text
上传 namelist.wps
→ 运行 geogrid.exe / ungrib.exe / metgrid.exe
→ 得到本次 met_em
→ 本地根据 SoftwareRun 输入 Artifact 中的 .obs 和本次 met_em 生成 OBS_DOMAIN*
→ 校验 OBS_DOMAIN*
→ 上传 namelist.input 和 OBS_DOMAIN* 到 runs/{software_run_id}/wrf
→ 运行 real.exe
→ 运行 wrf.exe
→ 检查日志中的观测读入记录
```

如果 `run_wrf` 返回 `stage="fdda_prepare"`，优先检查：

- `run_wrf(input_artifact_ids=[...])` 是否绑定了雷达 `.obs` Artifact。
- `.obs` 是否能解析出有效报告。
- `met_em` 是否覆盖目标 domain 和目标时段。
- 站点高度、观测高度是否超出 `met_em` 垂直范围。
- `prepare_radar_obsgrid` 的 `pressure_interp` 错误。工具实现见 [agent/tools/obsgrid/tools.py](../../../agent/tools/obsgrid/tools.py)。

如果 `run_wrf` 返回 `stage="fdda_verify"`，优先检查：

- `OBS_DOMAIN*` 是否上传到 `runs/{software_run_id}/wrf`。
- `namelist.input` 中目标 domain 的 `obs_nudge_opt` 是否为 1。
- WRF 是否编译支持 obs nudging。
- `rsl.out.0000` 或 `rsl.error.0000` 中是否出现有效观测数量。

## 阶段 6：成功判定

雷达 FDDA 任务成功至少需要满足：

- 用户要求的 WRF 输出文件已经生成。
- 输出覆盖用户要求的时间范围、domain 和分辨率。
- FDDA namelist 参数启用在正确 domain。
- `OBS_DOMAIN*` 文件由本次 `.obs` 和本次 `met_em` 生成。
- WRF 日志确认观测被读入。
- 输出已收集到本地 Artifact。
- 本次远程 `runs/{software_run_id}` 已按策略清理或保留。

以下情况不能报告成功：

- 只生成了 WPS `met_em`。
- 只生成了普通 WRF 输出，但没有启用雷达 FDDA。
- 只把雷达数据用于后处理验证，没有参与 WRF。
- `OBS_DOMAIN*` 生成失败后自动改跑非 FDDA。
- 用户要求的目标分辨率或时段没有完整输出。

## 故障处理原则

- 缺雷达源文件：回到 data-preparation。
- `.obs` 生成失败：检查雷达 CSV 格式、站点元数据和时间字段。
- `OBS_DOMAIN*` 生成失败：检查 `met_em`、气压插值、观测高度和目标 domain。
- `real.exe` 失败：检查 namelist FDDA 参数、OBS_DOMAIN 格式、domain 数量和时间范围。
- `wrf.exe` 未读入观测：检查 WRF 编译选项、`obs_nudge_opt`、OBS_DOMAIN 位置和 rsl 日志。
- FDDA 导致数值不稳定：优先调整 `obs_coef_wind`、`obs_rinxy`、`obs_rinsig`、`obs_twindo` 或 ramping，不得直接关闭 FDDA 并声称完成。
