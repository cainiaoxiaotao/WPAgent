# WRF 重试

本文件用于 WRF 诊断完成后的受控重试、attempt 管理和回退策略。

## 进入条件

WRF 失败已经完成诊断，且存在明确的修复建议或可回退的 `WorkflowStep`。

重试前必须读取当前 `SimulationCase.metadata.hard_constraints` 和 `forbidden_downgrades`，保证重试策略仍然服务于用户原始目标。

## 职责边界

本文件不负责生成 namelist，也不负责提交软件运行。它只负责决定：

- 是否允许重试。
- 从哪个 `WorkflowStep` 重试。
- 如何保留失败记录。
- 如何限制重试次数。
- 是否需要用户确认。

## 执行流程

1. 读取诊断报告，获取失败原因、修复建议和推荐回退步骤。
2. 检查当前 attempt 计数是否超过上限，默认同类错误最多 3 次。
3. 判断修复建议是否具体可行，不能依赖“再试一次”作为修复方案。
4. 确认回退 `WorkflowStep` 合理。
5. 决定行动：
   - 可重试且修复方案明确：准备重试策略，回到指定 `WorkflowStep`。
   - 已达重试上限：标记为不可恢复，通知用户。
   - 需要用户决策：询问用户。
   - 修复方案包含降级：暂停并请求用户确认，不直接执行。
6. 记录重试：
   - 更新 attempt 计数。
   - 保留失败 `SoftwareRun`、失败配置和诊断 artifact。
   - 在目标 `WorkflowStep.metadata` 中记录回退原因和修复措施。

## 可用操作

使用当前已加载业务 Skill 中真实存在的诊断、配置和执行 Tool 完成修复。通过 `workflow_step_id`、新的 `software_run_id`、新的 `config_version_id` 和已有 `artifact_id` 追踪重试链路；不要调用不存在的 retry 工具。

## 注意事项

- 重试不是重新规划；不应重新创建 `SimulationCase`，除非用户明确要启动一个全新的模拟案例。
- 每次重试要保留前一次的失败记录和配置，不要覆盖。
- 不得把降级后的运行记为原任务成功。
- 降级运行如果被用户确认，应记录为新的约束版本或新的 `WorkflowStep.metadata`。
