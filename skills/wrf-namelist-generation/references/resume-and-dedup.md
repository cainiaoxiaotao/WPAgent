# 恢复与去重规则

## 目标

本文件用于避免恢复运行后反复读取模板、FDDA 文档、物理方案规则、经验文件或重复探测 `met_em`。资料读取只为补齐缺失事实，不用于反复增强信心。

## 恢复运行的第一步

进入本 Skill 后先判断当前阶段：

1. 若没有 active WPS ConfigVersion，进入 WPS 配置生成。
2. 若已有 active WPS ConfigVersion，但没有 WPS-only SoftwareRun，加载 `wrf-execution` 执行 `run_wrf(mode="wps_only")`。
3. 若 WPS-only 已完成，但没有 WRF ConfigVersion，进入 `namelist.input` 生成。
4. 若已有 WRF ConfigVersion，加载 `wrf-namelist-validation` 校验；不要重新生成配置，除非校验失败。
5. 若配置已校验通过，加载 `wrf-execution` 执行 real／wrf；不要回到资料收集阶段。

## 资料读取停止条件

同一阶段满足以下条件后，必须停止读取资料并进入生成／保存：

- 已确认目标 WRF／WPS 版本和可用模板文件名。
- 已确认用户硬约束，包括时间、区域、分辨率、domain 数、输出频率和是否启用 FDDA。
- WPS 阶段已完成 domain 计算，且 `checks_passed=true`。
- WRF 阶段已确认 `num_metgrid_levels`、`num_metgrid_soil_levels`、`e_we/e_sn`、起止时间和 met_em 覆盖。
- FDDA 阶段已确认 obs 文件、启用 domain、主要半径／时间窗参数和 `auxinput11` 输入策略。
- 物理方案已有保守选择，且没有用户要求或错误报告要求改动。

满足以上条件后，禁止继续读取同类模板、经验或知识库文件。下一步必须调用 `save_namelist_config` 保存完整配置。

## 去重规则

- `templates/README.md` 每个 AgentRun 最多读取一次。
- WPS 模板、WRF 模板在各自阶段最多读取一次。
- `fdda-namelist.md` 在一次 FDDA 配置生成阶段最多读取一次。
- `physics-selection.md` 在一次配置生成阶段最多读取一次。
- 经验文件最多选一到两个最相关文件；读完后必须提炼为本次配置结论，不能继续搜索相似经验。
- `met_em` 元数据已经在日志、SoftwareRun 输出、`generation_summary` 或前一轮回复中明确记录时，不再重新 `ncdump`。

## 允许再次读取的情况

只有以下情况可以再次读取资料：

- 校验工具明确指出某个参数名、分组、维度或版本支持错误。
- WRF／WPS 运行日志出现具体错误，并且错误指向某类 namelist 参数。
- 用户修改了时间、区域、分辨率、domain、物理方案或 FDDA 要求。
- 上一次读取失败、路径不存在，或读取的是错误版本文件。

再次读取前必须说明缺少的事实。例如：“校验报告指出 `obs_rinxy` 维度错误，需要查 FDDA 文档确认该参数是单值还是多域数组。”不能只说“为了谨慎再确认”。

## 生成优先于继续查询

如果当前事实足以生成一个保守、可校验的配置，应先生成并保存，再交给校验工具发现问题。不要试图通过无限查资料一次性得到完美配置。

恢复运行时尤其要遵守这一点：若上一次已完成资料收集，新的用户输入只是“继续”，应直接从下一步动作继续。
