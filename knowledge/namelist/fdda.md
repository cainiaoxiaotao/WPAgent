# FDDA 四维数据同化参数

基于 NCAR WRF 教程（Jimy Dudhia）整理。FDDA 通过在模式方程中添加松弛项，将模拟场逐步逼近分析场或观测。

## 两种方法

### grid_fdda = 1 — 格点分析 nudging
每个格点向时间插值的分析场松弛。适合**粗分辨率**（如 d01/d02）。

```
grid_fdda = 1, 0, 0, 0   仅 d01
```

- 需 `real.exe` 生成 `wrffdda_d01` 文件（由 `grid_fdda=1` 触发）
- 低频分析时建议 **不要在边界层内对温度做 3D nudging**
- 3.1 版起支持 `grid_sfdda=1`（地表 2D nudging），通过 `obsgrid.exe` 生成 `wrfsfdda_d01`
- 如果只用地表 nudging，设上层权重 `guv, gt, gq = 0`

### grid_fdda = 2 — 谱 nudging
仅对选定的**大尺度波数**做 nudging。适合长模拟，补偿低频侧边界误差。

```
grid_fdda = 2, 0, 0, 0
xwavenum  = 3
ywavenum  = 3
```

- 约束条件：`(domain size) / (wavenumber) ≈ 1000 km`
- 只 nudging u, v, theta, geopotential（不包含 q）
- 可用 `if_zfac_ph`, `k_zfac_ph`, `dk_zfac_ph` 控制垂直 ramp

### obs_nudge_opt = 1 — 观测 nudging（重点）
每个格点根据影响半径和时间窗口内的观测差异做加权平均松弛。适合**精细化网格 + 非定时观测**（如雷达、探空）。

```
obs_nudge_opt = 0, 0, 0, 1   仅 d04
```

## obs_nudge_opt 关键参数

### 基础控制

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_nudge_opt` | 逐域启用观测 nudging | `0, 0, 0, 1` |
| `fdda_start` | nudging 开始时间（小时） | `0.0` |
| `fdda_end` | nudging 结束时间（小时） | 等于 `run_hours` |
| `obs_ionf` | nudging 计算频率（时间步间隔） | `2` |

### 松弛系数

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_coef_wind` | 风速松弛系数 (s⁻¹) | `0.0006`（~30分钟e-folding） |
| `obs_nudge_wind` | 是否 nudging 风（0/1） | `1` |
| `obs_nudge_temp` | 是否 nudging 温度（0/1） | `0` |
| `obs_nudge_mois` | 是否 nudging 水汽（0/1） | `0` |

### 影响范围

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_rinxy` | 水平影响半径 (km) | `300.0` |
| `obs_rinsig` | 垂直影响半径 (sigma) | **`0.005`** 仅在观测所在 sigma 层同化 |
| `obs_twindo` | 时间窗口 (分钟) | `30.0` |

> 注意：`obs_rinsig` 默认值建议用 `0.005`（Dudhia 讲义标准值）。若用 `0.2` 会扩展垂直范围，可能引入高层误差。

### Ramping 控制（避免数值震荡）

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_idynin` | 动态初始化 ramping 标志 | `1` |
| `obs_dtramp` | ramping 时长（分钟） | `30.0` |

### 输出控制

| 参数 | 描述 | 推荐值 |
|------|------|--------|
| `obs_ipf_in4dob` | 输出 4D 同化增量到文件 | `.false.` |
| `obs_ipf_errob` | 输出观测误差到文件 | `.false.` |
| `obs_ipf_nudob` | 输出 nudging 强度到文件 | `.false.` |
| `max_obs` | 最多处理观测数 | `150` |

### 高级垂直权重（可选，可省略）

WRF `run/README.namelist` 中有以 `obsnudgezfullr1_*` 开头的参数集合，用于精细控制垂直影响函数（稳定/不稳定边界层、地表以上 ramp down 等）。
**默认值已合理，非必要时可省略。**

## OBS_DOMAIN 文件格式

观测 nudging 使用 **OBS_DOMAIN101** 文件，路径为 `config_dir/OBS_DOMAIN{domain}01`。

- 纯 ASCII 格式，按时间排序
- 每条记录：u, v, T, Q 在给定模型位置和时间的观测值
- 通过 `obsgrid.exe` 将 little_r 格式转换生成
- WPAgent 中使用 `prepare_radar_obsgrid` 工具自动生成

## 重要约束

1. **FDDA 含虚假源汇项** — 不要在目标域和时段内使用 FDDA 做科学研究分析。宜将 FDDA 域作为外层驱动域（如 d01/d02），内层自由发展。
2. **格点 nudging 和观测 nudging 可叠加使用** — 例如外层用 grid_fdda 约束大尺度，内层用 obs_nudge_opt 同化高频观测。
3. **WRF 编译时需开启观测 nudging** — 如果 WRF 编译时未设置 `obs_nudge` 选项，所有 `obs_*` 参数均不会被识别。

## 来源

NCAR WRF FDDA Tutorial — Jimy Dudhia (MMM/NCAR)
