# palm-diagnosis-and-repair Skill 规划

## 当前定位

`palm-diagnosis-and-repair` 是 PALM 运行失败或输出不合格后的诊断阶段。

它负责读取 PALM 日志、输出验证报告和相关配置，定位原因并生成修复建议。重试编排由 `palm-retry-management` 负责。

## 类型定义

```text
Skill：palm-diagnosis-and-repair
Capability：palm_diagnosis_and_repair
主要 Tools：palm_control、artifact_control、knowledge_control、web_control、case_control、plan_control、simulation_status
核心 action：palm_control(action="diagnose")
运行位置：palm-job-monitoring 或 palm-output-validation 失败之后，palm-retry-management 之前
```

## 目标

```text
把 PALM 运行失败、driver 错误、namelist 错误或输出异常转化为有证据支撑的修复建议。
```

具体目标：

- 覆盖 PALM 全生命周期中的失败入口：driver 生成、namelist 生成、namelist 校验、执行提交、作业监控、输出收集、输出验证。
- 读取 PALM 日志、driver provenance、namelist provenance、validation artifact、collection report、L1 / L2 / L3 output validation report 和 run manifest。
- 识别失败类型：配置、driver、资源、数值稳定性、输出异常、数据覆盖不足、参考数据缺失。
- 查询本地知识和历史案例。
- 查询 PALM issue-resolution registry。
- 必要时通过 `web_control` 查询外部资料。
- 生成 diagnosis report。
- 推荐回退阶段和修复策略。

## 诊断入口覆盖范围

| 来源阶段 | 典型问题 | 诊断输出 |
|---|---|---|
| `palm-driver-generation` | backend 选择失败、driver artifact contract 不通过、static / dynamic driver artifact 缺失。 | 回到 `palm-driver-generation` 或 `data-preparation`。 |
| `palmpy-workflow` | PALMPY backend 运行失败、static driver artifact 缺失、建筑/地表数据不一致。 | 回到 `palm-driver-generation`，并指定 static backend retry。 |
| `wrf4palm-workflow` | WRF4PALM backend 运行失败、dynamic driver artifact 时间、边界、变量不一致。 | 回到 `palm-driver-generation`，并指定 dynamic backend retry，或返回 WRF 输出验证。 |
| `palm-namelist-generation` | 输出变量、时间、网格、物理开关配置不合理。 | 回到 `palm-namelist-generation`。 |
| `palm-namelist-validation` | namelist 与 driver 不一致。 | 回到 generation 或 driver workflow。 |
| `palm-execution` | 环境、权限、MPI、NetCDF、提交脚本问题。 | 回到 execution 或环境配置。 |
| `palm-job-monitoring` | 运行失败、数值发散、资源耗尽。 | 回到 namelist、driver 或 execution。 |
| `palm-output-collection` | 输出缺失、下载失败、远程清理风险。 | 回到 collection 或 monitoring。 |
| `palm-output-validation` | L1 / L2 / L3 不通过。 | 回到 namelist、driver、data-preparation 或 retry。 |

## 区域与时间扩展诊断原则

诊断阶段可以提出扩大 `palm_simulation_domain` C_palm 或延长 `palm_simulation_time` D_palm，但必须满足：

- `target_area` A 不可缩小、不可替换。
- `target_time` B 不可缩短、不可替换。
- C_palm 必须覆盖 A，D_palm 必须覆盖 B。
- 扩大 C_palm 或延长 D_palm 必须有明确证据，例如边界影响、spin-up 不足、driver 覆盖不足或验证结果显示目标区受边界污染。
- 必须估算额外计算量、输出大小和资源风险。
- 高成本修改必须进入用户确认或上层 planning review。

`palm-retry-management` 不能自行发明这类扩展建议，只能验证和执行本阶段已给出的诊断建议。

## Stage-based Issue Resolution Registry

`palm-diagnosis-and-repair` 应维护 PALM 问题-解决方法记录库，用于“事后修复”和“事前预防”。

推荐目录：

