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

如果 PALM 模拟使用 WRF 结果作为气象边界或初始场，WRF4PALM 是必经步骤，不是可选捷径。不能因为已经存在旧 dynamic 文件、远程目录中有历史文件、用户只说“继续 PALM”，就跳过 `wrf4palm-workflow`。只有本次或明确指定来源的 `run_wrf4palm` 已生成并登记合格的 `palm_dynamic_driver` Artifact 后，才允许进入 PALM namelist 和 PALM 执行。

## 参考文件

- PALM driver 与网格共同规则见 [PALM driver 与网格契约](references/palm-driver-contract.md)。进入 PALMPY、WRF4PALM 或 PALM namelist 之前必须先按该文件统一 `center/proj/nx/ny/nz/dx/dy/dz/time/origin_z` 的解释。

## 进入条件

simulation-planning 已创建 PALM 或 WRF→PALM 工作流，data-preparation 已确认必要输入，且当前步骤位于 palm-namelist-generation 之前。

如果是 WRF→PALM，WRF 输出必须已经完成必要验证，或用户已明确指定一个可复用的 WRF output Artifact。若只有普通 wrfout 文件路径，没有 Artifact、来源链和验证记录，先回到 data-preparation 或 wrf-output-validation。

## 执行流程

1. **读取输入**：
   - `SimulationCase` 中的 PALM 目标区域、分辨率、模拟时段、输出频率、建筑/植被数据需求
   - planning 阶段记录的 PALM 域契约草案
   - WRF output validation artifact（如需要 dynamic driver）
   - 数据 artifact（地形、土地利用、建筑数据）
2. **判断 driver 需求**：
   - static driver（地形、建筑、地表属性）→ palmpy-workflow
   - dynamic driver（气象边界条件）→ wrf4palm-workflow。只要 PALM 需要 WRF 驱动，就必须实际执行 `prepare_wrf4palm_data`、`generate_wrf4palm_config`、`validate_palm_config`、`run_wrf4palm`，并验收新登记的 dynamic driver Artifact
   - 或两者都需要
3. **确定共同域契约**：
   - 按 [PALM driver 与网格契约](references/palm-driver-contract.md) 统一 PALM 最大索引、实际点数、投影、时间和输出间隔
   - 明确用户说的“100×100”是点数还是计算单元；无法确定时在规划摘要中写明 WPAgent 采用的解释
4. **加载 backend Skill**：
   - static driver → 加载 [palmpy-workflow](../palmpy-workflow/SKILL.md)
   - dynamic driver → 加载 [wrf4palm-workflow](../wrf4palm-workflow/SKILL.md)
5. **推荐执行顺序**：
   - 需要真实地形或建筑时，先完成 PALMPY static driver；读取并保存 `origin_z`
   - 再执行 WRF4PALM dynamic driver，并显式使用同一 PALM 域契约和 `origin_z`
   - 若用户提供已验收的 static driver Artifact，可直接复用并进入 WRF4PALM
6. **校验输出**：确认 backend 输出满足统一 driver artifact contract（覆盖范围、时间范围、变量清单、provenance）
7. **登记 manifest**：登记 driver generation manifest 和 artifact
8. **交接**：更新当前 `WorkflowStep`，进入 `palm-namelist-generation`

## 关键工具

- `generate_palmpy_config`：PALMPY 配置生成
- `generate_wrf4palm_config`：WRF4PALM 配置生成

## 注意事项

- 本阶段不直接实现 PALMPY/WRF4PALM 内部逻辑，由 backend skill 负责
- 对 WRF 驱动 PALM 的任务，不允许“复用路径”“手工复制 dynamic 文件”“直接写 PALM 输入目录”替代 WRF4PALM。可以复用已完成的 WRF 输出，但不能跳过从 WRF 输出到 PALM dynamic driver 的转换与 Artifact 登记。
- 用户明确给出已有 WRF4PALM dynamic driver Artifact ID 时，可以复用该 Artifact；否则必须调用 `wrf4palm-workflow` 生成。复用前仍要检查 Artifact 类型、来源链、时间覆盖、空间覆盖和关键变量有效值。
- static driver 和 dynamic driver 的 artifact contract 必须一致，包括中心点、投影、`nx/ny/dx/dy`、垂直高度约定和时间覆盖。static driver 日志中的 `origin_z` 必须传递给 WRF4PALM 的 `palm_z_origin`
- static driver 的 `x/y` 维度必须和 PALM namelist 的 `nx+1/ny+1` 对齐；如果出现 `100×100` 与 `101×101` 这类差异，先回到 PALMPY 输入契约或 static driver 生成修复，不要继续生成 PALM namelist
- dynamic driver 不得只按“文件存在、NetCDF 可读”验收；关键大气变量必须有有效非填充值，否则回到 [wrf4palm-workflow](../wrf4palm-workflow/SKILL.md)
- static driver 不得只按“文件存在、NetCDF 可读”验收；地形、地表分数和建筑变量必须符合 [palmpy-workflow](../palmpy-workflow/SKILL.md) 的质量检查
- WRF 输出验证不通过时不能进入当前 `WorkflowStep`

## 生命周期路由

本 Skill 的 WorkflowStep、SoftwareRun 和 driver Artifact 状态统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [业务阶段判定与关联闭环](../lifecycle-management/references/lifecycle-operations.md)。不要在本 Skill 内另建状态规则或直接修改记录文件。
