# palm-retry-management Skill 规划

## 当前定位

`palm-retry-management` 是 PALM 诊断之后的重试编排阶段。

它负责根据诊断结果决定是否重试、从哪个阶段重试、如何保留失败记录和限制重试次数。

## 类型定义

```text
Skill：palm-retry-management
Capability：palm_retry_management
主要 Tools：case_control、plan_control、artifact_control、job_control、palm_control、simulation_status
核心 action：palm_control(action="prepare_retry")
运行位置：palm-diagnosis-and-repair 之后，回到 PALM 合适阶段之前
```

## 目标

```text
将 PALM 诊断修复建议转化为受控重试计划，支持重新配置、重新生成 driver 或重新运行 PALM。
```

`palm-retry-management` 可以理解为一次 PALM 子流程内部的局部 replanner，但它不是 `simulation-planning` 的替代品。它只能在当前 case、当前用户目标和 PALM 子流程边界内重排后续动作。

## 规划边界

允许修改：

| 范围 | 说明 |
|---|---|
| PALM retry attempt | 创建新的 `palm_retry_id` 和新的 `palm_run_id`。 |
| PALM namelist | 仅限 diagnosis report 指定的参数、输出、时间、资源相关调整。 |
| PALM drivers | 仅限重新生成或重新绑定 static / dynamic driver artifact。 |
| PALM execution | 仅限脚本、资源、队列、环境相关重试。 |
| PALM output collection / validation | 仅限重新收集、重新校验或补齐 reference artifact。 |

禁止修改：

| 范围 | 原因 |
|---|---|
| `project_id` | 属于项目隔离层，不应由 PALM retry 修改。 |
| `case_id` | case 已由 `simulation-planning` / `case_control` 建立。 |
| 用户目标 | retry 只能修复当前目标下的失败。 |
| `target_area` A | 用户真正关心的目标区域不可缩小或替换。 |
| `target_time` B | 用户真正关心的目标时间不可缩短或替换。 |
| Workflow 类型 | 是否 WRF→PALM 属于上层计划。 |
| WRF 已验证输出 | PALM retry 不能自行修改 WRF 结果。 |

关于 C_palm / D_palm：

- `palm-retry-management` 不自行提出扩大 `palm_simulation_domain` C_palm 或延长 `palm_simulation_time` D_palm。
- 如果 diagnosis report 已提出这类修改，retry 只能做边界校验：C_palm 覆盖 A，D_palm 覆盖 B，资源影响已估算，必要确认已完成。
- 如果修改会改变全局工作流或需要重新运行 WRF，应返回 `simulation-planning` 或对应 WRF 阶段。

可能回退阶段：

- `palm-driver-generation`
- `palmpy-workflow`
- `wrf4palm-workflow`
- `palm-namelist-generation`
- `palm-namelist-validation`
- `palm-execution`

不允许回退到未被 diagnosis report 指定的阶段。

driver 重试原则：

- 默认回到 `palm-driver-generation`，由上层重新选择或重新调用 backend。
- 只有 diagnosis report 明确给出 `target_backend` 时，才允许直接路由到 `palmpy-workflow` 或 `wrf4palm-workflow`。
- retry 不能绕过 driver artifact contract validation。
- 如果 backend 需要替换，例如从 `palmpy` 改为未来的 `sandypalm`，必须记录替换原因、输入差异和输出 contract 兼容性。

## 输出

```json
{
  "status": "retry_planned",
  "case_id": "chengdu_heat_202407",
  "retry_id": "palm_retry_002",
  "retry_from_stage": "palm-namelist-generation",
  "retry_reason": "PALM 输出变量配置不足",
  "next_stage": "palm-namelist-generation"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_retry_management/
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
    palm_retry_request.schema.json
    palm_retry_plan.schema.json
    palm_retry_result.schema.json
```

## Tool 使用原则

```text
case_control
plan_control
artifact_control
job_control
palm_control
simulation_status
```

默认不启用 `web_control`。

## 重试规则

- 不允许无 diagnosis report 的盲目重试。
- 不覆盖旧 PALM namelist、driver 或输出 artifact。
- 同一错误连续失败达到阈值后必须用户确认。
- 降低分辨率、扩大域、延长时间、改变物理或输出策略必须记录原因。
- 不允许缩小 `target_area` A 或缩短 `target_time` B。
- 每次重试必须创建 retry attempt 记录。

## 当前阶段结论

```text
palm-retry-management = 根据 PALM 诊断结果生成受控重试计划，并路由回正确阶段。
```

当前规划只定义目标架构，不表示已经实现。
