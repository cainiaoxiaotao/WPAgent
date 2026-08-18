---
name: wrf-namelist-generation
description: 使用 LLM 结合用户约束、官方版本资料、真实成功案例和领域知识，分阶段设计 WPS／WRF namelist。先生成 namelist.wps 并通过 WPS-only 获取真实 met_em 元数据，再生成 namelist.input。需要新建、修改或根据校验错误重新生成 WRF namelist 时使用。
requires_skills:
  - lifecycle-management
step_patterns:
  - generate_namelist
tool_groups:
  - file_control
  - wrf
  - knowledge
  - web
  - execution
---

## 职责

根据当前 `SimulationCase`、输入数据、目标软件版本和可信参考资料，由 LLM 分阶段生成 `namelist.wps` 与 `namelist.input`。本 Skill 负责配置设计与生成，不负责程序化校验，也不执行 WPS／WRF。

## 强制边界

- 先读取 `SimulationCase.metadata.hard_constraints`、`success_criteria` 和 `forbidden_downgrades`，不得为了简化配置而降低用户的时间、区域、分辨率、嵌套或同化要求。
- 第一次执行 domain 计算前必须完成一次相似经验检索。若 planning 已记录参考 SimulationCase 或 ConfigVersion，直接读取这些精确记录；否则调用 `search_knowledge` 搜索区域、分辨率、FDDA 等关键词。没有经验命中也要记录“未命中”，不能直接跳过检索。
- 若当前任务与已验证基线具有相同中心、覆盖范围和目标分辨率，且属于配对、控制或重复实验，默认继承基线的 domain、投影、物理方案和输出设置，只改变本轮实验变量。任何额外扩大计算域或改变物理方案的提议必须给出科学理由和计算量差异，不能静默执行。
- domain 的科学取舍由 LLM 完成，但所有网格算术必须调用 `execute_python` 计算，不得心算、估算或直接照抄历史起点。Python 只返回候选参数和检查结果，不直接改写 namelist。
- domain 设计必须遵循 [domain 设计](references/domain-design.md)。不得把最内层网格数按嵌套比逐层乘回 d01，不得把所有子域 `i_parent_start/j_parent_start` 都写为 1。
- `execute_python` 返回的 domain 结果必须包含 `checks_passed=true`，并列出每层尺寸、嵌套比、起点、四侧边距和失败原因。没有这份结果，禁止调用 `save_namelist_config`。
- 不使用旧 `generate_namelist` 工具，不向工具传递参数 JSON 让代码生成配置。
- 调用 `save_namelist_config` 时可以只传入 `wps_content` 或只传入 `wrf_content`，也可以同时传入两个完整文件。该工具只保存文件并登记 ConfigVersion／Artifact，不会补全或修正参数。
- 首次进入 WRF 配置生成时，默认先只生成 `namelist.wps`，校验通过后交给 `wrf-execution` 调用 `run_wrf(mode="wps_only")` 生成真实 `met_em`。WPS-only 只是 `met_em_metadata` 探测步骤，不是完整执行成功。
- 没有真实 `met_em_metadata` 时，不得猜测 `num_metgrid_levels`、`num_metgrid_soil_levels` 或把 ERA5 原始层数直接写入 `namelist.input`。
- `namelist.input` 必须在读取 WPS-only 返回的 `met_em_metadata` 后生成；`num_metgrid_levels` 和 `num_metgrid_soil_levels` 以 `met_em_metadata` 为准。
- 保存成功不等于配置有效。下一阶段必须加载 `wrf-namelist-validation`，使用代码校验并激活通过校验的版本。
- `apply_changes` 返回 `requires_regeneration` 时，表示 domain／投影候选是允许讨论的结构性修改，但禁止原地覆盖参数。必须以当前有效 ConfigVersion 为父版本，重新计算完整 domain、生成新的 `namelist.wps`／`namelist.input`、创建新 ConfigVersion，并重新执行校验；不得把该状态解释为参数非法或任务失败。
- `apply_changes` 返回 `rejected` 时，说明修改触及用户时间约束或环境绑定参数。必须回到 `SimulationCase.metadata.hard_constraints` 和用户消息确认需求，不得通过手写文件绕过保护。
- 官方模板只提供结构、参数名称和版本基线，不能证明当前配置可运行。服务器成功案例和历史运行配置应从知识库或当前 SimulationCase 获取，不写入本 Skill 的 `templates/`。
- 禁止无停止条件地反复读取模板、FDDA 文档、物理方案规则或经验文件。每类资料在同一阶段最多读取一次；若上下文、`generation_summary`、ConfigVersion、SoftwareRun 或日志已经给出同等事实，应直接复用，不得再次读取。
- 恢复运行时必须先判断当前阶段是否已经具备生成条件。若 WPS-only 已完成，且 `num_metgrid_levels`、`num_metgrid_soil_levels`、domain、时间范围、FDDA obs 文件和参考模板已确认，下一步必须生成并保存 `namelist.input`，不得回到资料收集阶段。
- 读取资料的目的是消除具体不确定项。每次调用 `read_file`、`search_files`、`search_text`、`query_knowledge` 或 Web 工具前，必须能说清楚“本次缺少哪个事实”；若缺少的只是信心，不得继续查资料。
- 不确定参数名称、参数维度、物理方案兼容性或版本支持情况时，必须查证，不得凭记忆杜撰。
- 知识库 topic 不确定时先调用 `search_knowledge` 搜索关键词，再把搜索结果返回的准确 topic 交给 `query_knowledge`；不得把自然语言问题或完整经验标题直接当作 topic 反复查询。
- 新增 namelist 参数前必须有证据来源：本地官方模板、已读取的成功案例、知识库条目、NCAR 官方文档或 `wrf-model/WRF` 官方仓库。若无法查到参数存在、适用版本和当前场景必要性，不得加入。
- `nproc_x`、`nproc_y`、`comm_start`、`nest_pes_x`、`nest_pes_y` 等 MPI／嵌套通信相关参数属于运行层参数，默认不要由 LLM 写入 namelist。只有在官方资料或当前服务器成功案例明确要求、且说明必要性后，才允许添加或修改。
- 普通短时天气模拟默认在 `&physics` 中显式写入 `ghg_input = 0`。只有用户明确要求气候情景／逐时变温室气体，或目标成功案例明确需要时，才允许设置 `ghg_input = 1`；此时必须在 `generation_summary` 说明运行目录需要精确文件名 `CAMtr_volume_mixing_ratio`。
- 不要为了解决 `CAMtr_volume_mixing_ratio` 文件缺失而添加无证据参数，例如 `cam_abs_dim1`、`cam_abs_dim2`。这类错误应交给 `wrf-execution` 的运行目录依赖检查或 `recovery-management` 处理。

