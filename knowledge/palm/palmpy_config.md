# PALMPY 参数配置

## 概述

PALMPY 是一个 Python 预处理工具，读取 GIS 数据（DEM、土地利用、建筑、植被等），
生成 PALM 大涡模拟所需的静态输入文件（地形、地表分类、建筑几何、植被冠层等）。

运行方式:
```bash
python3 make_static.py palmpy.ini
```
或 (取决于部署别名):
```bash
python3 palmpy_run.py palmpy.ini
```

配置文件格式为 Python ConfigParser (.ini/.in)。支持单域和多域（嵌套域）。

---

## 配置结构

```
[settings]      全局设置（案例名、时间、地图方言、植被参数）
[paths]         GIS 输入文件路径
[probes]        探针位置（可选）
[change_npars]  参数变化（暂未使用）
[domain_0]      域 0 定义（网格 + 要素开关）
[domain_1]      域 1 定义（嵌套域，可选）
[domain_N]      ...
```

---

## 参数详解

### [settings]

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| casename | str | palmpy | 案例名称，输出文件前缀 `{casename}_static` |
| origin_time | str | 2020-08-01 12:00:00 +02 | 起始时间（格式: YYYY-MM-DD HH:MM:SS ±HH） |
| totaldomains | int | 1 | 总域数（源码 auto-detect） |
| extentsonly | bool | False | 仅生成范围文件 |
| mapdialect | str | DM01AVZH24 | 地图方言/分类映射，见下方说明 |
| cutorthoimg | bool | False | 是否裁剪正射影像 |
| veg_format | str | shp | 植被输入格式: shp / tif(f) |
| veg_height_bot | float | 3 | 植被冠层底部高度 (m)，参考案例用 1 |
| orthores | float | 5 | 正射影像分辨率，参考案例用 1 |
| src_luse_type | str | OBJEKTART | 土地利用源 shapefile 属性字段名 |
| src_pav_type | str | BELAGSART | 铺砌面源 shapefile 属性字段名 |
| rotationangle | float | 0.0 | 模拟域旋转角（度） |
| set_vmag | float | 1 | 初始风速参考值 (m/s) |
| simtime | float | 14400.0 | 模拟时长（秒），参考案例均 4h=14400 |

### [paths]

| 参数 | 类型 | 说明 |
|------|------|------|
| modulepath | str | PALMPY 模块路径（源码已自动添加 sys.path） |
| inputfilepath | str | **必填** GIS 输入文件所在目录，各文件路径拼接此前缀 |
| outpath | str | 输出目录（自动创建） |
| tmp | str | 临时文件目录（自动创建） |
| input_crs_epsg | int | 输入 GIS 数据的 EPSG 投影编码（成都: 32648） |
| orthoimage | str | 正射影像文件名（可选） |
| dhm | str | **DEM 高程栅格文件**（GeoTIFF / ASC） |
| bb | str | **土地利用/地表覆盖 shapefile** |
| resolvedforest | str | 森林面文件（可选） |
| treerows | str | 树列线文件（可选） |
| singletrees | str | 单棵树木文件（可选） |
| pavementareas | str | **铺砌面/不透水面 shapefile** |
| gebaeudefoots | str | **建筑轮廓 shapefile**（含高度/类型属性） |
| crops | str | 农业用地修改文件（可选） |
| streetsonly | str | 街道文件（可选） |
| veg_raster | str | 三维植被栅格（veg_format=tif 时使用） |

### [domain_N]

每个 domain 定义：

| 参数 | 类型 | 说明 |
|------|------|------|
| xlen | float | X 方向域宽度 (m) |
| ylen | float | Y 方向域高度 (m) |
| xmin | float | 域左下角 X 坐标（与输入数据投影一致） |
| ymin | float | 域左下角 Y 坐标 |
| zmax | float | 域顶高度 (m) |
| xres | float | X 方向网格分辨率 (m) |
| yres | float | Y 方向网格分辨率 (m) |
| zres | float | Z 方向网格分辨率 (m) |

**要素开关：**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| doterrain | bool | True | 是否生成地形文件 |
| dolandcover | bool | True | 是否生成地表分类文件 |
| dotlmbb | bool | False | 是否生成 TLM 建筑块 |
| dopavedbb | bool | True | 是否生成铺砌面文件 |
| docropfields | bool | False | 是否处理农田 |
| dolad | bool | True | 是否生成植被冠层叶面积密度 |
| dobuildings_2d | bool | True | 是否生成 2D 建筑 |
| dobuildings_3d | bool | False | 是否生成 3D 建筑 |
| dovegpars | bool | False | 是否生成植被参数 |
| doalbedopars | bool | False | 是否生成反照率参数 |
| dostreettypes | bool | False | 是否生成街道类型 |
| dobldgpars | bool | False | 是否生成建筑参数 |

**LSM/PCM 参数：**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| bulkvegclass | int | 3 | 植被 bulk 类别（对应 PALM vegetation_type） |
| bulkpavclass | int | 1 | 铺砌面 bulk 类别（对应 PALM pavement_type） |
| pave_alltouched | bool | False | 铺砌面栅格化时是否 all_touched |

**3D 植被参数（固定值）：**

| 参数 | 默认值 |
|------|--------|
| lai_forest | 8 |
| lai_breihe | 10 |
| lai_ebgebu | 8 |
| a_forest | 1.3 |
| b_forest | 1.1 |
| a_breihe | 1.3 |
| b_breihe | 1.1 |
| a_ebgebu | 1.3 |
| b_ebgebu | 1.1 |

