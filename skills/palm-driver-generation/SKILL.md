---
name: palm-driver-generation
description: PALM 驱动场生成 — 编排 static/dynamic driver backend 生成驱动数据
requires_skills:
  - lifecycle-management
step_patterns:
  - generate_palmpy_config
  - generate_wrf4palm_config
tool_groups:
  - palm
  - data
  - knowledge
---

## 职责

选择和编排 PALM driver backend（默认 PALMPY → static driver，WRF4PALM → dynamic driver），生成通过统一 contract 验证的 static/dynamic driver artifact。

## 进入条件

wrf-output-validation 通过后，palm-namelist-generation 之前。

## 执行流程

1. **读取输入**：
   - `SimulationCase` 中的 PALM 目标区域、分辨率、建筑/植被数据需求
   - WRF output validation artifact（如需要 dynamic driver）
   - 数据 artifact（地形、土地利用、建筑数据）
2. **判断 driver 需求**：
   - static driver（地形、建筑、地表属性）→ palmpy-workflow
   - dynamic driver（气象边界条件）→ wrf4palm-workflow
   - 或两者都需要
3. **加载 backend Skill**：
   - static driver → 加载 [palmpy-workflow](../palmpy-workflow/SKILL.md)
   - dynamic driver → 加载 [wrf4palm-workflow](../wrf4palm-workflow/SKILL.md)
4. **校验输出**：确认 backend 输出满足统一 driver artifact contract（覆盖范围、时间范围、变量清单、provenance）
5. **登记 manifest**：登记 driver generation manifest 和 artifact
6. **交接**：更新当前 `WorkflowStep`，进入 `palm-namelist-generation`

## 关键工具

- `generate_palmpy_config`：PALMPY 配置生成
- `generate_wrf4palm_config`：WRF4PALM 配置生成

## 注意事项

- 本阶段不直接实现 PALMPY/WRF4PALM 内部逻辑，由 backend skill 负责
- static driver 和 dynamic driver 的 artifact contract 必须一致，包括中心点、投影、`nx/ny/dx/dy`、垂直高度约定和时间覆盖。static driver 日志中的 `origin_z` 必须传递给 WRF4PALM 的 `palm_z_origin`
- dynamic driver 不得只按“文件存在、NetCDF 可读”验收；关键大气变量必须有有效非填充值，否则回到 [wrf4palm-workflow](../wrf4palm-workflow/SKILL.md)
- static driver 不得只按“文件存在、NetCDF 可读”验收；地形、地表分数和建筑变量必须符合 [palmpy-workflow](../palmpy-workflow/SKILL.md) 的质量检查
- WRF 输出验证不通过时不能进入当前 `WorkflowStep`

## 生命周期路由

本 Skill 的 WorkflowStep、SoftwareRun 和 driver Artifact 状态统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [业务阶段判定与关联闭环](../lifecycle-management/references/lifecycle-operations.md)。不要在本 Skill 内另建状态规则或直接修改记录文件。
