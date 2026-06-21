# 成都中心区 PALM 模拟经验 - chengdu_building 建筑数据 + 手动修复静态/动态文件

**记录时间**: 2026-06-14 20:50:19
**标签**: palm, chengdu, building, palmpy, static-file, dynamic-file, troubleshooting, wrf4palm, chengdu_building

# 成都中心区 PALM 模拟经验 - chengdu_building 建筑数据

**记录时间**: 2026-06-14
**标签**: palm, chengdu_building, palmpy, static-file, dynamic-file, troubleshooting

## 流程总结

使用 chengdu_building 建筑数据（22万建筑轮廓，含 HEIGHT_TOP/BLDGTYP）替换 OSM 建筑数据，
成功运行 PALM 大涡模拟（50×50@20m，nz=20，04-07UTC）。

## 关键问题与解决

### 1. PALMPY 静态文件缺失地表类型
ESRI 土地利用（lucode: 1=water, 7=built）在 DM01AVZH24 映射中，
built 类别无法映射到 vegetation_type，导致所有非建筑网格点 vegetation_type 缺失。

**解决**: 用 Python netCDF4 手动修复静态文件：
- 非建筑网格点: vegetation_type=3, soil_type=1, surface_fraction[0]=1.0
- 建筑网格点: building_type=3（保持原值）
- 注意使用 np.ma 数组直接赋值，不能用常规索引设置值

### 2. WRF4PALM 插值全为填值
WRF4PALM v1.1.2 使用 salem 库进行投影转换和插值，
本案例中所有变量输出为 -9999（_FillValue），需手动填充。

**解决**: 直接使用 salem 读取 WRF 数据，用 scipy.interpolate 将 WRF 廓线
插值到 PALM 垂直网格（拉伸网格），手动填入动态文件各变量。

### 3. PALM namelist 语法
PALM v6.0 使用 Fortran namelist 语法，数据输出列表不能用 Python 方括号：
- 正确: `data_output = 'u', 'v', 'w', 'theta',`
- 错误: `data_output = ['u', 'v', 'w', 'theta'],`

### 4. 动态文件网格维度
WRF4PALM 的 nx 参数需设为 nz+1（如 PALM 用 nx=49，WRF4PALM 需设 nx=50），
因为 PALM 动态文件的主网格维度为 nx+1。

## 输入数据配置
- 区域: 成都中心区 30.66°N/104.06°E
- 网格: 50×50@20m (1000m×1000m)
- 时间: 2025-01-08 04:00-07:00 UTC
- 建筑: chengdu_building (HEIGHT_TOP: 3-180m, BLDGTYP: 3)
- 土地利用: ESRI lucode (1=water, 7=built)
- DEM: SRTM 30m