# FDDA 四维数据同化参数

基于 NCAR WRF 教程（Jimy Dudhia）整理。FDDA 通过在模式方程中添加松弛项，将模拟场逐步逼近分析场或观测。

## 两种方法

### grid_fdda = 1 — 格点分析 nudging
每个格点向时间插值的分析场松弛。适合**粗分辨率**（如 d01/d02）。

`grid_fdda` 是逐 domain 数组。数组长度等于当前 `max_dom`；只在当前案例
确认需要分析 nudging 的 domain 上设为 1，其余为 0。

- 需 `real.exe` 生成 `wrffdda_d01` 文件（由 `grid_fdda=1` 触发）
- 低频分析时建议 **不要在边界层内对温度做 3D nudging**
- 3.1 版起支持 `grid_sfdda=1`（地表 2D nudging），通过 `obsgrid.exe` 生成 `wrfsfdda_d01`
- 如果只用地表 nudging，设上层权重 `guv, gt, gq = 0`

### grid_fdda = 2 — 谱 nudging
仅对选定的**大尺度波数**做 nudging。适合长模拟，补偿低频侧边界误差。

`grid_fdda=2` 只写入当前案例确认使用谱 nudging 的 domain。`xwavenum` 和
`ywavenum` 必须依据当前 domain 尺度计算，不能复制历史案例值。

- 约束条件：`(domain size) / (wavenumber) ≈ 1000 km`
- 只 nudging u, v, theta, geopotential（不包含 q）
- 可用 `if_zfac_ph`, `k_zfac_ph`, `dk_zfac_ph` 控制垂直 ramp

### obs_nudge_opt = 1 — 观测 nudging（重点）
每个格点根据影响半径和时间窗口内的观测差异做加权平均松弛。适合**精细化网格 + 非定时观测**（如雷达、探空）。

`obs_nudge_opt` 是逐 domain 数组。数组长度等于当前 `max_dom`；只在当前
观测覆盖且已确认的目标 domain 上设为 1。

## obs_nudge_opt 关键参数

### 基础控制

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_nudge_opt` | 逐域启用观测 nudging | 当前目标 domain 为 1，其余为 0；数组长度等于 `max_dom` |
| `fdda_start` | nudging 开始时间（分钟，逐 domain） | 根据当前同化起点计算；数组长度等于 `max_dom` |
| `fdda_end` | nudging 结束时间（分钟，逐 domain） | 目标域等于计划同化结束时刻相对模拟起点的分钟数 |
| `obs_ionf` | nudging 计算频率（时间步间隔，逐 domain） | 依据当前时间步和目标 WRF 版本确定；数组长度等于 `max_dom` |
| `max_obs` | 任一时间窗内允许使用的最大观测数（单值） | `150000`，并依据实际观测量确认 |

`fdda_start` 和 `fdda_end` 不是小时，也不是秒。模拟 3 小时并在全时段
同化时，目标 domain 的 `fdda_end` 应写为 `180.0`。官方详细指南还指出，
`fdda_start` 在部分实现中可能不起作用，因此非零开始时刻必须结合目标
WRF 构建的 `README.obs_fdda` 和运行日志验证，不能仅凭 namelist 宣称生效。

### 松弛系数

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_coef_wind` | 风速松弛系数 (s⁻¹，逐 domain) | `0.0006, 0.0006, 0.0006, 0.0006`（约 30 分钟 e-folding） |
| `obs_nudge_wind` | 是否 nudging 风（0/1，逐 domain） | `0, 0, 0, 1` |
| `obs_nudge_temp` | 是否 nudging 温度（0/1，逐 domain） | `0, 0, 0, 0` |
| `obs_nudge_mois` | 是否 nudging 水汽（0/1，逐 domain） | `0, 0, 0, 0` |

### 影响范围

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_rinxy` | 水平影响半径（km，逐 domain） | 必须依据观测代表性、domain 尺度和研究目标设置；官方示例常见 `240.0` |
| `obs_rinsig` | 历史遗留的垂直影响半径参数（单值） | 官方详细指南指出当前 WRF 实现不使用该参数，不得把它作为有效调优旋钮 |
| `obs_twindo` | 观测生效时间窗半宽（小时，逐 domain） | `0.5, 0.5, 0.5, 0.5`（30 分钟） |

> `obs_twindo` 的单位是小时。30 分钟必须写为 `0.5`，写成 `30.0`
> 会变成 30 小时半窗口。逐 domain 参数必须显式提供 `max_dom` 个值，
> 不要依赖 WRF 对嵌套域缺失项的默认值或继承行为。

### Ramping 控制（避免数值震荡）

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_idynin` | 动态初始化 ramping 标志（单值） | 只有同化在模拟结束前停止时才设为 `1` |
| `obs_dtramp` | ramping 时长（分钟，单值） | `obs_idynin=1` 时按方案设置；否则为 `0.0` |

