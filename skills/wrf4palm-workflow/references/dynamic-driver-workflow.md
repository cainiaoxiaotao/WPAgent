# WRF4PALM dynamic driver 流程

本文件用于将已验证的 WRF 输出转换为 PALM dynamic driver。

## 前置条件

- WRF `SoftwareRun` 已完成，wrfout 已收集为 `Artifact`。
- WRF 输出已通过 `wrf-output-validation` 的关键门控。
- PALM 目标区域和模拟时间在 WRF 输出覆盖范围内。
- 已读取 [PALM driver 与网格契约](../../palm-driver-generation/references/palm-driver-contract.md)。若需要真实地形或建筑，优先使用已验收 static driver 的域契约和 `origin_z`；没有 static driver 时只能使用明确记录的临时高度基准，并在 static driver 完成后复核。

## 工具

- `list_wrf_outputs_for_wrf4palm`：列出可用 WRF 输出。
- `prepare_wrf4palm_data`：将选定 wrfout 复制或整理到 WRF4PALM 输入目录。
- `generate_wrf4palm_config`：生成 wrf4palm.ini。
- `run_wrf4palm`：远程执行 WRF4PALM 插值。

## 流程

1. 用 `list_wrf_outputs_for_wrf4palm` 查询候选 WRF 输出。上游不在当前 Conversation 时，传入它的 `source_project_id`、`source_conversation_id` 和 `source_simulation_case_id`。记录工具返回的完整来源作用域、`software_run_id` 和 `artifact_id`。用户已提供全部 ID 时直接查询指定来源，不要扫描所有项目目录。
2. 保持 Runtime 当前指针指向 PALM SimulationCase。读取上游产物不是切换业务案例，不要调用 `set_runtime_context` 指向 WRF 案例。
3. 确认哪一个 WRF 域覆盖 PALM 区域。一次转换只允许一个域；优先选覆盖目标区域且分辨率最高的域。用 `prepare_wrf4palm_data(wrf_project_id=..., wrf_conversation_id=..., wrf_simulation_case_id=..., wrf_software_run_id=..., wrf_artifact_id=..., wrf_domain="d04")` 准备输入；无法提前确定时可用 `auto`，工具会选择现有输出中编号最大的最内层域。工具会验证 Artifact 确实属于指定 SoftwareRun，优先使用仍存在的远程位置；远程目录已清理时，从本地 Artifact 回传 wrfout，并在当前 PALM 案例登记带完整来源链的 `wrf4palm_input` Artifact。后续必须把这个工具返回的 `artifact_id` 作为 `run_wrf4palm(input_artifact_ids=[...])` 的输入，不要因为输入路径表现为目录就改找旧 dynamic driver。
4. 生成 WRF4PALM 配置，`wrf_output_path` 固定使用 `./wrf_output/`。`palm_nx/palm_ny` 表示 PALM 最大网格索引，工具会把 WRF4PALM 的网格点数推导为 `palm_nx+1`、`palm_ny+1`。`center_lat`、`center_lon`、`palm_nx`、`palm_ny`、`palm_dx_m`、`palm_dy_m`、`palm_proj` 必须来自已验收的 PALM static driver 或同一 PALM 域契约，不得重新估计，不得四舍五入。比如 SimulationCase 写明中心为 `30.54/104.31`，就不能写成 `30.5/104.3`。
5. `palm_z_origin` 必须来自 PALMPY static driver 日志中的 `origin_z` / `Topo shifted down by (origin_z)`。修复或复制 static driver 时应继承原 PALMPY 日志中的 `origin_z`，不要用 `zt` 某个网格点的值替代。如果 static driver 尚未生成，优先使用 `prepare_wrf4palm_data` 返回的 `recommended_palm_z_origin` 作为临时高度基准，并在输出 metadata 中标记为 `temporary_origin_z`。只有明确使用平坦地形且 PALMPY 未发生地形下移时，才允许为 0。
6. `wrf4palm_geostrophic` 优先使用 `z`。只有已有成功案例、日志或文档能证明压力坐标方案更适合当前场景时，才改为 `p`。
7. 用 `validate_palm_config` 校验并激活配置。
8. 用 `run_wrf4palm(input_artifact_ids=[wrf4palm_input Artifact ID])` 执行 dynamic driver 生成。
9. 检查输出时间范围、变量清单、网格、物理范围和 PALM 目标需求是否匹配。
10. 只有预期 dynamic driver 存在、非空、NetCDF 可读，且关键大气变量存在有效非填充值并满足物理范围时才接受工具登记的 `Artifact`。