**嵌套域对齐**：嵌套域需满足 xres_parent % xres_child == 0 且
xmin_child % xres_parent == 0（源码 `checknestcoordsvalid` 函数检查）。

---

## Map Dialect 说明

`mapdialect` 参数选择土地利用分类到 PALM 类别的映射字典。
可用值（源码 hard-coded，不可随意填写）：

| 值 | 来源 | 说明 |
|----|------|------|
| **DM01AVZH24** | 瑞士苏黎世数据标准 | **项目中使用**，参考案例全部用此值 |
| tlm | swissTLM3D | 瑞士联邦地形景观模型 |
| tutorial | 教程示例 | PALMPY 自带教程 |
| LULC_down_unige_2018 | 热浪项目 | UNIGE 2018 土地利用分类 |
| custom | 自定义 | 可修改 dictfolder/custom.py |
| mapdicts | 通用映射 | mapdicts.py（旧版） |

注意：mapdialect 仅影响分类数值映射，与地理投影无关。
投影由 `input_crs_epsg` 单独控制。

---

## 输入文件命名规则

基于参考案例总结的规则：
```
{CASENAME}_{type}_{CRS}.{ext}
```

| 文件类型 | 命名示例 |
|----------|----------|
| DEM 高程 | `chengdu_dem_utm32648.tif` |
| 土地利用 | `chengdu_landuse_utm32648.shp` |
| 建筑 | `chengdu_building_utm32648.shp` |
| 树木 | `chengdu_tree_utm32648.shp` |
| 铺砌面 | `chengdu_pavement_utm32648.shp` |

---

## 与 GIS 下载工具的衔接

前序工具的输出 → PALMPY 参数：

| 工具 | 输出文件 | PALMPY 文件名 | PALMPY 参数 |
|------|----------|---------------|-------------|
| download_dem_srtm | 裁剪后 GeoTIFF | `{case}_dem_utm{crs}.tif` | palmpy_dhm_file |
| download_landuse_esri | 裁剪后 GeoTIFF/shp | `{case}_landuse_utm{crs}.shp` | palmpy_landuse_file (= bb) |
| download_building_osm | 裁剪后 shp | `{case}_building_utm{crs}.shp` | palmpy_building_file (= gebaeudefoots) |
| download_building_osm (trees) | 树木 shp | `{case}_tree_utm{crs}.shp` | palmpy_tree_file (= singletrees) |

上传到远程后的 base 路径由 `palmpy_input_dir` 指定（系统自动从 `palmpy_input_dir_remote` 读取），
各文件路径应拼接参数值 = 文件名（不含路径），因为实际路径由 palmpy_input_dir 前缀 + 文件名组成。

---

## 典型配置示例

### 成都 2km 域（参考 chengdu_2km.in）

```json
{
  "project_slug": "chengdu_2km",
  "origin_time": "2024-01-01 00:00:00 +00",
  "palm_nx": 200, "palm_ny": 200,
  "palm_dx_m": 10, "palm_dy_m": 10,
  "end_time": 14400,
  "palmpy_mapdialect": "DM01AVZH24",
  "palmpy_input_crs_epsg": 32648,
  "palmpy_origin_x": 409307,
  "palmpy_origin_y": 3391713,
  "palm_zmax": 5000,
  "veg_height_bot": 1,
  "set_vmag": 2,
  "enable_terrain": true,
  "enable_landcover": true,
  "enable_pavement": true,
  "enable_canopy": true,
  "enable_buildings_2d": true,
  "enable_buildings_3d": false,
  "bulkvegclass": 3,
  "bulkpavclass": 1
}
```

### 成都高分辨率 2m 域（参考 chengdu_224_100m.in）

```json
{
  "project_slug": "chengdu_224_100m",
  "origin_time": "2024-01-01 00:00:00 +00",
  "palm_nx": 600, "palm_ny": 400,
  "palm_dx_m": 2, "palm_dy_m": 2,
  "palm_zmax": 50,
  "end_time": 14400,
  "palmpy_mapdialect": "DM01AVZH24",
  "palmpy_input_crs_epsg": 32648,
  "palmpy_origin_x": 402164,
  "palmpy_origin_y": 3383624,
  "veg_height_bot": 1,
  "set_vmag": 2,
  "enable_terrain": true,
  "enable_landcover": true,
  "enable_buildings_2d": true,
  "enable_buildings_3d": false,
  "enable_canopy": true,
  "enable_pavement": true
}
```

### 成都风场模拟（参考 chengdu_wind.in）

```json
{
  "project_slug": "chengdu_wind",
  "origin_time": "2025-05-04 00:00:00",
  "palm_nx": 60, "palm_ny": 60,
  "palm_dx_m": 10, "palm_dy_m": 10,
  "palm_zmax": 300,
  "end_time": 82000,
  "palmpy_mapdialect": "DM01AVZH24",
  "palmpy_input_crs_epsg": 32648,
  "palmpy_origin_x": 409643,
  "palmpy_origin_y": 3391999,
  "veg_height_bot": 1,
  "set_vmag": 2
}
```

---

## 常见模式

1. **城市模拟**: enable_buildings_2d=True, enable_buildings_3d=False, enable_canopy=True
2. **风场模拟**: 只需要 DEM 和土地利用，不需要建筑/植被
3. **区域模拟**: xlen/ylen 较大（100km 级），分辨率较粗（10m+）
4. **街区模拟**: xlen/ylen 较小（1km 级），分辨率细（2-5m）
5. **嵌套域**: 多个 [domain_N]，需满足嵌套对齐要求
