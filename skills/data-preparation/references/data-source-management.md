# 数据源管理

本文件用于管理 WRF/PALM 工作流中的气象、地形、土地利用、建筑物、雷达和用户自定义数据源。

## 数据存放约定

所有公共数据源默认存放在 `data/sources/{data_type}/` 下：

```text
data/sources/
├── building/    # OSM 建筑足迹、用户 SHP 文件
├── terrain/     # SRTM DEM
├── landuse/     # ESRI 土地覆盖
├── radar/       # CDWL 雷达 CSV + OBS
├── wrf_input/   # ERA5 / GFS 气象数据
└── gis/         # 用户自定义 GIS 文件
```

用户提供的数据文件建议先放入对应子目录，再注册为数据源或 `SimulationCase` artifact。

## 工具边界

- `list_sources`：列出可用数据源，可按 data_type 过滤。
- `inspect_source`：查看数据源详情、参数定义和默认值。
- `fetch_data`：通用数据获取入口，优先用于 DEM、土地利用、建筑物等 GIS 数据。
- `register_source`：注册新发现或用户提供的数据源。
- `upload_data`：上传 WRF 输入数据到远程。
- `upload_palm_data`：上传 PALM/PALMPY 所需 GIS 数据。
- `clip_raster`：裁剪栅格并使用 `target_crs="auto_utm"` 真正重投影。
- `reproject_vector`：将建筑物等矢量数据重投影到与栅格相同的自动 UTM CRS。

## 使用原则

1. 先检查已有 `SimulationCase` artifact、本地公共数据源和远程数据目录，避免重复下载。
2. 新数据优先通过 `fetch_data` 获取，并用 `register_source` 记录来源和参数。
3. 旧工具 `download_dem_srtm`、`download_landuse_esri`、`download_building_osm` 仍可用，但只作为兼容路径；新流程优先使用 `fetch_data`。
4. 大文件上传前确认目标远程路径、磁盘空间和是否已有同名文件。
5. 数据准备完成后，登记 artifact，并在当前 `WorkflowStep` 记录数据路径、时间范围、区域和来源。

## PALM/PALMPY GIS 数据

PALMPY 静态驱动常需要：

- terrain：DEM，例如 SRTM。
- landuse：土地覆盖，例如 ESRI land cover。
- building：建筑轮廓，例如 OSM。

如果数据已存在，跳过下载；如果用户给定自有 GIS 文件，优先注册并使用用户数据，不要自动替换成公共数据源。

下载完成不代表数据准备完成。PALMPY 使用米制规则网格，因此必须：

1. 根据模拟中心自动选择当地 WGS84 UTM 分区，不得固定使用成都的 `EPSG:32648`。
2. DEM 和连续地形量使用双线性重采样；土地利用分类使用最近邻；建筑物矢量单独重投影。
3. DEM、土地利用、建筑物必须具有相同的目标 CRS，并覆盖 PALM 计算域。
4. 本地空间一致性校验通过后才能上传远程。禁止上传源 CRS 不一致的数据后再让 PALMPY试错。
