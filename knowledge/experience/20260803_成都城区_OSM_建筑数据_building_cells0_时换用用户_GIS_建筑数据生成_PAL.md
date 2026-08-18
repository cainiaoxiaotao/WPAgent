# 成都城区 OSM 建筑数据 building_cells=0 时换用用户 GIS 建筑数据生成 PALM static driver

**记录时间**: 2026-08-03 19:32:52
**标签**: palmpy, static-driver, building, OSM, GIS, 城市微气候

## 场景
PALMPY static driver 生成（palmpy-workflow），城市微气候 LES 目标区域约 1km×1km@10m。

## 症状
使用 OSM 建筑数据（download_building_osm）生成 static driver 时，建筑要素为 0：building_cells=0，导致 PALM 域内无建筑（无法模拟街区/建筑尺度效应）。这是上次 OSM 数据的失败模式。

## 原因
OSM 数据在目标 1km 域内无建筑要素覆盖，或要素属性缺失（推测：OSM 城区建筑在部分区域未数字化；未进一步验证根因）。

## 处理
换用用户提供的 GIS 建筑数据 data/gis/sichuan_building_utm/sichuan_B_10km_32648.shp（EPSG:32648，21980 要素，字段 HEIGHT_TOP/HEIGHT_BOT/ID/BLDGTYP 齐全）：
1. 上传 GIS 输入到远程
2. 重新生成并校验配置子版本 cfg_20260803_162738_763aeb
3. 运行 PALMPY（swrun_20260803_162754_90ef1d）
4. static driver chengdu_A_palm_static 网格 x=100/y=100/z=9，building_cells=298，含 buildings_2d/buildings_3d/building_id/building_type，surface_fraction_sum=10000，soil_type_valid=10000

## 结果
成功。building_cells=298（OSM 数据为 0），与域契约一致。

## 置信度
medium：单案例修复成功，证据完整，但根因（OSM 为何无要素）未完全确认；通用策略"OSM 无建筑时换用更完整 GIS 建筑数据"需更多案例验证。

## 边界
适用于成都及类似城市区域；换用数据源后必须重新校验 static driver 网格尺寸/坐标与域契约一致（x/y 与 PALM namelist nx+1/ny+1 对齐）。