---
name: wrf-output-validation
description: WRF 输出验证 — L1/L2/L3/L4 分级验证，决定是否进入 PALM、场景化优化、可视化或报告流程
requires_skills:
  - lifecycle-management
step_patterns:
  - validate_output
  - validate_wrf
  - validate_palm_output
  - validate_palm_era5
  - extract_metrics
  - check_guard
  - check_requirement
  - inspect_wrfout
  - inspect_palm_output
  - validate_namelist_config
tool_groups:
  - wrf
  - knowledge
---

## 职责

对下载的 WRF 输出做分级验证（L1 完整性/L2 物理合理性/L3 交叉验证/L4 用户自定义验证），确认 WRF 结果是否满足后续使用要求（进入 PALM、场景化优化、可视化或报告）。

验证的最高标准是用户需求，而不是“程序是否跑完”。如果用户要求 1 km 分辨率、指定时间段、特定 domain、雷达融合、WRF4PALM 驱动场或指定变量集合，验证必须逐项确认这些要求已经由当前 `SoftwareRun` 的输出满足。

## 分文件

- 需要执行或解释 L1/L2/L3/L4 验证、ERA5/雷达交叉验证、用户自定义验证、guard/requirement gate 时，读取 [WRF 验证门控](references/validation-gates.md)。

## 进入条件

wrf-output-collection 完成后，palm-driver-generation 或 diagnosis 之前。

验证前必须读取当前 `SimulationCase.metadata.success_criteria`、`hard_constraints` 和 `forbidden_downgrades`。这些字段优先级高于“文件存在”。

## 执行流程

### L1：数据完整性验证

1. 从当前 SoftwareRun 关联的 `wrf_output` Artifact 获取本地真实位置，再确认 wrfout 文件存在、非空、可读（xarray 可打开）；禁止重建或猜测目录名
2. 检查 NetCDF 结构：
   - 时间维度稳定
   - 关键变量存在（T2、U10、V10、PBLH、RH、RAINC、RAINNC 等）
   - 无全 NaN 或全零变量（静默崩溃信号）
3. 检查 rsl 日志中是否有未报告的错误信号
4. 检查输出是否来自当前 `SoftwareRun` 对应的本地归档和远程运行目录，禁止使用旧运行输出
5. L1 不通过：不继续 L2/L3/L4，直接加载 `recovery-management` 进行恢复路由

### L2：物理合理性验证

6. 检查关键变量范围：
   - T2（2m 温度）：-50°C ~ 60°C（合理范围）
   - U10/V10（10m 风速）：0 ~ 100 m/s
   - PBLH（边界层高度）：正值
   - RAIN（降水）：非负
7. 检查输出时间覆盖是否满足 `SimulationCase` 要求。用户要求 12:00 到 18:00 时，只生成 12:00 到 13:00 不算成功
8. 检查空间分辨率和 domain 是否满足用户要求。用户要求 1 km 时，只生成 3 km 不算成功
9. L2 不通过：加载 `recovery-management` 进行恢复路由

### L3：交叉验证

10. 对比 ERA5 或观测数据（如有），评估模拟偏差
11. 如果用户要求雷达融合，检查 FDDA 是否启用、观测是否被读入、输出是否覆盖雷达融合目标
12. 交叉验证必须考虑参考数据与 WRF 输出的代表尺度。ERA5 约为再分析网格尺度，不应直接用来判定 1 km 细网格 `d04` 的逐点误差失败
13. 若参考数据和目标 domain 分辨率差异显著，优先选择与参考数据尺度更接近的外层 domain 对比；若必须评价细网格，则先做空间聚合、站点/雷达对比或 L4 专项验证
14. 检查 PALM 后续所需变量是否全部存在
15. 生成 validation `Artifact`，记录验证结果

### L4：用户自定义验证

16. 当用户提出 L1/L2/L3 之外的验证目标时，必须作为 L4 处理，例如热岛强度、指定点位时间序列、边界层高度日变化、有无 FDDA 对比、雷达风廓线专项一致性或 PALM 驱动适用性专项检查
17. L4 不替代 L1/L2/L3。除非用户明确只要求专项检查，否则标准验证流程仍需先完成 L1、L2、L3
18. L4 开始前先判断需要哪些输入数据、变量、时间范围、空间范围和参考数据；缺数据时将当前 WorkflowStep 标记为 `blocked`，说明缺失内容
19. L4 必须有可追溯证据：使用已有工具、脚本结果文件或明确的文件/变量检查结果，不得只凭主观判断
20. L4 结果必须通过 `validate_output(level=4)` 或 `register_artifact` 生成 validation `Artifact`
21. 如果 L4 是用户硬性成功标准，则 L4 不通过时不能把 `SimulationCase` 视为完成

### 验证后交接

22. 标准 WRF 独立模拟完成 L1～L4 后，下一步加载 `simulation-optimization`，进行场景化科学审阅和优化建议。
23. WRF→PALM 流程中，当前 WRF 输出通过驱动适用性 gate 后继续 `palm-driver-generation`；整体优化审阅放在最终 PALM 输出验证之后。
24. 验证失败时仍先加载 `recovery-management`，不能把运行错误当成优化问题。

## 关键工具

- `validate_output`：执行输出验证
- `inspect_wrfout`：检查 wrfout 变量和属性
- `check_guard` / `check_requirement`：需求契约检查

## 注意事项

- WPS 结果通常只是 WRF 的中间结果。除非用户明确只要求 WPS，否则不能把 met_em 生成当成完整模拟成功
- 验证结论必须分为 succeeded / incomplete / failed / blocked。只要用户硬约束未满足，就不能返回 succeeded
- WRF→PALM 链路中，L1/L2/L3 全部通过才可进入 palm-driver-generation；如果用户指定了 L4 专项验证，还必须完成该 L4
- L1 不通过时应先诊断而非重跑（可能是收集问题）
- L2 检查阈值因区域和季节而异，参考知识库
- ERA5 L3 对比如果返回 `status="incomplete"` 且原因是 `scale_mismatch`，这不是 WRF 失败，而是验证方法不充分；应补做匹配尺度验证或 L4 专项验证
- `inspect_wrfout` 等只读检查失败不改变 WorkflowStep 或 SimulationCase；先使用 artifact_id 或 software_run_id 重新解析真实路径。
- PALM 所需最小变量集：U、V、W、PH、PHB、T、QVAPOR、PBLH

## 生命周期路由

验证证据、WorkflowStep 和 SimulationCase 的更新统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [业务阶段与案例完成规则](../lifecycle-management/references/lifecycle-operations.md)。每次 L1/L2/L3/L4 验证都要形成 Artifact，并让工具或 `simulation_control` 更新当前 `WorkflowStep` 的验证进度。只有用户全部原始要求满足时才更新 SimulationCase 为 `completed`。