`obs_dtramp` 的正负会影响退坡期间是否继续使用新观测，不能把 `30.0`
当作所有 FDDA 模拟的固定默认值。若同化持续到模拟结束，通常不需要动态
初始化退坡；若同化提前结束，则必须依据目标版本指南明确
`obs_idynin`、`obs_dtramp` 和 `fdda_end` 的组合。

### 输出控制

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_ipf_in4dob` | 输出 4D 同化增量到文件 | `.false.` |
| `obs_ipf_errob` | 输出观测误差到文件 | `.false.` |
| `obs_ipf_nudob` | 输出 nudging 强度到文件 | `.false.` |
| `max_obs` | 最多处理观测数 | `150000` |

`obs_ipf_*` 是诊断开关。标准 WRF 文档和示例包含这些参数，但定制分支或
非标准构建可能不同。是否保留必须以远程目标构建的 Registry、
`README.obs_fdda` 或 namelist 解析结果为准，不能把某次运行经验推广成
所有 WRF 4.x 的通用结论。

### 高级垂直权重（可选，可省略）

WRF `run/README.namelist` 中有以 `obsnudgezfullr1_*` 开头的参数集合，用于精细控制垂直影响函数（稳定/不稳定边界层、地表以上 ramp down 等）。
**默认值已合理，非必要时可省略。**

## OBS_DOMAIN 文件格式

观测 nudging 在 WRF 实际运行目录读取 `OBS_DOMAIN101`、`OBS_DOMAIN201`、
`OBS_DOMAIN301`、`OBS_DOMAIN401` 等文件，分别对应 d01、d02、d03、d04。
不得把 `OBS_DOMAIN{domain}01` 当作可直接替换的字面模板。

- 纯 ASCII 格式，按时间排序
- 每条记录：u, v, T, Q 在给定模型位置和时间的观测值
- 通过 `obsgrid.exe` 将 little_r 格式转换生成
- OBSGRID 可能按时次产生多个文件；WRF 运行前必须按时间顺序合并为目标
  domain 的单个 `OBS_DOMAINd01` 文件
- WPAgent 中使用 `prepare_radar_obsgrid` 工具自动生成

## 重要约束

1. **FDDA 会改变模式演变** — 可以分析同化结果，但必须明确它是受观测约束的分析场，不能把同化窗口内结果冒充为完全自由预报。是否在内层使用取决于研究目标。
2. **格点 nudging 和观测 nudging 可叠加使用** — 例如外层用 grid_fdda 约束大尺度，内层用 obs_nudge_opt 同化高频观测。
3. **以目标构建为准** — 标准 WRF 通过 namelist 启用观测 nudging，不得虚构“编译时开启 obs_nudge”的前置条件。定制构建的参数支持情况应通过 Registry、README 和实际解析结果确认。
4. **逐 domain 参数长度必须等于 `max_dom`** — 包括 `obs_nudge_opt`、`fdda_start`、`fdda_end`、`obs_nudge_wind`、`obs_coef_wind`、`obs_nudge_temp`、`obs_nudge_mois`、`obs_rinxy`、`obs_twindo` 和 `obs_ionf`。
5. **单值参数不能按 domain 展开** — `max_obs`、`obs_rinsig`、`obs_idynin`、`obs_dtramp`、`obs_npfi`、`obs_prt_max` 和 `obs_ipf_*` 只写一个值。
6. **时间控制参数单位不同** — `fdda_end` 是分钟，`auxinput11_end_h` 是小时。不得直接复制数值。`auxinput11_interval_s` 才以秒为单位；若使用 `auxinput11_interval`，不得把秒数写入该参数。
7. **时间控制参数必须使用整数** — `auxinput11_interval`、
   `auxinput11_interval_s` 和 `auxinput11_end_h` 是整数数组。3 小时必须写
   `auxinput11_end_h=3`，不能写 `3.0`；4 分钟必须写
   `auxinput11_interval=4`，不能按“时间步次数”解释。
8. **解析位置不等于参数不受支持** — `real.exe` 的 `Maybe here?` 只表示
   namelist 解析器发现问题的附近位置。先查目标构建的 Registry 和
   `README.obs_fdda`；若参数存在，应检查整数／浮点字面量、数组长度和单位，
   不得直接删除 FDDA 必需参数。

## 来源

- [WRF Users Guide：Observational Nudging](https://www2.mmm.ucar.edu/wrf/users/wrf_users_guide/build/html/running_wrf.html#observational-nudging)
- NCAR WRF FDDA Tutorial — Jimy Dudhia (MMM/NCAR)
