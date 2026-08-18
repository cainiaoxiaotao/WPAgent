# 物理参数说明

## 辐射

| 参数 | 说明 | 推荐值 |
|------|------|--------|
| ra_lw_physics | 长波辐射方案 | 4 (RRTMG) |
| ra_sw_physics | 短波辐射方案 | 4 (RRTMG) |
| radt | 辐射调用间隔 (分钟) | 按当前 domain 网格距、时间步和物理方案确定，并为当前全部 domain 显式提供 |

RRTMG 是当前首选，效率与精度平衡好。

## 积云对流

| 参数 | 说明 |
|------|------|
| cu_physics = 0 | 无积云参数化（分辨率<5km 时推荐） |
| cu_physics = 1 | Kain-Fritsch（分辨率5-10km 时推荐） |
| cu_physics = 2 | Betts-Miller-Janjic |
| cu_physics = 3 | Grell-Freitas |

注意：当最内层 dx < 5km 时，通常最内层 cu_physics=0。

## 其他

| 参数 | 说明 | 推荐值 |
|------|------|--------|
| num_soil_layers | 土壤层数 | 4 (与 Noah LSM 匹配) |
| num_land_cat | 土地利用分类数 | 21 (MODIS 分类) 或 24 (USGS) |
| sf_urban_physics | 城市冠层方案 | 0(无) / 1(单层) / 2(多层) |
| isfflx | 表面通量开关 | 1 (开启) |
| icloud | 云辐射反馈 | 1 (开启) |

## 来源

WRF Namelist Best Practices
