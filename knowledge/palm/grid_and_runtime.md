# PALM 网格与运行时参数

## 网格参数

| 参数 | 规则 | 置信度 |
|------|------|--------|
| dx/dy | 城市模拟 2-10m，区域 10-50m。必须 ≤ 父 WRF 域 dx。 | 高 |
| nz | 城市 40-60 层，区域 60-80 层。域高度至少 2 倍 PBL 高度 (~2km)。 | 中 |
| dz | 近地面建议 dz=dx/2 以解析地表湍流。默认 10m。 | 中 |

## 时间参数

| 参数 | 规则 | 置信度 |
|------|------|--------|
| dt | PALM 自动计算。CFL 约束：dt < dx/u_max。典型 0.1-1.0s。 | 高 |
| dt_data_output | 数据输出间隔 60-300s。风廓线验证建议 ≤60s 以匹配 ERA5 逐时数据。 | 高 |
| end_time | 至少 1h spin-up + 分析时长。典型 3-6h。 | 中 |

## Smoke test 运行门控

新的 PALM 区域、新的 static/dynamic driver 或刚修复过的 PALMPY/WRF4PALM 链路，不应直接提交正式长时段模拟。先生成独立 smoke test ConfigVersion：

- `end_time = 300 s`，即 5 分钟。
- `dt_data_output = 60 s`、`dt_data_output_av = 60 s`、`dt_dots = 60 s`、`dt_dopr = 60 s`。
- 保持正式模拟的 `nx/ny/nz/dx/dy/dz`、中心点、static driver、dynamic driver 和主要物理开关不变。
- 成功标准是 PALM 进入 time-stepping、正常结束、生成可读 NetCDF，并在本地收集到约 5 个输出时次。
- smoke test 只证明链路可运行，不替代用户要求的正式模拟时长。

## 物理开关

| 参数 | 规则 |
|------|------|
| constant_flux_layer | 必须 `.T.`（除非 DNS）。启用 MO 相似理论计算地表通量。 |
| soil_temperature | 默认 300.15K 均匀或 8 层分布。可从动态输入文件读取。 |
| soil_moisture | 默认 0.30 m³/m³（8 层均匀）。可从动态输入文件读取。 |
| deep_soil_temperature | 默认 300.0K。若动态输入文件提供，从最深层取值。 |

## 场景预设

### 城市高分辨率 (dx=2-5m)
- surface_type: 'netcdf'
- radiation_scheme: 'rrtmg'
- cloud_physics: .F.
- nz: 40, dz: 10.0
- constant_flux_layer: .T.
- **说明**: 静态文件含建筑/铺装/植被。典型 PALM-4U 配置。

### 城市郊区 (dx=10m)
- vegetation_type: 3 (short grass)
- soil_type: 3 (medium-fine)
- surface_type: 'vegetation'
- radiation_scheme: 'rrtmg'
- cloud_physics: .F.
- nz: 40, dz: 10.0

### 乡村 (dx≥10m)
- vegetation_type: 2 (crops, mixed farming)
- soil_type: 4 (fine)
- surface_type: 'vegetation'
- radiation_scheme: 'rrtmg'
- nz: 50, dz: 10.0

## 来源

PALM Trac Wiki, WPAgent V1 知识库
