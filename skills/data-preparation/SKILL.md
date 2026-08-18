---
name: data-preparation
description: 环境与数据准备 — 检查环境、准备 WRF/PALM 输入数据
requires_skills:
  - lifecycle-management
step_patterns:
  - check_remote_env
  - check_data_source
  - check_palm_env
  - check_env
  - upload_data
  - download_wrf_input
  - check_download_progress
  - list_download_runs
  - fetch_data
  - register_source
  - list_sources
  - inspect_source
  - register_radar_source
  - convert_radar_to_obs
  - prepare_radar_obsgrid
  - upload_palm_data
  - clip_raster
  - reproject_vector
tool_groups:
  - data
  - remote
  - knowledge
  - execution
---

## 职责

把 `SimulationCase` 的模拟需求转化为可追踪的数据准备结果，包括数据需求识别、已有数据复用、数据下载或转换、远程上传、`Artifact` / `DownloadRun` 登记，以及向后续 Skill 交接可用的数据路径和状态。

本阶段不等同于“下载 ERA5”。它是 WRF、PALM、PALMPY、WRF4PALM 等工作流进入配置生成前的数据总控阶段。

## 进入条件

- 已经存在当前 `SimulationCase`。
- 当前 `WorkflowStep` 属于数据准备、环境检查、输入数据获取、观测数据准备或 GIS 数据准备。
- 已经从 planning 阶段获得基本模拟目标，例如区域、时间范围、模型链路、分辨率或后续软件类型。
- 已经读取 `SimulationCase.metadata.hard_constraints`、`success_criteria` 和 `forbidden_downgrades`；数据准备不能违背这些约束。
- 如果缺少关键输入，例如目标时间、区域、数据来源或用户本地文件路径，应先澄清，不要直接下载、上传或生成派生数据。

## 执行流程

1. **读取上下文**
   - 确认 `project_id`、`conversation_id`、`simulation_case_id`、`workflow_step_id`。
   - 读取当前 `SimulationCase`、当前 `WorkflowStep`、已有 `Artifact` 和已有 `DownloadRun`。
   - 提取目标区域、已确认的模拟时段、已确认的 spin-up、模型链路、用户提供的数据路径和后续软件需求。
   - 分开读取用户时区、模式时间基准和各输入数据源时区；数据源时区不能改写模拟时段。

2. **建立数据需求表**
   - WRF 通常需要气象驱动数据、WPS 静态地理数据、可选观测数据。
   - PALM / PALMPY 通常需要 DEM、土地利用、建筑物、地表参数和驱动场来源。
   - WRF4PALM 通常需要已完成的 WRF 输出、PALM 静态驱动和耦合时间范围。
   - 雷达、CDWL、lidar、同化或验证只在用户需求明确触发时进入雷达分支；用户说“融合雷达数据”时，默认进入 WRF FDDA / obs nudging 数据准备路径。
   - 如果 planning 中记录了硬约束，必须逐项检查数据是否能支撑这些约束。

3. **检查已有数据**
   - 先检查当前 `SimulationCase` 已登记的 `Artifact`。
   - 再检查公共数据目录，例如 `data/sources/wrf_input/`、`data/sources/radar_csv/`、`data/sources/terrain/`、`data/sources/landuse/`。
   - 再检查远程目录是否已有可复用数据。
   - 如果数据已经满足当前需求，应复用并登记，不要重复下载或重复转换。