```text
code/V4/knowledge/diagnosis/palm/
  issue_registry/
    index.yaml
    namelist_generation.yaml
    namelist_validation.yaml
    execution.yaml
    job_monitoring.yaml
    output_collection.yaml
    output_validation.yaml

code/V4/data/projects/{project_id}/diagnosis/palm/
  project_issue_registry.yaml
```

记录结构：

```yaml
id: palm_issue_dynamic_driver_contract_time_mismatch
stage: palm-output-validation
applies_to_stages:
  - palm-driver-generation
  - palm-namelist-generation
  - palm-namelist-validation
  - wrf4palm-workflow
  - palm-output-validation
modes:
  - prevention
  - diagnosis
symptoms:
  - "dynamic driver artifact 的 contract 时间范围短于 PALM 运行时间"
root_cause: "dynamic driver backend 生成时间窗与 PALM namelist 设置不一致"
preventive_action:
  - "生成 namelist 前检查 dynamic driver artifact contract 覆盖 D_palm"
repair_action:
  - "返回 palm-driver-generation，选择合适 backend 重新生成 dynamic driver artifact"
  - "或返回 palm-namelist-generation 缩短 PALM simulation_time，但必须仍覆盖 B"
status: confirmed
evidence:
  - artifact_id: palm_validation_report_v1
```

规则：

- `candidate` 记录不能直接作为自动修复规则，只能作为诊断参考。
- `confirmed` 记录可以被对应阶段 precheck 读取，用于预防。
- `rejected` 或 `deprecated` 记录不能进入自动建议。
- 每次新增或更新记录必须附带 evidence artifact。

## 输出

```json
{
  "status": "diagnosed",
  "case_id": "chengdu_heat_202407",
  "stage": "palm_diagnosis_and_repair",
  "diagnosis": {
    "failure_type": "driver_inconsistent",
    "root_cause": "dynamic driver artifact contract 时间范围与 namelist 不一致",
    "confidence": 0.82
  },
  "recommended_fixes": [
    {
      "target_stage": "palm-driver-generation",
      "target_backend": "wrf4palm-workflow",
      "driver_type": "dynamic_driver",
      "change_type": "regenerate_dynamic_driver",
      "reason": "需要按 PALM namelist 时间重新生成 dynamic driver artifact，并重新通过 contract validation。"
    }
  ],
  "next_stage": "palm-retry-management"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/palm_diagnosis_and_repair/
  __init__.py
  engine.py
  models.py
  failure_context_loader.py
  log_analyzer.py
  pattern_matcher.py
  driver_consistency_analyzer.py
  knowledge_evidence_retriever.py
  web_evidence_retriever.py
  root_cause_ranker.py
  repair_recommender.py
  issue_registry_reader.py
  issue_registry_writer.py
  issue_matcher.py
  resolution_recorder.py
  diagnosis_reporter.py
  config/
    error_patterns.yaml
    repair_strategies.yaml
    issue_registry_policy.yaml
    web_query_policy.yaml
  schemas/
    palm_diagnosis_request.schema.json
    palm_diagnosis_result.schema.json
    palm_issue_record.schema.json
```

## web_control 使用原则

`web_control` 在本阶段可以启用，用于 PALM 版本、driver、MPI、NetCDF、编译和未知报错的外部资料查询。

## Tool 使用原则

```text
palm_control
artifact_control
knowledge_control
web_control
case_control
plan_control
simulation_status
```

## 输出给 retry 的边界

交给 `palm-retry-management` 的 diagnosis report 必须明确：

```text
recommended_retry_from_stage
allowed_change_scope
forbidden_change_scope
requires_user_confirmation
resource_impact
affected_artifacts
```

如果修复建议涉及 WRF 输出、数据准备或全局目标变化，应返回对应上游阶段，不应让 `palm-retry-management` 越界处理。

## 当前阶段结论

```text
palm-diagnosis-and-repair = 诊断 PALM 失败或输出异常，并生成有证据支撑的修复建议。
```

当前规划只定义目标架构，不表示已经实现。