## Dynamic Driver 质量检查

- 不能只检查文件是否存在或 NetCDF 是否能打开；空 dynamic driver 也可能满足这两个条件。
- 必须检查关键变量至少包括 `init_atmosphere_u`、`init_atmosphere_v`、`init_atmosphere_w`、`init_atmosphere_pt`、`init_atmosphere_qv`。这些变量不能全是 `_FillValue`、`-9999`、NaN 或 mask。
- 必须检查关键变量的基本物理范围。`init_atmosphere_u/v` 的绝对值通常不应超过 80 m/s，`init_atmosphere_w` 的绝对值通常不应超过 20 m/s，`init_atmosphere_pt` 应在 150～380 K，`init_atmosphere_qv` 应在 0～0.08 kg/kg。超过这些范围时不能进入 `palm-execution`。
- 如果 `surface_forcing_surface_pressure` 等近地面变量有效，但大气变量全为填充值，优先怀疑 `palm_z_origin`、垂直坐标或 PALM 域高度设置错误。
- 如果上游 WRF 输出的风、温、湿范围合理，但 dynamic driver 出现极端风速、极端位温或大量填充值，优先判定为 WRF4PALM 配置或转换问题，不要把它归因于 WRF 已失败。
- 如果 dynamic driver 的 `x/y/z/time` 与 static driver 或 PALM namelist 不一致，回到本阶段或 `palm-namelist-generation`，不要进入 `palm-execution`。
- 对复杂地形或 PALMPY 发生地形下移的区域，若 dynamic driver 仅 `init_atmosphere_qv` 在近地层出现小幅负值，而 `u/v/w/pt` 范围合理、WRF 输出本身也合理，可视为 WRF4PALM 近地外推的可修复问题：允许工具对 `qv<0` 裁剪为 `0.0` 后重新验收，并在 Artifact metadata 中记录 repair；不允许用同样方法裁剪风速、位温或大量填充值。

## 注意事项

- 不要在用户或上下文未确定 WRF 输出前直接生成 WRF4PALM 配置。
- WRF 输出验证不通过时，不进入 WRF4PALM。
- PALM 区域必须被 WRF 内层域覆盖，且时间范围必须被 WRF 输出覆盖。
- 本服务器版本不支持 WRF 时间插值。`dynamic_ts_seconds` 不得小于 WRF 原生输出间隔，而且每个请求时次都必须在所选域中真实存在。
- d01～d04 具有不同网格，不能一起传给一次 WRF4PALM 运行。
- WRF4PALM 的输出质量受 WRF 质量限制；不要把 WRF 验证失败的问题推迟到 PALM 相关 `WorkflowStep`。
- WRF4PALM 安装目录、旧 dynamic 文件和其它 SoftwareRun 的文件都不能作为本次成功依据。
- 执行失败时加载 `recovery-management`，读取本次 SoftwareRun 的 `wrf4palm.log`；不得直接在安装目录手改配置后宣称修复。
- 如果 static driver 尚未验收而任务又要求真实地形或建筑，优先回到 [palmpy-workflow](../../palmpy-workflow/SKILL.md) 完成 static driver；不要为了推进流程而提前生成生产 dynamic driver。
