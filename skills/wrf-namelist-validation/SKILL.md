---
name: wrf-namelist-validation
description: WRF namelist 校验 — 语法规则、domain 约束、方案兼容性检查
requires_skills:
  - lifecycle-management
tool_groups:
  - wrf
  - knowledge
---

## 职责

对已生成的 WRF namelist artifact 做程序化校验，确保 namelist 满足 WPS/WRF 的运行要求，不重新生成配置。

## 进入条件

`wrf-namelist-generation` 对应的 `WorkflowStep` 已完成，且当前工作流尚未进入 `wrf-execution`。

校验前必须读取当前 `SimulationCase.metadata.success_criteria` 和 `hard_constraints`，将用户要求作为校验 gate 的一部分。

## 执行流程

1. **读取 artifact**：获取同一轮生成的 WPS／WRF ConfigVersion。`validate_namelist_config` 会自行读取关联 Artifact 中的真实 `namelist.wps` 与 `namelist.input`，不得由 LLM 重写参数 JSON。
2. **执行校验**：调用 `validate_namelist_config` 工具进行：
   - 语法校验：format 是否正确、键值对是否合法。
   - domain 校验：网格数、分辨率、嵌套比例是否符合 WRF 约束。
   - domain 合理性校验：子域不得贴边，d01 不得出现与区域任务不匹配的超大跨度。
   - domain 空间校验：读取 `SimulationCase.metadata.domain_requirement`，确定性复算目标 domain 的真实中心和覆盖范围；中心偏移或覆盖不足属于 error，不能仅凭 WPS／WRF 两个文件参数一致而通过。
   - 物理方案兼容性校验：方案组合是否冲突。
   - 陆面输入兼容性：Noah 等陆面方案要求正的 `num_metgrid_soil_levels`；`fractional_seaice=1` 只能与 Noah LSM（`sf_surface_physics=2`）组合。
   - 数据一致性校验：环境快照中的强迫数据间隔、软件版本和数据路径是否匹配。
   - 运行期依赖校验：`ghg_input` 等参数是否会触发额外 WRF 运行目录依赖；普通短时天气模拟应显式 `ghg_input=0`。
   - FDDA 校验：如果用户要求雷达融合或 `obs_nudge_opt` 启用，检查目标 domain、变量开关和系数、观测覆盖，以及以下硬规则：
     - `fdda_start` / `fdda_end` 使用分钟；3 小时不是 `3` 或 `10800`，而是 `180`。
     - `obs_twindo` 使用小时；30 分钟必须写为 `0.5`。
     - 逐 domain 参数必须有 `max_dom` 个值，单值参数不得展开。
     - `auxinput11_end_h` 使用小时，不得直接复制 `fdda_end`。
     - 只有 `auxinput11_interval_s` 使用秒；不得把秒数写入 `auxinput11_interval`。
     - `obs_dtramp` 非零时必须启用单值 `obs_idynin=1`，并说明退坡结束时刻。
     - 启用温度或水汽 nudging 时必须提供对应正值松弛系数。
     - `.obs` 或 `OBS_DOMAIN*` 条件满足跨阶段要求。
3. **解读结果**：区分 error（必须修复）和 warning（可接受但需注意）。
   - 如果 `domain_geometry` 报告当前嵌套起点已经是确定性最优整数位置，并按父域网格离散容差通过，则接受该 warning。不要为了消除小于半个父域网格对角线的残差继续修改网格数、嵌套起点或创建新 ConfigVersion。
   - 如果用户在 `domain_requirement.tolerance_km` 中显式指定了容差，则严格遵守用户容差；离散容差不得覆盖用户明确要求。
