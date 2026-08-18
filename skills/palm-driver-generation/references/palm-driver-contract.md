# PALM driver 与网格契约

本文件用于 PALM driver 生成、PALMPY、WRF4PALM、PALM namelist 和运行前校验之间的共同约定。任何 PALM 相关 Skill 不应各自重新解释网格。

## 官方依据

- [PALM 25.10.1 官方文档](https://docs.palm-model.com/25.10.1/)
- [PALM static driver](https://docs.palm-model.com/25.10.1/Reference/LES_Model/IO-Files/Drivers/static/)
- [PALM dynamic driver](https://docs.palm-model.com/25.10.1/Reference/LES_Model/IO-Files/Drivers/dynamic/)
- [PALM namelist](https://docs.palm-model.com/25.10.1/Reference/LES_Model/Namelists/)
- [PALMPY GitHub](https://github.com/stefanfluck/palmpy)
- [WRF4PALM GitHub](https://github.com/dongqi-DQ/WRF4PALM)
- [WRF4PALM v1.0 论文](https://gmd.copernicus.org/articles/14/2503/2021/)

## PALM 域契约

PALM 域契约是规划结果的一部分，不是独立第一步。它至少包含：

```text
center_lat / center_lon
palm_proj
palm_nx / palm_ny / palm_nz
palm_dx_m / palm_dy_m / palm_dz_m
simulation_start / simulation_end
output_interval
static_driver_required
dynamic_driver_required
source_wrf_scope（如果复用 WRF）
```

## 网格语义

- PALM namelist 中的 `nx/ny` 是水平最大索引，不是水平点数。
- PALM static driver 的水平维度应与 namelist 一致，通常为 `x = nx + 1`、`y = ny + 1`。
- WRF4PALM 配置或代码中如果使用 `nx/ny` 表示水平点数，必须由工具从 PALM 最大索引显式转换为 `nx+1/ny+1`。
- 用户说“网格约 100×100”时，必须先判断用户说的是格点数还是计算单元数；如果用户没有特别说明，WPAgent 应在规划中写明解释方式，并在后续配置中保持一致。
- 确定 `nx+1/ny+1` 点数时应优先选择可分解的点数（能被较多 `npex×npey` 组合整除，如 100、120、240），避免质数点数（如 101、103）导致 multigrid／poisfft 只能单核运行；此选择不得改变用户要求的覆盖范围和分辨率。

## static driver 契约

PALMPY static driver 应满足：

- 投影为米制投影，不能直接用 `EPSG:4326` 作为 PALM 工作网格。
- DEM、土地利用、建筑数据必须使用同一目标投影。
- DEM、土地利用、建筑覆盖范围必须覆盖 PALM 计算区域。
- DEM 和土地利用等栅格输入应在运行 PALMPY 前尽量裁剪或重采样到同一目标域。
- 建筑矢量必须是 shapefile 文件组，不能只传 `.shp` 而缺少 `.dbf/.shx/.prj`。
- 如果 PALMPY 运行后 static driver 中 `x/y` 维度不是 `nx+1/ny+1`，该 static driver 不得进入 PALM namelist 或 PALM 执行。

## dynamic driver 契约

WRF4PALM dynamic driver 应满足：

- 只能使用一个确定的 WRF domain 输入，通常选择覆盖 PALM 区域且分辨率最高的内层域。
- dynamic driver 的 `x/y/z/time` 与 PALM 域契约和 namelist 一致。
- dynamic driver 时间覆盖必须覆盖 PALM 模拟时间。
- 关键大气变量不能全是 `_FillValue`、NaN 或 mask。
- `palm_z_origin` 优先来自 PALMPY static driver 日志中的 `origin_z` 或 `Topo shifted down by`。如果 static driver 尚未生成，只能使用带记录的临时高度基准，并在后续 static driver 完成后复核。

## 推荐顺序

对 WRF 驱动 PALM 且需要真实 GIS 的任务，推荐顺序是：

```text
simulation-planning
→ data-preparation
→ palm-driver-generation
→ palmpy-workflow（先完成 static driver）
→ wrf4palm-workflow（使用同一域契约和 origin_z）
→ palm-namelist-generation
→ palm-namelist-validation
→ palm-execution
```

如果用户明确提供已经验收过的 static driver 或 dynamic driver Artifact，可以复用，但必须先检查 Artifact 类型、来源链、网格、时间覆盖和关键变量。

## 禁止事项

- 不要把 PALMPY 安装目录、WRF4PALM 安装目录或旧运行残留文件当成本次 driver 成功证据。
- 不要用 `ssh_execute` 手工复制文件来替代 driver Artifact 登记。
- 不要在 static driver 未闭环时直接生成生产 PALM namelist。
- 不要在 dynamic driver 未通过有效值检查时启动 PALM。
- 不要把第三方 PALMPY 源码补丁作为默认路径；只有确认输入契约、配置契约和环境都正确后，才把源码补丁作为用户确认后的临时修复。
