# palm Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装 PALM 全流程相关能力，包含三个子阶段：

### PALMPY（GIS 预处理）
- palmpy.ini 配置生成
- PALMPY 远程执行
- 栅格裁剪、矢量重投影
- GIS 数据上传

### WRF4PALM（插值）
- WRF4PALM 配置生成
- wrfout 数据准备与复制
- WRF4PALM 远程执行

### PALM（大涡模拟）
- palm_p3d namelist 生成
- PALM 远程执行与轮询
- 结果下载与检查

### 通用
- PALM 环境预检
- PALM 输出验证（validate_palm_output、validate_palm_era5）
- PALM 日志诊断

## 预计依赖

- `app/services/namelist_renderer.py` — PALM 模板
- `knowledge/palm/` — PALM 知识库
- `app/functions/provider_palm.py` — PALM 执行提供者

## 预计对应 @tool

- `generate_palmpy_config`、`run_palmpy`
- `generate_wrf4palm_config`、`run_wrf4palm`
- `generate_palm_namelist`、`run_palm`
- `check_palm_env`、`check_palm_job`
- `download_palm_trial`、`inspect_palm_output`
- `validate_palm_output`、`validate_palm_era5`
- `download_dem_srtm`、`download_landuse_esri`、`download_building_osm`（旧）
- `clip_raster`、`reproject_vector`、`upload_palm_data`
- `list_wrf_trials`、`prepare_wrf4palm_data`
- `diagnose_palm_log`
