# 物理方案组合约束

## 必须配对的方案

### PBL → SFCLAY

| bl_pbl_physics | 必须配 sf_sfclay_physics |
|---------------|--------------------------|
| 1 (YSU) | 1 (MM5) |
| 2 (MYJ) | 2 (MYJ) |
| 3 (MYNN2) | 1 (MM5) 或 3 |
| 4 (MYNN3) | 1 (MM5) 或 3 |
| 5 (QNSE) | 1 (MM5) |
| 6 (GFS) | 1 (MM5) |

### CU → RAD (辐射相互作用)

积云方案会影响辐射。部分方案需要与之兼容：
- cu_physics=0 (无积云): 任何辐射都可用
- cu_physics=1 (Kain-Fritsch): 常用，兼容性好
- cu_physics=2 (Betts-Miller-Janjic): 需要指定对流触发

## 推荐组合

### 通用基准 (default)
- mp_physics = 6 (WSM6)
- cu_physics = 0 或 1
- ra_lw_physics = 4 (RRTMG)
- ra_sw_physics = 4 (RRTMG)
- bl_pbl_physics = 2 (MYJ) 或 1 (YSU)
- sf_sfclay_physics = 2 (MYJ) 或 1 (MM5)
- sf_surface_physics = 2 (Noah)

### 城市区域 (成都这类)
- bl_pbl_physics = 1 (YSU) — 垂直混合强
- sf_sfclay_physics = 1 (MM5)
- sf_surface_physics = 2 (Noah)
- sf_urban_physics = 1 (单层城市冠层)

### 稳定层结（冬季夜间）
- bl_pbl_physics = 2 (MYJ) — 更保守
- sf_sfclay_physics = 2 (MYJ)

## 来源

WRF Physics Guide, WRF Namelist Best Practices
