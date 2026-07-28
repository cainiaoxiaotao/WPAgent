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
   - 提取目标区域、模拟时段、spin-up、模型链路、用户提供的数据路径和后续软件需求。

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
   - 雷达数据：使用 `register_radar_source` 登记原始数据目录，使用 `convert_radar_to_obs` 生成当前案例可用的观测中间文件；需要 `OBS_DOMAIN` 时，后续由 WPS/met_em 条件满足后再处理。雷达融合需求必须输出 FDDA 所需文件是否齐全的结论。
   - PALM / PALMPY GIS 数据：使用 `fetch_data`、`clip_raster`、`reproject_vector`、`upload_palm_data` 准备 DEM、土地利用和建筑物数据。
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
- 不要把“下载任务已提交”当成“数据已可用”；下载完成后仍需检查数据完整性。
- 不要在 data-preparation 阶段生成 namelist；FDDA 参数由 `wrf-namelist-generation` 处理。
- 不要默认启用雷达同化。雷达分支必须由用户需求、已有 WorkflowStep 或明确模拟目标触发。
- 一旦用户明确要求融合雷达数据，就不能把雷达数据只当作验证数据处理，也不能在雷达观测文件未准备好时声称可以直接运行完整 FDDA。
- 用户要求的数据不能自动替换。例如用户要求雷达融合时，不能因为雷达数据缺失就改成只用 ERA5；用户要求特定时段时，不能只准备较短时段后声称完成。
- 不要把公共数据目录和当前案例产物目录混用。公共原始数据可放在 `data/sources/`，当前案例派生数据应登记到当前 `SimulationCase`。
- 不要杜撰用户文件路径、远程路径或配置路径；路径不确定时先用文件工具或远程检查工具确认。
- 长时间下载可以让当前步骤进入等待状态，但必须保留 `download_run_id` 和恢复方式。

## 生命周期路由

本 Skill 需要读取或更新生命周期时，遵循 [lifecycle-management](../lifecycle-management/SKILL.md)，并读取其中的 [业务阶段判定与关联闭环](../lifecycle-management/references/lifecycle-operations.md)。下载和数据 Artifact 由现有 Tool 自动记录；不要直接修改生命周期 JSON。
