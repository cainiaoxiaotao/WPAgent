# experience-and-evolution Skill 规划

## 当前定位

`experience-and-evolution` 是一次 WRF/PALM 工作流结束后的经验沉淀和受控进化阶段。

它负责将成功配置、失败诊断、重试过程、验证指标和用户反馈转化为结构化经验、knowledge 条目或 Skill candidate。

## 类型定义

```text
Skill：experience-and-evolution
Capability：experience_and_evolution
主要 Tools：knowledge_control、evolution_control、safe_publish_control、artifact_control、case_control、plan_control、simulation_status
核心 action：evolution_control(action="extract_candidates")
运行位置：visualization-and-reporting 之后，或失败闭环结束之后
```

## 目标

```text
把一次模拟过程中的有效经验转化为可评测、可追溯、可回滚的知识和 Skill 候选。
```

具体目标：

- 读取 case、plan、trace、artifacts、validation reports、diagnosis reports。
- 读取 WRF / PALM issue-resolution registry 中本次 case 新增或命中的记录。
- 总结成功经验和失败经验。
- 识别可复用参数策略、错误模式、修复方法。
- 生成 knowledge entry 或 evolution candidate。
- 标注证据来源和适用范围。
- 进入评测和人工发布流程。

## 不负责的内容

- 不自动发布 Skill。
- 不删除旧知识。
- 不覆盖人工知识。
- 不把未经评测的经验直接用于后续自动决策。

发布和回滚必须通过 `safe_publish_control`。

## 输出

```json
{
  "status": "candidates_created",
  "case_id": "chengdu_heat_202407",
  "stage": "experience_and_evolution",
  "candidates": [
    {
      "candidate_id": "candidate_wrf_chengdu_urban_heat_001",
      "type": "skill_candidate",
      "scope": "wrf_namelist_generation",
      "evidence": [
        "wrf_output_validation_v1",
        "simulation_report_v1"
      ],
      "status": "pending_evaluation"
    }
  ]
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/experience_and_evolution/
  __init__.py
  engine.py
  models.py
  case_trace_reader.py
  outcome_summarizer.py
  pattern_extractor.py
  candidate_builder.py
  evidence_linker.py
  evaluation_planner.py
  artifact_registrar.py
  config/
    extraction_policy.yaml
    candidate_types.yaml
    evidence_requirements.yaml
  schemas/
    experience_extraction_request.schema.json
    evolution_candidate.schema.json
    experience_extraction_result.schema.json
```

## Tool 使用原则

```text
knowledge_control
evolution_control
safe_publish_control
artifact_control
case_control
plan_control
simulation_status
```

其中：

- `knowledge_control`：写入结构化经验或查询已有知识。
- `evolution_control`：创建、评测、匹配候选。
- `safe_publish_control`：处理发布、回滚、删除等高风险动作。

默认不启用 `web_control`。

## 经验类型

```text
success_pattern：成功配置和适用条件
failure_pattern：失败模式和触发条件
repair_strategy：修复方案
parameter_strategy：参数选择策略
workflow_note：流程注意事项
plotting_style：绘图规范
data_source_note：数据源经验
```

## Issue Registry 与进化关系

`experience-and-evolution` 应把诊断阶段维护的 issue-resolution registry 作为重要输入，但不能绕过评测直接发布成新 Skill。

处理规则：

| 输入 | 处理方式 |
|---|---|
| `candidate` issue record | 汇总证据，等待更多案例或人工确认。 |
| `confirmed` issue record | 可生成 knowledge entry 或 skill candidate。 |
| 多次命中的 confirmed record | 可建议提升为对应阶段 precheck 规则或模板 warning。 |
| `rejected` / `deprecated` record | 只保留追踪，不进入候选。 |

从 issue registry 生成候选时必须保留阶段适用范围：

```json
{
  "candidate_type": "issue_resolution_candidate",
  "source_registry": "wrf",
  "issue_id": "wrf_issue_time_step_too_large",
  "applies_to_stages": [
    "wrf-namelist-generation",
    "wrf-namelist-validation"
  ],
  "evidence_artifacts": [
    "wrf_diagnosis_report_v2",
    "wrf_retry_plan_v2",
    "wrf_output_validation_v3"
  ],
  "status": "pending_evaluation"
}
```

发布前必须回答：

- 该经验是否只适用于某个 project / region / season / model version？
- 是否有足够成功或失败证据？
- 是否应该进入 knowledge、rules YAML、template warning，还是 Skill 说明？
- 是否会导致以后过度保守或过度扩大计算量？

## 受控进化原则

- 经验必须有证据 artifact。
- 候选必须先评测再发布。
- 发布必须可回滚。
- 失败经验不能直接成为默认参数。
- 用户知识、项目知识和自动候选要分层管理。
- 不允许从单次运行直接生成全局硬规则。

## 当前阶段结论

```text
experience-and-evolution = 将模拟过程中的成功、失败和修复经验沉淀为可评测、可追踪、可回滚的知识和 Skill 候选。
```

当前规划只定义目标架构，不表示已经实现。