4. **按数据类型执行准备**
   - WRF 气象驱动数据：使用 `download_wrf_input` 创建下载任务，使用 `check_download_progress` / `list_download_runs` 跟踪进度，完成后使用 `check_data_source` 确认可用。
   - 雷达数据：使用 `register_radar_source` 获取完整站点清单，再按当前案例的空间范围、UTC 时段和用户明确选择筛选站点。转换前必须先检查当前案例、当前对话、当前项目和其它项目中是否已有可复用的 `radar_obs` / `.obs` Artifact；优先通过知识条目中记录的 Project／Conversation／SimulationCase ID 调用 `get_simulation_case` 读取 Artifact 摘要，不要对整个 `data/projects` 做递归文件搜索。只有原始雷达数据源、站点集合、UTC 时间覆盖、空间覆盖和转换参数能够满足当前需求时，才能复用并登记到当前 `SimulationCase`。找不到可复用 `.obs` 时，必须比较目标时段与各站点的 UTC 日期、起止时间和缺口；覆盖不足时立即报告并阻塞，不得开始转换、混入其他月份数据、擅自缩短时段或取消雷达融合。覆盖满足后，使用 `convert_radar_to_obs` 生成当前案例可用的观测中间文件。不得默认使用目录中的第一个站点。需要 `OBS_DOMAIN` 时，后续由 WPS/met_em 条件满足后再处理。
   - PALM / PALMPY GIS 数据：使用 `fetch_data`、`clip_raster`、`reproject_vector`、`upload_palm_data` 准备 DEM、土地利用和建筑物数据。所有 PALMPY 输入必须按同一 PALM 域契约处理：同一米制投影、同一目标范围、同一分辨率和一致的 `nx+1/ny+1` 水平维度解释。栅格使用 `clip_raster` 后再交给 PALMPY，建筑矢量使用 `reproject_vector` 输出 shapefile 文件组，不要把经纬度数据直接交给 PALMPY。
   - 当用户提供的建筑矢量字段不符合 PALMPY 要求（如缺少 `HEIGHT_TOP`/`ID`/`BLDGTYP` 或字段名不符）或需要按 PALM 域范围裁剪时，可先用 `execute_python` 完成字段改名、补字段和 bbox 裁剪，再走 `reproject_vector` / `upload_palm_data`。用 `execute_python` 加工时结果写入新路径并通过 `publish_artifact` 登记，不得覆盖原始输入。
   - 用户本地文件：先确认路径存在、文件格式和时间范围，再登记或上传，不要杜撰路径。

5. **远程环境与传输**
   - 使用 `check_remote_env` 或 `check_palm_env` 检查 SSH、磁盘空间、WRF/PALM 可执行文件和关键目录。
   - 只有在数据已经本地可用，并且后续远程运行确实需要时，才调用 `upload_data` 或 `upload_palm_data`。
   - 不要用 `ssh_execute` 手动替代标准下载、转换或上传工具；远程命令只用于诊断和确认。

6. **登记生命周期产物**
   - 每个可用数据集合都应登记为当前 `SimulationCase` 的 `Artifact`，并关联当前 `WorkflowStep`。
   - 后台下载必须保留 `DownloadRun`，后续恢复时使用 `download_run_id` 查询。
   - 当前 `WorkflowStep` 应记录数据满足情况、缺失项、失败原因、数据来源、本地路径和远程路径。

7. **交接后续 Skill**
   - WRF 交接给 `wrf-namelist-generation`：提供气象驱动数据路径、雷达 obs 路径、时间范围、区域和数据可用性状态。
   - PALM / PALMPY 交接给对应配置或驱动场生成 Skill：提供 DEM、土地利用、建筑物和驱动场来源。
   - WRF4PALM 交接给耦合准备相关 Skill：提供 WRF 输出位置、PALM 静态数据位置和耦合时间范围。

## PALM / PALMPY 输入门控

进入 `palm-driver-generation` 前，PALM 相关数据准备至少要完成以下检查：

```text
□ 明确 PALM 运行类型：PALM-only、WRF→PALM、复用已有 WRF 或复用已有 driver
□ DEM、土地利用和建筑数据的用途已分清，不得同名覆盖或同一路径扮演多个角色
□ DEM、土地利用栅格已裁剪或重采样到目标 PALM 域附近
□ 建筑数据已重投影为本地米制投影 shapefile 文件组
□ `.shp/.dbf/.shx/.prj` 均存在
□ 所有 PALMPY 输入 CRS 一致，且不是 `EPSG:4326`
□ 栅格输入覆盖目标 PALM 计算区域
□ 建筑输入与目标 PALM 区域有空间交集；无交集时应报告并确认是否接受无建筑模拟
□ 如果用户要求真实建筑影响，不能自动关闭建筑模块
```

若规划中已有 PALM 域契约，应把 `center/proj/dx/dy/nx/ny` 传递给后续 `generate_palmpy_config`。若契约尚未完整，应在当前步骤记录缺口，不要让后续 PALMPY、WRF4PALM 或 namelist 各自猜测。

## 完成条件

