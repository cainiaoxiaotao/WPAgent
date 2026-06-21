# wrf-retry-management Skill 规划

## 当前定位

`wrf-retry-management` 是 WRF 诊断之后的重试编排阶段。

它负责根据诊断结果决定是否重试、从哪个阶段重试、如何保留失败记录、如何限制重试次数。它不负责具体生成 namelist 或提交作业，而是管理重试策略和状态流转。

它是 WRF 子流程内部的局部再规划器，不是 `simulation-planning` 的替代品。

## 类型定义

```text
Skill：wrf-retry-management
Capability：wrf_retry_management
主要 Tools：case_control、plan_control、artifact_control、job_control、wrf_control、simulation_status
核心 action：wrf_control(action="prepare_retry")
运行位置：wrf-diagnosis-and-repair 之后，回到 WRF 合适阶段之前
```

## 目标

```text
将诊断修复建议转化为受控重试计划，避免无限循环和不可追踪的覆盖修改。
```

具体目标：

- 读取 diagnosis report。
- 判断是否允许自动重试或需要用户确认。
- 选择回退阶段：namelist generation、validation、execution、output collection。
- 生成 retry plan。
- 记录 retry attempt。
- 绑定失败产物和修复建议。
- 更新 case、plan、job 状态。
- 限制重试次数和重复失败。

## 规划边界

`wrf-retry-management` 只能在既有 case 和既有全局 plan 的边界内，调整 WRF 子流程的局部流转。

允许调整：

| 范围 | 示例 |
|---|---|
| WRF 子阶段路由 | 回到 `wrf-namelist-generation`、`wrf-namelist-validation`、`wrf-execution`、`wrf-output-collection`。 |
| WRF retry attempt | 创建新的 `wrf_retry_id` 和新的 `wrf_run_id`。 |
| WRF 参数修复 | 应用 diagnosis report 中允许的参数修复建议。 |
| WRF artifact 版本 | 创建新的 namelist、validation、run、output artifact 版本。 |
| WRF 阶段状态 | 更新 WRF 相关 plan stage 和 job 状态。 |

禁止调整：

| 范围 | 原因 |
|---|---|
| `project_id` | 属于项目隔离层，不应由 WRF retry 修改。 |
| `case_id` | case 已由 `simulation-planning` / `case_control` 建立。 |
| 用户原始模拟目标 | 例如高温、降水、风场等 objective。 |
| 目标区域 `target_area A` | 用户真正关心的目标区域不可缩小或替换。 |
| 目标时间 `target_time B` | 用户真正关心的目标时间不可缩短或替换。 |
| workflow 类型 | 不能把 WRF-only 改成 WRF→PALM，或反向修改。 |
| PALM 阶段计划 | WRF retry 不直接规划 PALM 子流程。 |
| 全局任务完成标准 | 不应改变用户要求的最终交付物。 |

特殊情况：

```text
wrf-retry-management 不负责提出扩大区域或扩展时间的建议。
这类建议只能来自 wrf-diagnosis-and-repair 的 diagnosis report。
```

如果 diagnosis report 明确建议：

```text
扩大 simulation_domain C，且 C 覆盖 target_area A；
扩展 simulation_time D，且 D 覆盖 target_time B；
```

那么 `wrf-retry-management` 可以进行边界校验和确认流程。

它必须校验：

- `domain_coverage_check.covers_target_area == true`。
- `time_coverage_check.covers_target_time == true`。
- 存在 resource impact 估算。
- `requires_confirmation == true` 时必须等待用户确认。
- 扩展后的 C / D 不改变用户目标 A / B。

如果诊断结果表明必须修改用户目标、替换目标区域、缩短目标时间、替换时间范围、改变数据来源或 workflow 类型，`wrf-retry-management` 必须返回：

```json
{
  "status": "return_to_global_planning",
  "recommended_next_stage": "simulation-planning",
  "reason": "修复需要改变全局 case 定义，超出 WRF retry 边界。"
}
```

不能在 WRF retry 阶段悄悄修改全局 case。

## 不负责的内容

- 不直接改 namelist。
- 不直接运行 WRF。
- 不直接诊断日志。
- 不删除失败 trial。
- 不创建新 case。
- 不修改 project_id、case_id、模拟目标、target_area A、target_time B 或 workflow 类型。
- 不自行提出 simulation_domain C 或 simulation_time D 的扩展建议。
- 只能校验和执行 diagnosis report 中已经提出的 C / D 扩展建议。
- 不规划 PALM 子流程。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "diagnosis_artifact": {
    "artifact_id": "wrf_diagnosis_v1",
    "status": "available"
  },
  "recommended_fixes": [
    {
      "target_stage": "wrf-namelist-generation",
      "change_type": "parameter_update",
      "params": {"time_step": 60}
    }
  ]
}
```

## 输出

```json
{
  "status": "retry_planned",
  "case_id": "chengdu_heat_202407",
  "retry_id": "wrf_retry_002",
  "retry_from_stage": "wrf-namelist-generation",
  "retry_reason": "time_step 过大导致 CFL 风险",
  "required_user_confirmation": false,
  "next_stage": "wrf-namelist-generation"
}
```

需要确认：

```json
{
  "status": "needs_confirmation",
  "case_id": "chengdu_heat_202407",
  "questions": [
    "该 case 已失败 3 次，是否继续按建议降低分辨率后重试？"
  ],
  "next_stage": null
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/wrf_retry_management/
  __init__.py
  engine.py
  models.py
  diagnosis_reader.py
  retry_policy_checker.py
  retry_plan_builder.py
  attempt_registry.py
  stage_router.py
  state_updater.py
  config/
    retry_policy.yaml
    stage_routes.yaml
    confirmation_rules.yaml
  schemas/
    wrf_retry_request.schema.json
    wrf_retry_plan.schema.json
    wrf_retry_result.schema.json
```

## Tool 使用原则

```text
case_control
plan_control
artifact_control
job_control
wrf_control
simulation_status
```

目标 action：

```text
wrf_control: prepare_retry、apply_retry_decision
plan_control: create_retry_plan、update_stage
case_control: register_retry_attempt
```

默认不启用 `web_control`，外部查询应在诊断阶段完成。

## 重试策略

建议规则：

- 同一失败类型连续重试达到阈值后必须用户确认。
- 降低分辨率、扩大 domain、改变物理方案等高影响修改必须确认。
- 所有 retry attempt 必须保留原始失败产物。
- 不允许覆盖旧 namelist artifact，应生成新版本。
- 不允许无 diagnosis report 的盲目重试。
- 不允许跨越 WRF 子流程边界修改全局 case。
- 如果修复建议要求修改全局目标、target_area A、target_time B 或 workflow，必须返回 `simulation-planning`。
- 如果修复建议要求扩大 simulation_domain C 或扩展 simulation_time D，必须确认 C 覆盖 A、D 覆盖 B，并进行资源影响确认。

## 状态流转

```text
new_stage
  ↓
diagnosis_loaded
  ↓
retry_policy_checked
  ↓
retry_plan_built
  ↓
needs_confirmation 或 retry_planned
  ↓
handoff_to_target_stage
```

## 当前阶段结论

```text
wrf-retry-management = 根据诊断结果生成受控 WRF 重试计划，并路由回正确阶段。
```

当前规划只定义目标架构，不表示已经实现。
