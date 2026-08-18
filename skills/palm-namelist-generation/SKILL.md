---
name: palm-namelist-generation
description: PALM namelist 配置生成 — PARIN、palm.config 参数配置
requires_skills:
  - lifecycle-management
step_patterns:
  - generate_palm_namelist
  - generate_palmpy_config
  - generate_wrf4palm_config
  - prepare_wrf4palm_data
  - list_wrf_outputs_for_wrf4palm
tool_groups:
  - palm
  - data
  - knowledge
---

## 职责

基于 `SimulationCase` 和 driver artifact 生成 PALM namelist（PARIN / palm.config），包括网格、时间步长、物理开关、输出变量和动/静态 driver 文件绑定。

## 进入条件

palm-driver-generation 完成后，palm-namelist-validation 之前。

如果 PALM 使用 WRF 动态驱动，进入本 Skill 前必须已经存在合格的 `palm_dynamic_driver` Artifact。该 Artifact 应由 `wrf4palm-workflow` 的 `run_wrf4palm` 生成并登记，或由用户明确指定为可复用的既有 WRF4PALM 产物。没有合格 dynamic driver 时，不要生成生产 PALM namelist，应回到 [palm-driver-generation](../palm-driver-generation/SKILL.md) 加载 [wrf4palm-workflow](../wrf4palm-workflow/SKILL.md)。

进入本 Skill 前还应读取 [PALM driver 与网格契约](../palm-driver-generation/references/palm-driver-contract.md)。PALM namelist 不负责重新设计 `center/proj/nx/ny/dx/dy/dz`，只负责把已验收 driver 的共同契约写成 PALM 可运行配置。

## 执行流程

1. **读取输入**：
   - `SimulationCase` 中的 PALM 区域、分辨率、输出需求、物理选项
   - static driver artifact（地形、建筑、地表分类数据）
   - dynamic driver artifact（气象边界数据）
2. **确认 driver artifact**：检查 driver coverage、validation_status、provenance 通过
   - 对 WRF 驱动 PALM，必须确认 dynamic driver 的 provenance 指向一次实际 `run_wrf4palm` SoftwareRun，不能只绑定远程已有文件路径或安装目录中的历史文件
3. **配置 PALM 参数**：
   - 设置网格数、分辨率、时间步长
   - 明确 PALM 索引约定：`nx/ny` 是从 0 开始的最大索引，实际水平网格点数为 `nx+1/ny+1`；static、dynamic 和 namelist 必须采用同一约定
   - `nx/ny/dx/dy/dz` 必须来自 static/dynamic driver 的共同契约；如果 driver 之间不一致，先回到 `palm-driver-generation`，不要在 namelist 阶段“折中”修改
   - 设置求解器前先检查网格与并行分解：`poisfft` 要求 `nx+1` 为偶数；`multigrid` 多核运行时要保证网格点能被当前 MPI 分解合理切分，否则应调整 `nx/ny`、求解器或并行核数。调用 `generate_palm_namelist` 时使用 `palm_psolver` 字段；`psolver` 只是别名，不要把它当作独立字段
   - 配置物理开关（湍流模型、辐射、云微物理等）
   - 设置输出变量和输出频率
   - 对 smoke test，使用独立 `palm_namelist` ConfigVersion，仅缩短时间：`end_time=300`；`dt_data_output=60.0`、`dt_data_output_av=60.0`、`dt_dots=60.0`、`dt_dopr=60.0`，并将主要平均窗口设为 `60.0`。不要改变 `nx/ny/nz/dx/dy/dz`、中心点、static/dynamic driver 或主要物理开关。
   - 绑定 static/dynamic driver 文件路径
   - 区分 `target_area` / `target_time`（分析区域）和 `palm_simulation_domain` / `palm_simulation_time`（计算范围）
   - 明确选择辐射方案；选择 `rrtmg` 时必须认识到运行阶段还需要 `_rlw`、`_rsw` 公共输入
   - 不要写入当前远程 PALM 25.10 已拒绝的旧参数：`do3d_at_begin`、`do2d_at_begin`
   - 输出变量必须写成 PALM 字符串数组，例如 `'u', 'v', 'w'`，不能写成 `u,v,w`
   - 区分“完整三维体输出”和“截面输出”。`section_xy`、`section_xz`、`section_yz` 是截面位置参数；如果用户需要完整三维场，不要把 `section_xy = 0` 当成默认项写入，否则输出文件可能只有一个高度层有有效值，其它层为 FillValue。只有用户明确要求某个水平或垂直截面时，才设置对应 `section_*` 参数，并在配置说明中写明这是截面输出。
   - 若 `data_output` 中包含 `theta` 或 `theta_av`，必须确认热力初始化和 dynamic driver 中的 `init_atmosphere_pt` 可用；运行后验证时如果 `theta` 全部为 FillValue/NaN，不能把 PALM 结果判为完全通过，应回到 namelist 或 driver 配置环节修复。
   - `dt_data_output`、`dt_data_output_av`、`dt_dots`、`dt_dopr`、`averaging_interval` 等输出频率控制参数属于 PALM 25.10 官方 runtime 参数，不要仅凭 `PAC0247` 日志行号把它们判为废弃；若报错行在这些参数附近，先检查上一行或本行的字符串数组是否缺少引号
