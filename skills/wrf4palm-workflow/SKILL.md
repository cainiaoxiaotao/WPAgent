---
name: wrf4palm-workflow
description: WRF4PALM 后端工作流 — WRF 输出转 PALM 动态驱动场
requires_skills:
  - lifecycle-management
kind: backend
tool_groups:
  - palm
  - wrf
---

## 职责

PALM 的 dynamic driver 生成后端。基于通过验证的 WRF 输出，生成 PALM 所需的气象边界驱动文件。

## 分文件

- 需要选择 WRF trial、准备 wrfout、生成 wrf4palm.ini 或运行 WRF4PALM 时，读取 [WRF4PALM dynamic driver 流程](references/dynamic-driver-workflow.md)。

## 进入条件

由 palm-driver-generation 选择和调用。

## 执行流程

1. **读取输入**：
   - `SimulationCase` 中的 PALM 目标区域和时间范围
   - WRF output `Artifact`（wrfout 文件）
   - WRF output validation `Artifact`（确认 WRF 输出可用）
2. **选择上游运行**：使用 `list_wrf_outputs_for_wrf4palm` 跨案例查找已完成且产物可用的 WRF SoftwareRun
3. **准备数据**：使用 `prepare_wrf4palm_data`，同时传入上游 `wrf_simulation_case_id` 和 `wrf_software_run_id`；一次转换只能绑定一个 WRF 域。已确认目标域时显式传 `wrf_domain`，否则 `auto` 选择编号最大的最内层域；当前 Runtime 仍留在 PALM 案例
4. **生成并校验配置**：使用 `generate_wrf4palm_config`，再用 `validate_palm_config` 校验并自动激活
5. **运行 WRF4PALM**：使用 `run_wrf4palm(input_artifact_ids=[wrf4palm_input Artifact ID])`
6. **校验输出**：
   - dynamic driver 时间范围覆盖 PALM 模拟周期
   - 包含 PALM 所需气象变量（U、V、W、T、P、QV 等）
   - 网格匹配 PALM 需求
7. **登记输出**：只有独立运行目录中的 dynamic driver 非空且 NetCDF 可读时才登记 `Artifact`

## 关键工具

- `generate_wrf4palm_config`：生成 WRF4PALM 配置
- `prepare_wrf4palm_data`：准备输入数据
- `run_wrf4palm`：执行 WRF4PALM 工作流

## 注意事项

- WRF 输出验证不通过时不能进入当前 `WorkflowStep`
- 不得把 d01～d04 混在一次 WRF4PALM 输入中。优先使用覆盖 PALM 区域且分辨率最高的单一 WRF 域，并保存工具返回的 `wrf_domain`
- 本服务器 WRF4PALM 不支持时间插值；`dynamic_ts_seconds` 不得小于 WRF 原生输出间隔，所请求的每个时次都必须真实存在于所选域的 wrfout 中
- `palm_nx/palm_ny` 是 PALM 最大网格索引；本服务器 WRF4PALM 的 `nx/ny` 是网格点数，因此由工具固定推导为 `palm_nx+1`、`palm_ny+1`，不要手工覆盖
- WRF 的 domain 需覆盖 PALM 模拟区域
- 读取上游 WRF 产物是依赖查询，不得调用 `set_runtime_context` 把当前 SimulationCase 切换到 WRF 案例
- WRF4PALM 由工具调用 `user_config.yaml` 指定的真实入口，并在本 SoftwareRun 独立目录运行；不要假设入口名为 `wrf4palm_run.py`，也不要在安装目录创建共享 `wrf_output`

## 生命周期路由

WRF4PALM 的 ConfigVersion、SoftwareRun、dynamic driver Artifact 和 WorkflowStep 统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [字段及闭环规则](../lifecycle-management/references/lifecycle-operations.md)。失败后恢复原步骤，不创建替代 WorkflowStep。

## ConfigVersion

- `generate_wrf4palm_config` 创建 `wrf4palm_config` ConfigVersion；修改配置时传入父版本 ID 创建子版本。
- 配置文件由系统写入 `artifacts/configs/{config_version_id}/`；不要指定自定义输出目录，也不要覆盖旧版本文件。
- 在运行 WRF4PALM 前使用 `validate_palm_config` 校验；校验通过后工具会自动激活该版本。
