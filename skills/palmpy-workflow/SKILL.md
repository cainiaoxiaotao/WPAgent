---
name: palmpy-workflow
description: PALMPY 后端工作流 — 生成 PALM static driver（建筑/地形/地表数据）
requires_skills:
  - lifecycle-management
kind: backend
tool_groups:
  - palm
  - data
---

## 职责

PALM 的 static driver 生成后端。基于 `SimulationCase` 配置和地理数据（地形、建筑、土地利用），生成 PALM 所需的静态驱动文件。

## 分文件

- 需要准备 PALMPY GIS 数据、生成 palmpy.ini、运行 PALMPY 或处理 static driver 时，读取 [PALMPY static driver 流程](references/static-driver-workflow.md)。
- 任何涉及 `nx/ny/dx/dy`、`100×100` 或 `101×101`、static/dynamic driver 对齐的问题，同时读取 [PALM driver 与网格契约](../palm-driver-generation/references/palm-driver-contract.md)。

## 进入条件

由 palm-driver-generation 选择和调用。

## 执行流程

1. **读取输入**：
   - `SimulationCase` 中的 PALM 区域、分辨率、建筑/植被数据需求
   - 地理数据（DEM、土地利用分类、建筑数据）
2. **生成 PALMPY 配置**：使用 `generate_palmpy_config` 创建带本地 GIS 空间契约的 `ConfigVersion`
3. **校验并激活配置**：使用 `validate_palm_config`；只有校验通过的版本才会自动激活
4. **上传已校验输入**：使用 `upload_palm_data(config_version_id=...)` 上传该版本绑定的 GIS 文件
5. **运行 PALMPY**：使用 `run_palmpy`，并把上一步返回的 `palm_data_upload` Artifact ID 放入 `input_artifact_ids`
6. **校验输出**：
   - static driver `Artifact` 覆盖完整 PALM 模拟区域
   - 网格与 PALM namelist 一致
   - 包含地形高度、地表分类、建筑高度/密度等字段
7. **登记输出**：只有进程成功、预期 static driver 存在且 NetCDF 可读时，运行工具才会登记 static driver `Artifact`

## 关键工具

- `generate_palmpy_config`：生成 PALMPY 配置
- `validate_palm_config`：校验空间契约并激活配置
- `upload_palm_data`：上传已激活配置绑定的 GIS 输入
- `run_palmpy`：执行 PALMPY 工作流

## 注意事项

- 不处理 dynamic driver（气象边界数据由 wrf4palm-workflow 负责）
- 建筑数据需匹配 PALMPY 所需的格式和分辨率；用于 PALMPY 的建筑输入必须是 shapefile 文件组，配置路径指向 `.shp` 主文件，并保留 `.dbf/.shx/.prj`
- 地形数据应使用高分辨率 DEM（如 SRTM、ASTER）
- `palmpy.ini`、GIS 路径、配置版本和运行记录必须由上述标准工具管理；不得使用 `ssh_execute` 或临时脚本手写配置、替代校验或绕过上传顺序
- 每个 ConfigVersion 的 GIS 输入和每个 SoftwareRun 的输出使用独立远程目录；不得把共享 PALMPY 安装目录或共享 `PALM_INPUT` 目录登记为本次产物
- DEM、土地利用和建筑输入必须使用不同文件名；即使本地处理结果同名，也要由配置工具映射为不同角色文件名
- PALMPY 失败时先判断输入契约、配置契约和远程 Python 依赖；确认这些都正确后，才把第三方源码补丁作为用户确认后的临时修复，不要把补丁作为标准工作流。

## 生命周期路由

PALMPY 的 ConfigVersion、SoftwareRun、static driver Artifact 和 WorkflowStep 统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [字段及闭环规则](../lifecycle-management/references/lifecycle-operations.md)。失败后恢复原步骤，不创建替代 WorkflowStep。

## ConfigVersion

- `generate_palmpy_config` 创建 `palmpy_config` ConfigVersion；修改配置时传入父版本 ID 创建子版本。
- 配置文件由系统写入 `artifacts/configs/{config_version_id}/`；不要指定自定义输出目录，也不要覆盖旧版本文件。
- 在上传和运行 PALMPY 前使用 `validate_palm_config` 校验该配置；校验通过后工具会自动激活该版本。
