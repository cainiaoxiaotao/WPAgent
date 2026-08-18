# 生成流程

## 1．建立任务事实表

开始生成前，调用 `check_remote_env` 并读取当前 SimulationCase 的 `metadata.environment_snapshot`，然后明确以下事实：用户硬约束、目标时段与时区、目标区域、嵌套层数和分辨率、输入气象数据频率、地理数据路径、目标 WRF／WPS 版本、输出要求、FDDA 要求以及后续 PALM／WRF4PALM 需求。未知信息必须标为未知，不能用看似合理的值掩盖。

## 2．选择资料基线

1. 阅读 [官方模板清单](../templates/README.md)，选择与目标版本一致或最接近的默认模板。
2. 使用 `search_knowledge` 查找同区域、同数据源、同嵌套结构、同物理目标或同 FDDA 模式的成功案例。成功案例用于提供已验证组合，不能覆盖本次用户约束。
3. 按 [资料查找与 Web 补偿](source-retrieval.md) 查证目标版本中的参数名称、参数维度和方案兼容性。
4. 默认模板用于建立文件结构；`all-options` 和 `examples.namelist` 只用于查找候选参数，禁止整份复制到最终配置。
5. 资料读取必须遵循 [恢复与去重规则](resume-and-dedup.md)。如果当前阶段已经具备生成条件，立即停止资料查找并进入配置生成。

## 2.1．资料读取停止条件

资料基线不是越多越好。达到以下条件后，必须停止读取模板、经验和知识库：

- WPS 阶段：用户约束、目标版本、模板文件、domain 计算结果、地理数据路径和输入数据时间范围已经确认。
- WRF 阶段：active WPS ConfigVersion、WPS-only SoftwareRun、`num_metgrid_levels`、`num_metgrid_soil_levels`、domain 尺寸、FDDA obs 文件和目标模板已经确认。
- 修复阶段：校验报告已经指出具体错误字段，并且本轮只需要修复这些字段。

停止条件满足后，下一步只能是生成完整配置文本、调用 `save_namelist_config`，或加载下一阶段 Skill。不得继续以“谨慎”“再确认”“读取同类经验”为理由调用读取工具。

## 3．第一阶段：生成 WPS 配置

1. 只生成 WPS 的 `share`、`geogrid`、`ungrib` 和 `metgrid`，不要同时生成 `namelist.input`。
2. 按 [domain 设计](domain-design.md) 先调用 `execute_python` 计算 domain。必须保留工具返回的 JSON，并确认 `checks_passed=true`；禁止把未经脚本计算的起点写入配置。
3. 每写一个参数，确认其来源属于用户要求、输入数据、目标环境、官方版本规则、成功案例或明确的专业选择之一。
4. 自检 `max_dom`、时间范围、`interval_seconds`、投影、嵌套关系、`e_we/e_sn`、`dx/dy`、`geog_data_res` 和 `geog_data_path`。
5. 调用 `save_namelist_config(wps_content=...)` 保存完整 `namelist.wps`，并在 `generation_summary` 中记录 domain 计算 JSON。
6. 加载 `wrf-namelist-validation`，仅校验 WPS ConfigVersion。若校验出现任何 error，必须回到本 Skill 创建新的 WPS ConfigVersion，不得执行 WPS。
7. WPS 校验通过后，才能加载 `wrf-execution`，调用 `run_wrf(mode="wps_only")`。这是为生成 `met_em_metadata` 的中间探测运行，不代表完整 WRF 执行，也不能报告用户任务成功。
8. 调用 `run_wrf(mode="wps_only")` 前再次确认当前 active WPS ConfigVersion 是刚通过校验的版本；不得使用 rejected、draft 或旧案例中的 WPS 配置。

## 4．第二阶段：根据 met_em 生成 WRF 配置

1. 读取 WPS-only 返回的 `met_em_metadata`，特别是每个 domain 的 `west_east`、`south_north`、`num_metgrid_levels`、`num_metgrid_soil_levels`、首末时刻和文件数量。
2. `namelist.input` 中的 `num_metgrid_levels` 与 `num_metgrid_soil_levels` 必须以 `met_em_metadata` 为准，不得用 ERA5 原始层数或模板默认值猜测。
3. WRF 的 `e_we/e_sn` 应与 WPS 设计保持一致；如果对照 `met_em_metadata`，注意 `met_em` 的 `west_east/south_north` 通常比 WRF 的 `e_we/e_sn` 少 1。
4. 生成 WRF 的 `time_control`、`domains`、`physics`、`fdda`、`dynamics`、`bdy_control` 和 `namelist_quilt`。
5. 保持 WPS 与 WRF 的时间、域数、网格数、嵌套关系、分辨率和输入间隔一致。
6. 未启用的模式不照抄其专用参数；保留某个陌生参数前，先确认目标版本支持且当前任务确实需要。
7. 普通短时天气模拟在 `&physics` 中显式写入 `ghg_input = 0`，避免 WRF 4.4+ 默认读取逐时变温室气体文件。只有气候情景任务或明确成功案例要求时才使用 `ghg_input = 1`，并注明需要运行目录中的 `CAMtr_volume_mixing_ratio`。
8. 不得把运行目录缺文件错误修成无依据参数；例如 `CAMtr_volume_mixing_ratio` 缺失时，不要添加 `cam_abs_dim1`、`cam_abs_dim2`。
9. 调用 `save_namelist_config(wrf_content=..., parent_wps_config_version_id=...)` 保存完整 `namelist.input`。

恢复运行时，如果日志或上下文已经明确记录 `num_metgrid_levels=38`、`num_metgrid_soil_levels=4` 等 met_em 元数据，不要再次读取 `met_em` 头部。直接用这些已确认事实生成 `namelist.input`。

## 5．生成前自检

检查文件是否完整、Fortran namelist 语法是否闭合、单值参数是否误写成多域数组、多域参数长度是否与 `max_dom` 一致、时间范围是否被输入数据覆盖，以及所有硬约束是否仍被满足。该检查不能替代下一阶段的程序校验。

## 6．保存与交接

`reference_files` 记录实际读取的模板、知识文件和官方 URL；`generation_summary` 记录 domain、物理方案、FDDA、版本依据、`met_em_metadata` 依据和仍待校验的假设。第二阶段保存后加载 `wrf-namelist-validation`，使用同一 WPS ConfigVersion 和新的 WRF ConfigVersion 成对校验；通过后加载 `wrf-execution`，调用 `run_wrf(mode="real", source_wps_software_run_id="<WPS-only SoftwareRun ID>")`。

WPS-only 与完整 WRF 的边界必须在回复和生命周期状态中说清楚：WPS-only 只是配置生成链路中的数据探测步骤，成功后应回到本 Skill 继续生成 `namelist.input`；只有 `run_wrf(mode="real")` 完成且输出验证通过，才可能满足用户的 WRF 模拟需求。
