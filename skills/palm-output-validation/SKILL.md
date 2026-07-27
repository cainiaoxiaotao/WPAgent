---
name: palm-output-validation
description: PALM 输出验证 — L1/L2/L3/L4 分级验证，并把最终结果交给场景化优化审阅
requires_skills:
  - lifecycle-management
step_patterns:
  - validate_output
  - validate_palm_output
  - validate_palm_era5
  - inspect_palm_output
  - check_guard
  - check_requirement
tool_groups:
  - palm
  - knowledge
---

## 职责

对 PALM 输出做完整性、物理合理性、适用性和用户专项验证，决定进入场景化优化或诊断修复。

## 分文件

- 需要执行或解释 PALM L1/L2/L3 验证、PALM vs WRF 交叉验证、guard/requirement gate 时，读取 [PALM 验证门控](references/validation-gates.md)。

## 进入条件

palm-output-collection 完成后，visualization 或 diagnosis 之前。

## 执行流程

### L1：数据完整性验证

1. 确认 PALM 输出文件可读
2. 检查关键变量存在（风速、温度、湍流、建筑相关等）
3. 检查无全 NaN / 全零变量，并检查有效值覆盖率是否符合输出目标
4. 检查输出时间覆盖 `SimulationCase` 要求
5. L1 不通过：加载 `recovery-management` 进行恢复路由

### L2：物理合理性验证

6. 检查关键物理量范围
7. 检查建筑、地表温度、风场等是否合理
8. 检查湍流统计量是否正常
9. L2 不通过：加载 `recovery-management` 进行恢复路由

### L3：适用性验证

10. 确认输出覆盖用户目标区域 `target_area` 和目标时间 `target_time`
11. 评估是否满足绘图和分析需求
12. 生成 validation `Artifact`

### PALM 输出覆盖率规则

- 不能只因为 `OUTPUT/*.nc` 存在就判定 PALM 输出成功。必须检查用户目标变量是否有有效值。
- 如果用户需要完整三维场，`u/v/w/theta` 等目标变量不应只在一个高度层有有效值；若只存在一个 `z` 层有效，优先怀疑 namelist 中误用了 `section_xy`、`section_xz` 或 `section_yz` 截面参数。
- 如果 `theta` 或其它热力变量被列入 `data_output`，但输出全为 FillValue/NaN，则 L1 或 L2 不通过；进入 `recovery-management`，并回到 `palm-namelist-generation` 或 driver 配置环节修复。
- 如果用户明确只要求风场，`theta` 可作为 warning 而不是阻塞；如果用户要求城市热环境、热舒适、边界层热力结构或温度场分析，`theta` 必须通过。
- 验证报告必须明确区分：软件运行完成、文件下载完成、变量完整性通过、科学适用性通过。这四件事不能混为一个“成功”。

### L4：用户自定义验证

13. 对用户明确要求或当前研究场景必须检查、但 L1～L3 未覆盖的目标执行专项验证
14. L4 必须基于本地输出、参考数据、脚本结果或图表证据，并通过 `validate_output(level=4, stage="palm")` 登记 Artifact
15. 缺少必要数据时返回 `incomplete` 或 `blocked`，不能凭主观描述宣称完成

### 验证后交接

16. L1～L4 完成后加载 `simulation-optimization`，进行场景评价、补充验证和优化诊断
17. 验证失败时加载 `recovery-management`，不能把软件或数据错误当成优化问题

## 关键工具

- `validate_output`：首选统一验证入口，保存 L1/L2/L3 validation Artifact
- `validate_palm_output`：PALM 专项补充验证
- `inspect_palm_output`：检查 PALM 输出变量和属性
- `check_guard` / `check_requirement`：需求契约检查

## 注意事项

- 采用和 WRF 相同的 L1/L2/L3/L4 gate 体系
- 城市微气候模拟需特别检查建筑层和地表温度
- 验证不通过时记录具体原因，便于诊断

## 生命周期路由

验证证据、WorkflowStep 和 SimulationCase 的更新统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [业务阶段与案例完成规则](../lifecycle-management/references/lifecycle-operations.md)。只有用户全部原始要求满足时才更新 SimulationCase 为 `completed`。