## Web 补偿

当本地模板、知识库或目标版本信息不足时，先用 `web_search` 限定 NCAR 官方站点和 `wrf-model` 官方 GitHub 仓库，再用 `fetch_webpage` 阅读正文；只有普通抓取失败时才使用 `browser_read_page`。具体触发条件和查证边界见 [资料查找与 Web 补偿](references/source-retrieval.md)。

## 执行流程

1. 读取当前 SimulationCase、WorkflowStep、用户硬约束和已就绪输入产物。
2. 调用 `check_remote_env(project_id, conversation_id, simulation_case_id)` 并保存当前 SimulationCase 的环境快照；没有成功快照时，不得根据猜测生成版本相关参数。
3. 按 [资料查找与 Web 补偿](references/source-retrieval.md) 确定目标 WRF／WPS 版本，并收集官方模板、知识库成功案例和版本文档。
4. 先读取 [官方模板清单](templates/README.md)，只使用清单中列出的真实文件名；不得猜测 `namelist.input.em_real.default`、`namelist.wps.default` 等不存在的路径。
5. 按 [生成流程](references/generation-workflow.md) 选择生成基线。优先读取与目标版本一致的官方模板，再吸收与当前任务相近的成功案例；在完成该步骤和经验检索前，不得调用 domain `execute_python`。
6. 按 [恢复与去重规则](references/resume-and-dedup.md) 判断当前阶段缺少哪些事实；若事实已经齐备，跳过资料读取，直接进入生成或保存。
7. 按 [参数分类](references/parameter-categories.md) 整理参数来源，按 [domain 设计](references/domain-design.md) 提出 domain 候选，并调用 `execute_python` 完成确定性计算。计算未通过自检时先修正候选，不保存 ConfigVersion。
8. 任务需要选择或修改物理方案时，读取 [物理方案选择](references/physics-selection.md)。若同一阶段已读取并形成选择结论，不得重复读取。
9. 用户要求雷达融合、FDDA 或 obs nudging 时，必须读取 [FDDA 配置](references/fdda-namelist.md)。若同一阶段已读取并形成 FDDA 参数结论，不得重复读取。
10. 第一阶段由 LLM 使用已通过脚本自检的 domain 结果生成完整、可追溯的 `namelist.wps`，不得仅输出参数摘要或局部片段。`generation_summary` 必须记录本轮 domain 计算结果。
11. 保存并校验 `namelist.wps` 后，加载 `wrf-execution`，调用 `run_wrf(mode="wps_only")`。WPS-only 成功后读取返回的 `software_run_id` 和 `met_em_metadata`。
12. 第二阶段回到本 Skill，基于原 `namelist.wps`、WPS-only 的 `met_em_metadata`、用户硬约束和参考资料生成完整 `namelist.input`。保存 WRF 配置时传入 `parent_wps_config_version_id`，保留 WPS 配置关联。
13. 第二阶段保存成功后，先把 `wrf-namelist-generation` 对应 WorkflowStep 更新为 `completed`，再加载 `wrf-namelist-validation`，使用同一 WPS ConfigVersion 和新的 WRF ConfigVersion 做成对校验。校验通过后交给 `wrf-execution`，调用 `run_wrf(mode="real", source_wps_software_run_id="<WPS-only SoftwareRun ID>")`。
14. 校验失败时，以被拒绝版本为父版本重新进入本 Skill，不覆盖旧文件。修复必须遵循校验报告的字段边界：若只报告嵌套起点错误，本轮固定 `e_we/e_sn`、投影、分辨率和嵌套比，只重算起点；不得同时改动多个未报错参数。
15. 同一 domain 错误连续出现两次，或连续三个 rejected ConfigVersion 的目标域中心偏差没有减小，立即停止盲目重试，加载 `recovery-management` 汇报证据和阻塞点。