4. **查询知识**：仅在参数依据不足时使用 `search_knowledge` 获取 PALM 参数推荐和历史案例。若 `SimulationCase`、static driver、dynamic driver 和用户输入已经给出 `center`、`nx/ny/nz`、`dx/dy/dz`、`end_time`、`origin_date_time`、`output_dt`，不要反复查询知识库；最多读取一份最相关的 PALM 参数文档或经验后，必须进入生成步骤。
5. **生成 namelist**：使用 `generate_palm_namelist` 工具写入 PARIN。进入本步骤后不要再确认 `generate_palm_namelist` 参数结构；工具 Schema 已给出必填字段。最小可运行参数包括：
   - `palm_nx`、`palm_ny`、`palm_nz`
   - `palm_dx_m`、`palm_dy_m`
   - `origin_date_time`
   - `end_time`
   - `output_dt`
   - 建议显式给出：`palm_dz_m`、`palm_psolver`、`data_output`、`data_output_pr`、`avg_dt`、`dt_run_control`
6. **登记 artifact**：登记生成的 namelist artifact，记录参数 provenance

## 关键工具

- `generate_palm_namelist`：生成 PALM namelist
- `generate_palmpy_config` / `generate_wrf4palm_config`：关联的 driver 配置
- `search_knowledge`：查询 PALM 参数知识

## 注意事项

- 时间步长需满足 PALM 数值稳定性条件（CFL < 1）
- 用户给出“网格点数”时，先换算为 PALM 最大索引再写入 `palm_nx/palm_ny`；例如 50×50 个点应写 `nx=49, ny=49`
- driver artifact 未通过 validation 时不能用于 namelist 生成
- static driver 与 dynamic driver 的 `x/y` 维度、分辨率、投影或时间契约不一致时，不生成 PALM namelist；先回到 driver 阶段修复
- 输出变量清单应包含用户目标所需的所有分析字段
- smoke test 是运行前门控，不是最终科学模拟。生成 smoke test 配置时必须在 ConfigVersion `name` 或 `metadata` 中明确标注 `smoke test`、`end_time_seconds=300` 和 `output_interval_seconds=60`；正式运行前应重新生成或激活满足用户目标时长的生产配置。
- 输出空间形态必须和用户目标一致：需要三维风场或热力场时，验证目标是完整三维覆盖；需要某个高度层或剖面时，才使用 `section_*` 截面参数。
- 分析区域和计算区域的区分方法与 WRF 对应 `WorkflowStep` 一致
- 参数必须来自 PALM 官方文档、已验证知识或成功经验；不要凭参数名猜测。若本地知识不足，先使用 Web 工具查询 PALM 官方文档并记录依据
- 不要把 `palm_psolver`、`nx/ny` 和 MPI 核数当成互相独立的参数。运行前必须形成一致组合；不能等 `run_palm` 报 PAC0071、PAC0239 后再补救
- `pavement_pars` 是 static driver 地表属性一致性问题，不是普通 `palm_p3d` 参数。若 PALM 报 `DRV0018` 或 static driver 中 `pavement_type=0` 且缺少 `pavement_pars`，应回到 PALMPY/static driver 生成环节修复，不要在 namelist 中硬塞 `pavement_pars`、`pavement_type`、`pavement_heat_capacity` 等字段。
- 生成 namelist 后必须运行 `validate_palm_config`。如果校验报告指出版本兼容或字符串数组问题，创建新的 ConfigVersion 修复；不要直接启动 `run_palm`。
- 禁止在 namelist 阶段出现“已确认 driver 成功，但连续多轮只搜索/读取知识，不调用 `generate_palm_namelist`”的行为。若 driver 已验收且用户未要求重新规划，下一轮必须调用 `generate_palm_namelist`。

## 生命周期路由

ConfigVersion、配置 Artifact 和 WorkflowStep 的更新统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [字段规则](../lifecycle-management/references/lifecycle-model.md) 与 [关联闭环](../lifecycle-management/references/lifecycle-operations.md)。每次修改创建新 ConfigVersion，不直接覆盖旧版本。

## ConfigVersion

- `generate_palm_namelist` 每次创建新的 `palm_namelist` ConfigVersion；修改已有配置时传入父版本 ID。
- 配置文件由系统写入 `artifacts/configs/{config_version_id}/`，不得指定公共输出目录或覆盖旧版本文件。
- 保存工具返回的 ConfigVersion ID，交给 `palm-namelist-validation` 校验和激活。
- 已激活的 ConfigVersion 是不可变快照；发现配置错误时必须重新调用生成工具创建新的 ConfigVersion，不得用 `execute_python`、`write_file` 或 `ssh_execute` 原地改旧版本文件。
