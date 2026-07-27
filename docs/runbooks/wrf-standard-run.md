# WRF 标准运行手册

本文描述不带雷达同化的 WRF 标准运行流程。它适合用于检查 WPAgent 是否能完成基础 WRF 工作流。

## 适用场景

用户只要求运行 WRF，或者要求生成 WRF 结果供后续分析、可视化、WRF4PALM 或 PALM 驱动使用。

如果用户明确要求融合 CDWL 雷达、探空、站点或其它观测数据，应优先查看 [WRF + 雷达 FDDA 运行手册](wrf-fdda-run.md)。

## 推荐提示词

```text
做成都区域的 WRF 模拟，2026 年 5 月 22 日 12:00 到 15:00 UTC，共 3 小时，4 层嵌套（27-9-3-1km），中心点 30.54°N、104.31°E，最内层网格约 30×30。请先规划，再检查数据和远程环境，生成配置，运行 WRF，下载结果并做基础验证。
```

## 应加载 Skill

正常情况下，流程会从 `simulation-planning` 开始，然后按需要加载：

| 阶段 | Skill |
| --- | --- |
| 任务规划 | `simulation-planning`、`lifecycle-management` |
| 数据准备 | `data-preparation` |
| namelist 生成 | `wrf-namelist-generation` |
| namelist 校验 | `wrf-namelist-validation` |
| WRF 执行 | `wrf-execution`、`wrf-job-monitoring` |
| 结果收集 | `wrf-output-collection` |
| 结果验证 | `wrf-output-validation` |
| 报告与图 | `visualization-and-reporting` |
| 经验沉淀 | `experience-and-evolution` |

如果工具失败、远程命令失败、namelist 参数错误或软件运行失败，应加载 `recovery-management`。

## 关键 Tool

常见关键工具包括：

| 工具方向 | 作用 |
| --- | --- |
| 文件控制 | 检查本地数据、读取配置、保存生成文件。 |
| 远程控制 | 检查远程路径、创建运行目录、执行远程命令。 |
| 数据下载 | 下载或复用 ERA5 数据。 |
| WRF 工具 | 运行 WPS、real.exe、wrf.exe、收集 wrfout。 |
| 验证工具 | 做 L1、L2、L3、L4 验证。 |
| 报告工具 | 生成图表、报告和产物登记。 |

## 关键产物

一次成功的 WRF 标准运行至少应产生：

| 产物 | 说明 |
| --- | --- |
| `namelist.wps` | WPS 配置文件。 |
| `namelist.input` | WRF 配置文件。 |
| `geo_em.d0*.nc` | geogrid 输出。 |
| `met_em.d0*` | metgrid 输出。 |
| `wrfbdy_d01` | WRF 边界文件。 |
| `wrfinput_d0*` | WRF 初始场文件。 |
| `wrfout_d0*` | WRF 模拟结果。 |
| 验证报告 | 至少包含 L1 和 L2。 |

配置文件应保存为 `ConfigVersion` 关联的 Artifact，不应只覆盖同一个最终文件。

## 成功判据

满足以下条件时，通常可以认为 WRF 标准运行完成：

| 判据 | 说明 |
| --- | --- |
| 目标时段完整 | 输出覆盖用户要求的有效时段。 |
| 目标分辨率完整 | 如果用户要求 1km，必须有 d04 或对应最内层输出。 |
| 文件可读 | `wrfout` 可以被验证工具正常打开。 |
| L1 通过 | 文件完整性、变量存在性、时间维度满足要求。 |
| L2 通过 | 关键变量物理范围合理。 |

L3 和 L4 的必要性取决于用户目标。若用户要求与 ERA5、观测或特定指标对比，则必须继续做。

## 常见问题

| 问题 | 典型原因 | 处理方向 |
| --- | --- | --- |
| d04 位置偏移 | 嵌套参数或投影参数错误 | 回到 `wrf-namelist-generation` 和 `wrf-namelist-validation`。 |
| `real.exe` 失败 | namelist 参数不被当前 WRF 支持 | 查询 WRF 官方说明或本地成功案例后修改。 |
| `wrf.exe` 没有输出 | 作业失败、时间设置错误或运行目录混乱 | 加载 `recovery-management`，先定位日志。 |
| 下载不到结果 | 远程路径、文件名或状态判断错误 | 先列目录，再按实际文件名下载。 |