## 参考文件

- [generation-workflow.md](references/generation-workflow.md)：从选择资料到生成完整文本的步骤。
- [resume-and-dedup.md](references/resume-and-dedup.md)：恢复运行、避免重复读取资料和判断生成条件的规则。
- [source-retrieval.md](references/source-retrieval.md)：本地资料、官方网页和浏览器工具的使用顺序。
- [parameter-categories.md](references/parameter-categories.md)：WPS／WRF 参数类别、来源和参数维度。
- [domain-design.md](references/domain-design.md)：嵌套网格、投影、空间覆盖和时间步的 LLM 设计规则。
- [physics-selection.md](references/physics-selection.md)：根据任务重点选择物理方案的规则。
- [fdda-namelist.md](references/fdda-namelist.md)：雷达 FDDA／obs nudging 的配置与跨阶段约束。
- [output-contract.md](references/output-contract.md)：保存工具的输入、输出和版本交接规则。
- [官方模板清单](templates/README.md)：Skill 内置的 WRF／WPS 官方版本模板及其用途。
- [WPS 官方模板目录](templates/wps/)：WPS 默认模板和全参数参考。
- [WRF 官方模板目录](templates/wrf/)：`em_real` 默认模板和官方参数示例。

## 生命周期路由

ConfigVersion、Artifact 和 WorkflowStep 的更新统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md)。每次生成或修改都创建新的 WPS／WRF ConfigVersion，不直接编辑旧版本文件或生命周期 JSON。
