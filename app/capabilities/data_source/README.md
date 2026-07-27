# data_source Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装气象数据和 GIS 数据的源注册、获取、上传能力：

- 数据源注册表查询（list_sources / inspect_source）
- 通用数据获取（fetch_data，自动路由到对应 handler）
- 新数据源注册（register_source）
- 气象数据源检查（check_data_source）
- 数据上传到远程（upload_data）
- ERA5/GFS 下载管理（提交/查询进度/列出 DownloadRun）

## 预计依赖

- `app/data_sources/` — 数据源注册表和各 handler
- `app/functions/provider_data.py` — 数据提供者
- `app/functions/era5_download_service.py` — ERA5 下载服务
- `config/sources/` — 数据源 YAML 配置

## 预计对应 @tool

- `check_data_source`、`upload_data`
- `list_sources`、`inspect_source`、`fetch_data`、`register_source`
- `download_wrf_input`、`check_download_progress`、`list_download_runs`