4. **处理失败**：
   - 有 error：回到 `wrf-namelist-generation` 修复，不跳过校验。若 error 只涉及 `domain_geometry` 的嵌套起点，则明确声明本轮冻结 `e_we/e_sn`、`dx/dy`、投影、`parent_id` 和 `parent_grid_ratio`，只允许用 `execute_python` 重算 `i_parent_start/j_parent_start`。
   - 校验器给出建议起点时，先用同一组固定尺寸在 Python 中复算并确认边距，再写入新 ConfigVersion；不得一边采用建议起点，一边改尺寸，导致建议失效。
   - 同一 domain 错误连续出现两次，或连续三个 rejected ConfigVersion 的中心偏差没有减小：停止返回生成阶段，加载 `recovery-management`，不得回退到已失败的旧配置。
   - 全部通过：`validate_namelist_config` 会自动把通过校验的 ConfigVersion 激活；确认返回的 `config_versions` 中 WPS／WRF 都处于 `active` 后，更新当前 `WorkflowStep` 为 `completed`，并建议进入 `wrf-execution`。
   - 如果失败项影响用户硬约束：标记 blocked / failed，不允许自动关闭相关配置后继续。

## 关键工具

- `validate_namelist_config`：直接解析同一次生成的 WPS 和 WRF ConfigVersion，校验真实文件并登记 validation Artifact。
- `activate_config_version`：仅在需要人工指定某个已通过校验的旧版本为 active 时使用；正常校验通过后不需要再手动调用。

不要再要求使用旧计划工具。校验结果应关联到 `ConfigVersion`、`Artifact` 和当前 `WorkflowStep`。

## 注意事项

- 禁止跳过校验直接运行 WRF。
- `max_dom > 1` 时必须存在结构化 `SimulationCase.metadata.domain_requirement`；缺失即为 error，不能退回只检查子域是否越界的旧逻辑。
- warning 不影响运行但应记录，便于后续诊断。
- namelist 校验是 WPS 前的配置 gate。WPS 完成后，`run_wrf` 还会在 `real.exe` 前执行真实 `met_em` 数据 gate。
- `num_metgrid_levels` 和 `num_metgrid_soil_levels` 的最终值必须来自当前 WPS-only 运行返回的真实 `met_em_metadata`，不能用环境预检估算值替代。
- `run_wrf` 会在 `geogrid.exe` 成功后读取目标 `geo_em.d0*.nc` 的真实坐标，再执行第二道空间门禁。该门禁失败时不得继续 ungrib、metgrid 或 WRF。
- 雷达 FDDA 场景中，WPS 前没有 `OBS_DOMAIN*` 是正常的；但必须已经有可追踪的雷达 `.obs`，并确认 `run_wrf` 会在 WPS 后、real.exe 前生成 `OBS_DOMAIN*`。
- warning 不能覆盖硬约束。只要目标分辨率、目标时段、FDDA、后续 PALM/WRF4PALM 需求不满足，就不能进入 wrf-execution。
- WPS-only 前的 WPS 校验必须拦截明显错误 domain，例如 d01 跨度达到数千公里以上、子域 `i_parent_start/j_parent_start` 为 1、子域贴近父域边界等。出现这类 error 时必须回到 `wrf-namelist-generation` 新建配置版本。
- 如果校验报告 `runtime_dependency` warning，不要忽略。进入 `wrf-execution` 前必须确认 `run_wrf` 会做运行目录 preflight；如果出现 `unsupported_parameter` error，必须回到 `wrf-namelist-generation` 删除无依据参数并创建新版本。

## 生命周期路由

配置校验、激活和 WorkflowStep 状态统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [ConfigVersion 规则与业务阶段判定](../lifecycle-management/references/lifecycle-operations.md)。校验 Tool 维护 ConfigVersion；不要直接编辑版本记录。

## ConfigVersion

- 使用 `validate_namelist_config` 时，只传入同一次生成得到的 WPS／WRF ConfigVersion ID；工具不接受 `namelist_json`。
- 工具会登记 validation Artifact；非 active 版本通过后会自动进入 `active`，失败后进入 `rejected`。
- 已经 `active` 的 WPS ConfigVersion 可以和新的 WRF ConfigVersion 成对校验，不要为了校验复制 WPS 副本。
