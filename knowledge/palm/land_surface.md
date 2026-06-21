# PALM 陆面过程参数

## 概述

PALM 陆面过程模型 (LSM) 基于 ECMWF-IFS (TESSEL) 的土壤-植被-大气能量平衡模型。
启用 LSM 需要同时启用 radiation model。

## 关键参数

### surface_type
- **namelist**: `&land_surface_parameters`
- **类型**: character
- **默认**: `'netcdf'`
- **选项**:
  - `'vegetation'` — 植被表面，由 vegetation_type 指定
  - `'pavement'` — 铺装表面，由 pavement_type 指定
  - `'water'` — 水体表面，由 water_type 指定
  - `'netcdf'` — 从静态驱动文件读取（推荐城市模拟）

### vegetation_type
19 种 ECMWF-IFS 预定义分类 (0-18)。选择后自动设置 LAI/粗糙度/反照率/冠层阻力等参数。

| 值 | 类型 | z0 | LAI | 反照率 |
|----|------|----|-----|--------|
| 3 | 短草 (默认) | 0.03 | 2.00 | 5 |
| 2 | 农作物/混作 | 0.10 | 3.00 | 2 |
| 4-7 | 森林类 | 2.00 | 5.00-6.00 | 6-9 |
| 9 | 沙漠 | 0.013 | 0.05 | 11 |
| 1 | 裸土 | 0.005 | 0.00 | 17 |

### soil_type
7 种 Van Genuchten (1980) 参数化分类 (0-6)。

| 值 | 类型 | 饱和含水量 | 田间持水量 | 凋萎点 |
|----|------|-----------|-----------|--------|
| 3 | 中细质 (默认) | 0.430 | 0.383 | 0.133 |
| 2 | 中质 | 0.439 | 0.347 | 0.151 |
| 4 | 细质 | 0.520 | 0.448 | 0.279 |
| 6 | 有机质 | 0.766 | 0.663 | 0.267 |

## 场景映射

| 场景 | vegetation_type | soil_type | surface_type |
|------|----------------|-----------|-------------|
| 城市 | 从静态文件读取 | — | 'netcdf' |
| 郊区 | 3 (短草) | 3 (中细质) | 'vegetation' |
| 乡村 | 2 (农作物) | 4 (细质) | 'vegetation' |
| 沿海 | 3 (短草) | 2 (中质) | 'vegetation' |

## 来源

PALM Trac Wiki: land_surface_parameters, WPAgent V1 知识库
