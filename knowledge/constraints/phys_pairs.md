# 物理方案配对约束 — 硬性规则

违反以下配对规则可能导致模型崩溃或物理结果异常。

## 规则 1：PBL 与 Surface Layer 强制配对

| bl_pbl_physics | 方案名 | 必须配对的 sf_sfclay_physics |
|:--------------:|:------:|:---------------------------:|
| 1 | YSU | 1 (MM5) 或 91 |
| 2 | MYJ | **2 (MYJ)** |
| 3 | GFS (NMM only) | 3 |
| 4 | QNSE-EDMF | 4 |
| 5 | MYNN2 | 1, 2, 5 或 91 |
| 6 | MYNN3 | 1, 2, 5 或 91 |
| 7 | ACM2 | 1, 7 或 91 |
| 8 | BouLac | 1, 2 或 91 |
| 9 | UW | 1, 2 或 91 |
| 10 | TEMF | 10 |
| 11 | Shin-Hong | 1 或 91 |
| 12 | GBM | 1 或 91 |
| 99 | MRF | 1 或 91 |

常见错误：bl_pbl_physics=2 (MYJ) + sf_sfclay_physics=1 (MM5) → **不配对，模型可能不稳定**

**来源**: [NCAR Physics Tutorial (Jimy Dudhia)](https://www2.mmm.ucar.edu/wrf/users/tutorial/presentation_pdfs/202001/dudhia_physics.pdf), [WRF Physics Suites Page](https://www2.mmm.ucar.edu/wrf/site/documentation/physics_suites.html)

## 规则 2：积云参数化适用分辨率

```
cu_physics != 0  →  仅在 dx >= 5km 时使用
cu_physics = 0   →  dx < 5km 时必须设为 0
```

| 域分辨率 | cu_physics 推荐 |
|:--------:|:---------------:|
| dx >= 10km | 1 (Kain-Fritsch) 或 2 (BMJ) |
| 5km <= dx < 10km | 1 或 0（取决于应用） |
| dx < 5km | **必须为 0** |

原因：积云参数化假设对流发生在次网格尺度，当 dx<5km 时对流可被显式解析。

**来源**: [WRF Namelist Best Practices](https://waipangsze.github.io/2023/04/30/WRF_namelist_input_Best_Practices/), WRF Physics Guide

## 规则 3：城市冠层方案的前提

```
sf_urban_physics = 1 或 2  →  必须使用 Noah LSM (sf_surface_physics=2)
```

sf_urban_physics 需要 Noah LSM 提供的土壤/地表变量。

**来源**: WRF User's Guide, Urban Physics Section

## 规则 4：辐射方案调用间隔

```
radt 推荐值（分钟）：
  dx >= 10km:  radt = 30
  dx < 10km:   radt = 15 或更小
```

所有域 radt 可以不同，但通常设为一致。

## 规则 5：推荐组合速查

### 城市区域（成都、北京等）
```
bl_pbl_physics    = 1  (YSU)      — 垂直混合强，适合城市热岛
sf_sfclay_physics = 1  (MM5)      — 与 YSU 配对
sf_surface_physics = 2  (Noah)    — Noah LSM
sf_urban_physics  = 1             — 单层城市冠层
```

### 稳定层结（冬季夜间、弱风）
```
bl_pbl_physics    = 2  (MYJ)      — 混合保守
sf_sfclay_physics = 2  (MYJ)      — 与 MYJ 配对
sf_surface_physics = 2  (Noah)
```

### 通用基准
```
mp_physics        = 6  (WSM6)
ra_lw_physics     = 4  (RRTMG)
ra_sw_physics     = 4  (RRTMG)
```

**来源**: NCAR Official Physics Suites, [WRF Physics Guide](https://www2.mmm.ucar.edu/wrf/users/tutorial/presentation_pdfs/202001/dudhia_physics.pdf)