- 必需数据已经存在且通过可用性检查，或已经创建可追踪的 `DownloadRun` 并明确处于等待状态。
- 数据来源、时间范围、空间范围、文件路径和用途已经写入当前 `SimulationCase` 的 `Artifact` 或当前 `WorkflowStep`。
- 后续 Skill 可以从返回内容或生命周期记录中找到需要使用的本地路径、远程路径和数据状态。
- 如果仍有缺失数据，必须明确列出缺失项、原因和下一步动作，不能把数据准备标记为完成。
- 如果缺失项影响用户硬约束，当前步骤应标记为 `blocked` 或 `failed`，不能自动降级数据目标。

## 分文件

- 管理数据源、检查数据目录、准备 DEM / 土地利用 / 建筑物 / GIS 数据，或使用 `fetch_data` / `register_source` / `list_sources` / `inspect_source` 时，读取 [数据源管理](references/data-source-management.md)。
- 下载、检查或恢复 WRF 气象驱动数据（ERA5 / GFS）时，读取 [ERA5 下载](references/era5-download.md)。
- 用户输入含“雷达”“CDWL”“lidar”“同化”“观测验证”，或需要准备 WRF FDDA / L3 验证观测数据时，读取 [雷达数据](references/radar-data.md)。

## 关键工具

- 环境检查：`check_remote_env`、`check_palm_env`
- 数据源管理：`list_sources`、`inspect_source`、`register_source`、`fetch_data`
- WRF 输入数据：`download_wrf_input`、`check_download_progress`、`list_download_runs`、`check_data_source`、`upload_data`
- 雷达观测：`register_radar_source`、`convert_radar_to_obs`、`prepare_radar_obsgrid`
- PALM / PALMPY GIS 数据：`clip_raster`、`reproject_vector`、`upload_palm_data`
- 知识辅助：`search_knowledge`

## 注意事项

- 先检查已有数据，避免重复下载、重复上传或重复转换。
- 调用 `upload_data` 时只传 `data_type` 和 `file_names`；不要传 `project_id`、`conversation_id`、`simulation_case_id` 或 `workflow_step_id`。`file_names` 必须是覆盖当前模拟时段所需的精确文件名，不带目录；不得默认上传数据目录中的全部历史文件。
- 历史案例、成功经验和示例只能帮助判断方法，不能提供当前案例的站点、时段、区域、spin-up、文件名或路径。
- 只检查并准备已确认 `simulation_time` 所需的数据。不得为了未经确认的 spin-up 或其它建议额外下载数据。
- 数据时间覆盖不足属于确定性数据缺口。加载 `recovery-management` 说明阻塞原因，但不要用相同参数反复调用转换工具。
- 不要把“下载任务已提交”当成“数据已可用”；下载完成后仍需检查数据完整性。
- 不要在 data-preparation 阶段生成 namelist；FDDA 参数由 `wrf-namelist-generation` 处理。
- 不要默认启用雷达同化。雷达分支必须由用户需求、已有 WorkflowStep 或明确模拟目标触发。
- 一旦用户明确要求融合雷达数据，就不能把雷达数据只当作验证数据处理，也不能在雷达观测文件未准备好时声称可以直接运行完整 FDDA。
- 用户要求的数据不能自动替换。例如用户要求雷达融合时，不能因为雷达数据缺失就改成只用 ERA5；用户要求特定时段时，不能只准备较短时段后声称完成。
- 不要把公共数据目录和当前案例产物目录混用。公共原始数据可放在 `data/sources/`，当前案例派生数据应登记到当前 `SimulationCase`。
- 不要杜撰用户文件路径、远程路径或配置路径；路径不确定时先用文件工具或远程检查工具确认。
- 长时间下载可以让当前步骤进入等待状态，但必须保留 `download_run_id` 和恢复方式。
- PALMPY 的 static driver 问题优先从输入数据契约、配置契约和环境依赖排查；不要把修改远程 PALMPY 源码作为数据准备阶段的默认动作。

## 生命周期路由

本 Skill 需要读取或更新生命周期时，遵循 [lifecycle-management](../lifecycle-management/SKILL.md)，并读取其中的 [业务阶段判定与关联闭环](../lifecycle-management/references/lifecycle-operations.md)。下载和数据 Artifact 由现有 Tool 自动记录；不要直接修改生命周期 JSON。
