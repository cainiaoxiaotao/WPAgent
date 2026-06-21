# PALM 辐射与微物理参数

## 辐射参数

### radiation_scheme
- **namelist**: `&radiation_parameters`
- **类型**: character
- **默认**: `'rrtmg'`

| 值 | 说明 |
|----|------|
| `'rrtmg'` | RRTMG 快速辐射传输模型。宽频带方案，含气溶胶和云效应。**推荐真实模拟**。需编译 RRTMG 库。 |
| `'clear-sky'` | 晴空辐射。适合理想化研究。 |
| `'constant'` | 恒定辐射强迫。仅理想化测试。 |

### RTM (Radiative Transfer Model)
城市冠层内辐射传输（建筑间多次反射 + 植被冠层辐射交换）。
- 自动激活（当启用 USM 且有建筑时）
- RTM v3.0 处理：直接太阳辐射、天空散射辐射、表面反射辐射、长波热辐射、植被冠层 SW/LW 交换

### 反照率

由 vegetation_type 自动设置，可手动通过 `albedo_type` 覆盖：

| 场景 | 默认反照率 |
|------|-----------|
| 城市/郊区 | 5 |
| 乡村 | 2 |
| 沿海 | 1 |
| 山地 | 8 |
| 沙漠 | 11 |

## 云微物理

### cloud_physics
- **类型**: logical
- **默认**: `.F.`
- **说明**: 是否启用云微物理

### cloud_scheme
- **类型**: character
- **默认**: `'sgs'`

| 值 | 说明 |
|----|------|
| `'sgs'` | 次网格尺度凝结（默认）。简单凝结/蒸发，无降水。适合风廓线研究。 |
| `'bulk'` | Bulk 微物理。类似 WRF WSM6 级别，含降水 (rain/snow/graupel) 和冰相。 |
| `'particle'` | 粒子基微物理 (Lagrangian)。逐滴/冰晶解析。计算极其昂贵，仅学术研究。 |

**注意**: 风廓线验证（仅关注风速风向）不需要启用云微物理。城市热岛/湿对流研究需要。

## 来源

PALM Trac Wiki: radiation_parameters, microphysics, WPAgent V1 知识库
