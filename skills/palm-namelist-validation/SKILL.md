---
name: palm-namelist-validation
description: PALM namelist 校验 — 配置与 driver Artifact 一致性检查
requires_skills:
  - lifecycle-management
tool_groups:
  - palm
  - knowledge
---

## 职责

校验 PALM namelist 与 driver `Artifact` 是否满足网格、时间、输出和物理一致性要求，是 PALM 运行前的严格 gate。

本 Skill 必须读取 [PALM driver 与网格契约](../palm-driver-generation/references/palm-driver-contract.md)。`validate_palm_config` 通过只说明配置文件本身可接受；PALM 执行前还必须确认 static driver、dynamic driver 和 namelist 三者契约一致。

## 进入条件

palm-namelist-generation 完成后，palm-execution 之前。

## 执行流程

1. **读取 Artifact**：获取 PALM namelist、static/dynamic driver `Artifact`
2. **执行校验**：
   - namelist 格式校验
   - 网格一致性（driver 与 namelist 的网格数、分辨率匹配）
   - PALM 官方索引一致性：namelist `nx/ny` 对应 driver `x/y = nx+1/ny+1`
   - 时间覆盖一致性（driver 时间范围覆盖模拟周期）
   - dynamic driver 的垂直层数和初始化变量完整性
   - 辐射方案依赖检查；`rrtmg` 必须具备 `_rlw`、`_rsw` 公共输入
   - 输出变量配置合理性
   - 物理开关兼容性
3. **处理结果**：
   - error → 回到 palm-namelist-generation 修复
   - 通过 → 更新当前 `WorkflowStep`，进入 palm-execution

## 关键工具

- `validate_palm_config`：PALM 配置版本文件校验，并登记 validation Artifact
- `search_knowledge`：查询校验规则

## 注意事项

- 禁止跳过校验直接运行 PALM
- driver `Artifact` 与 namelist 的网格不一致是典型的运行时崩溃原因
- `validate_palm_config` 通过只表示配置版本自身可解析；`run_palm` 还会执行配置与实际 driver 的最终联合校验，联合校验失败时不得绕过
- 若 static driver 与 dynamic driver 不一致，或任一 driver 与 namelist 不一致，不能通过手工复制、改名或路径替换绕过；必须回到对应 driver 或 namelist 生成阶段创建新版本。

## 生命周期路由

配置校验、激活和 WorkflowStep 状态统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [ConfigVersion 规则与业务阶段判定](../lifecycle-management/references/lifecycle-operations.md)。校验 Tool 维护 ConfigVersion；不要直接编辑版本记录。

## ConfigVersion

- 对 `palm_namelist` 使用 `validate_palm_config`，传入对应 ConfigVersion ID。
- 工具会登记 validation Artifact，并将该版本更新为 `validated` 或 `rejected`。
- 校验通过后，`validate_palm_config` 会自动激活该配置版本，不要重复调用不存在的独立激活工具。
