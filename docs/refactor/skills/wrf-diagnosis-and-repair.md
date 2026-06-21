# wrf-diagnosis-and-repair Skill 规划

## 当前定位

`wrf-diagnosis-and-repair` 是 WRF 生命周期中的统一诊断阶段。

它负责读取 WRF 配置、校验、执行、监控、收集和输出验证阶段产生的错误证据，定位原因，查询本地知识和外部资料，生成修复建议。它可以提出修改方案，但不直接重试作业；重试编排由 `wrf-retry-management` 负责。

## 类型定义

```text
Skill：wrf-diagnosis-and-repair
Capability：wrf_diagnosis_and_repair
主要 Tools：wrf_control、artifact_control、knowledge_control、web_control、case_control、plan_control、simulation_status
核心 action：wrf_control(action="diagnose")
运行位置：WRF 生命周期中任一可诊断失败之后，wrf-retry-management 之前
```

## 目标

```text
把 WRF 配置、校验、执行、运行、输出收集或输出验证失败转化为可执行的修复建议和重试决策输入。
```

具体目标：

- 读取 generation provenance、namelist validation report、execution preflight report、submission log、scheduler status、rsl、collection report、L1/L2/L3 validation report、run manifest。
- 识别失败阶段：namelist_generation、namelist_validation、execution_preflight、submission、geogrid、ungrib、metgrid、real、wrf、output_collection、output_validation。
- 匹配已知错误模式。
- 查询本地知识库和历史失败案例。
- 必要时通过 `web_control` 查询外部资料。
- 生成结构化 diagnosis report。
- 给出修复建议和推荐回退阶段。

## 诊断入口覆盖范围

`wrf-diagnosis-and-repair` 应覆盖 WRF 全生命周期中的可诊断失败。

应进入诊断的入口：

| 来源阶段 | 典型失败 |
|---|---|
| `wrf-namelist-generation` | 无法生成有效候选配置、参数冲突、生成策略缺少证据、模板渲染失败。 |
| `wrf-namelist-validation` | namelist 硬规则失败、模板未渲染、domain 规则失败、物理组合冲突、数据一致性失败。 |
| `wrf-execution` | preflight 失败、环境不满足、WRF 可执行文件缺失、远程目录不可写、作业提交失败。 |
| `wrf-job-monitoring` | geogrid、ungrib、metgrid、real.exe、wrf.exe 运行失败，调度器失败，日志出现 FATAL / CFL / NaN。 |
| `wrf-output-collection` | 远程输出缺失、下载失败、checksum / size 校验失败、artifact 登记失败、远程清理异常。 |
| `wrf-output-validation` | L1 数据完整性失败、L2 物理不合理、L3 交叉验证失败、PALM 后续变量缺失。 |

不应直接进入诊断的入口：

| 情况 | 应返回阶段 |
|---|---|
| 用户缺少模拟区域、时间或目标 | `simulation-planning` |
| 数据源未选择或数据尚未获取 | `data-preparation` |
| L3 缺少 ERA5 / radar / custom 参考数据 | `data-preparation` |
| 高风险配置需要用户确认 | `simulation-planning` 或当前阶段 confirmation |
| 远程服务器完全不可连接且无可诊断日志 | `environment-setup` 或用户处理 |

诊断阶段不应把“缺少输入”和“需要用户确认”伪装成技术错误。

## 诊断证据来源

不同失败入口需要读取不同证据。

| 证据 | 来源 |
|---|---|
| `generation_provenance` | `wrf-namelist-generation` 参数来源和推荐理由。 |
| `namelist_artifact` | `namelist.wps`、`namelist.input`、模板渲染结果。 |
| `namelist_validation_report` | `wrf-namelist-validation` 输出的 error / warning。 |
| `execution_preflight_report` | `wrf-execution` 运行前检查结果。 |
| `submission_log` | 作业提交命令和调度器返回。 |
| `scheduler_status` | Slurm / PBS / local backend 状态。 |
| `rsl_logs` | `rsl.error.*`、`rsl.out.*`。 |
| `stage_logs` | geogrid、ungrib、metgrid、real、wrf 阶段日志。 |
| `collection_report` | 下载、校验、远程清理结果。 |
| `l1_validation_report` | WRF 输出数据完整性验证。 |
| `l2_validation_report` | 物理合理性验证。 |
| `l3_validation_report` | ERA5 / radar / custom 交叉验证。 |
| `case_memory` | 历史成功和失败案例。 |
| `knowledge_evidence` | 本地知识库和规则文档。 |
| `web_evidence` | 通过 `web_control` 查询的外部证据。 |

## 区域与时间扩展诊断原则

WRF 诊断阶段可以建议扩大模拟区域或扩展模拟时间，但这属于高影响修复建议，必须严格受控。

需要区分用户目标和模式计算配置：

| 概念 | 含义 | 是否可改变 |
|---|---|---|
| `target_area A` | 用户真正关心的目标区域。 | 不可缩小，不可替换。 |
| `simulation_domain C` | WRF 实际计算区域。 | 可扩大，但必须覆盖 A。 |
| `target_time B` | 用户真正关心的目标时间段。 | 不可缩短，不可替换。 |
| `simulation_time D` | WRF 实际积分时间段。 | 可扩展，但必须覆盖 B。 |

诊断阶段允许提出：

```text
扩大 simulation_domain：A → C，其中 C 覆盖 A。
扩展 simulation_time：B → D，其中 D 覆盖 B。
```

诊断阶段禁止提出：

```text
缩小 target_area A。
替换 target_area A。
缩短 target_time B。
替换 target_time B。
为了试探而盲目扩大 C 或 D。
没有资源估算就扩大 C 或 D。
```

允许提出扩展建议的条件：

- 诊断证据表明当前 domain 太小、边界影响目标区、嵌套缓冲不足或 L3 偏差与边界有关。
- 诊断证据表明 spin-up 不足、目标时段前期不稳定或边界时间覆盖不足。
- 有 validation report、日志、物理检查、交叉验证或知识证据支撑。
- 已执行 coverage check，确认 C 覆盖 A，D 覆盖 B。
- 已执行 resource impact 估算。
- 高影响扩展必须要求用户确认。

扩展建议输出示例：

```json
{
  "change_type": "expand_simulation_domain_or_time",
  "target_stage": "wrf-namelist-generation",
  "target_area": {
    "id": "A",
    "description": "成都中心城区"
  },
  "proposed_simulation_domain": {
    "id": "C",
    "reason": "L3 验证显示目标区域可能受边界影响，建议扩大外层 domain。"
  },
  "domain_coverage_check": {
    "covers_target_area": true
  },
  "target_time": {
    "id": "B",
    "start": "2024-07-10T00:00:00",
    "end": "2024-07-12T00:00:00"
  },
  "proposed_simulation_time": {
    "id": "D",
    "start": "2024-07-09T18:00:00",
    "end": "2024-07-12T00:00:00",
    "reason": "增加 6 小时 spin-up。"
  },
  "time_coverage_check": {
    "covers_target_time": true
  },
  "resource_impact": {
    "estimated_runtime_increase": "45%",
    "estimated_storage_increase": "60%"
  },
  "requires_confirmation": true
}
```

这类建议由 `wrf-diagnosis-and-repair` 生成，但是否进入重试，由 `wrf-retry-management` 负责守门。

## Stage-based Issue Resolution Registry

`wrf-diagnosis-and-repair` 应维护一套 WRF 问题-解决方法登记库，但这套库不只用于失败后诊断，也应服务于各阶段的前置预防。

核心原则：

```text
问题-解决方法记录必须按执行阶段分类。
每个阶段在开始前，可以读取适用于本阶段的 confirmed 记录，用于提前规避历史问题。
诊断阶段创建 candidate 记录。
重试成功后更新为 confirmed。
重试失败后更新为 rejected 或增加 failure_count。
```

### 两种使用模式

| 模式 | 使用时机 | 作用 |
|---|---|---|
| `prevention` | 阶段开始前 | 根据历史 confirmed 问题提前生成 warning、约束或参数建议。 |
| `diagnosis` | 失败发生后 | 根据症状、日志、报告匹配历史问题并推荐修复。 |

这意味着 issue registry 不只是“维修记录”，也应该是“避坑手册”。

### 阶段分类

issue 记录必须包含主阶段和适用阶段。

示例阶段：

```text
wrf-namelist-generation
wrf-namelist-validation
wrf-execution
wrf-job-monitoring
wrf-output-collection
wrf-output-validation
```

按阶段分类的用途：

| 阶段 | 可前置读取的问题类型 |
|---|---|
| `wrf-namelist-generation` | 参数缺失、domain 设置、`time_step` 风险、物理方案组合风险。 |
| `wrf-namelist-validation` | 模板占位符、嵌套公式、数据时间间隔、namelist 数据一致性。 |
| `wrf-execution` | 远程环境、WRF 可执行文件、MPI、磁盘空间、提交脚本。 |
| `wrf-job-monitoring` | real.exe 失败、wrf.exe CFL、NaN、segmentation fault。 |
| `wrf-output-collection` | 远程输出缺失、下载中断、checksum 失败、远程清理失败。 |
| `wrf-output-validation` | L1 完整性、L2 物理合理性、L3 ERA5 / radar 交叉验证。 |

### 推荐目录

全局库：

```text
code/V4/knowledge/diagnosis/wrf/
  issue_resolution_registry.jsonl
  issue_resolution_index.json
  indexes/
    by_stage/
      wrf-namelist-generation.json
      wrf-namelist-validation.json
      wrf-execution.json
      wrf-job-monitoring.json
      wrf-output-collection.json
      wrf-output-validation.json
  notes/
    wrf_issue_20260621_001.md
```

项目库：

```text
code/V4/data/projects/{project_id}/diagnosis/wrf/
  issue_resolution_registry.jsonl
  issue_resolution_index.json
  indexes/
    by_stage/
  notes/
```

项目库记录当前项目中发生过的问题。全局库只保存经过确认、可跨项目复用的记录。

### 记录结构

每条记录建议使用结构化 JSONL，Markdown 只作为人类可读补充说明。

```json
{
  "issue_id": "wrf_issue_20260621_001",
  "scope": "wrf",
  "stage": "wrf-namelist-generation",
  "applies_to_stages": [
    "wrf-namelist-generation",
    "wrf-namelist-validation",
    "wrf-job-monitoring"
  ],
  "modes": [
    "prevention",
    "diagnosis"
  ],
  "failure_type": "cfl_risk",
  "trigger_conditions": {
    "inner_dx_m_lte": 1000,
    "time_step_gt_rule": "6 * dx_km",
    "objective": "urban_heat"
  },
  "symptoms": [
    "wrf.exe CFL error",
    "rsl.error.0000 contains cfl"
  ],
  "root_cause": "time_step 相对最内层分辨率过大，导致数值不稳定。",
  "preventive_action": {
    "target_stage": "wrf-namelist-generation",
    "action_type": "parameter_constraint",
    "params": {
      "time_step": "time_step <= 6 * dx_km"
    },
    "message": "生成 namelist 前约束 time_step，避免高分辨率内层 CFL 风险。"
  },
  "repair_action": {
    "target_stage": "wrf-namelist-generation",
    "action_type": "parameter_update",
    "params": {
      "time_step": "reduce"
    },
    "message": "若已出现 CFL 错误，降低 time_step 后重新生成 namelist 并重试。"
  },
  "evidence_artifacts": [
    "wrf_diagnosis_v1",
    "wrf_retry_002"
  ],
  "status": "confirmed",
  "success_count": 2,
  "failure_count": 0,
  "confidence": 0.86,
  "note_path": "notes/wrf_issue_20260621_001.md",
  "created_at": "2026-06-21T00:00:00+08:00",
  "updated_at": "2026-06-21T00:00:00+08:00"
}
```

### preventive_action 与 repair_action

必须区分：

| 字段 | 含义 |
|---|---|
| `preventive_action` | 问题尚未发生时，用于当前阶段提前规避。 |
| `repair_action` | 问题已经发生后，用于诊断修复和重试。 |

例如：

```text
preventive_action：在 namelist 生成前约束 time_step。
repair_action：CFL 已经发生后，降低 time_step 并重试。
```

### 阶段前置读取

每个 WRF 阶段在开始时，都可以按 `applies_to_stages` 查询 confirmed records。

示例：

```json
{
  "stage": "wrf-namelist-generation",
  "context": {
    "location": "成都",
    "objective": "urban_heat",
    "inner_dx_m": 1000,
    "data_source": "ERA5"
  }
}
```

返回：

```json
{
  "preventive_warnings": [
    {
      "issue_id": "wrf_issue_20260621_001",
      "title": "1km 内层 time_step 过大可能导致 CFL",
      "preventive_action": {
        "field": "time_step",
        "rule": "time_step <= 6 * dx_km"
      },
      "confidence": 0.86
    }
  ]
}
```

这类结果可以进入当前阶段的参数推荐、规则检查、preflight 检查或 warning，而不是等失败后再诊断。

### 状态管理

issue-resolution 记录状态：

| 状态 | 含义 |
|---|---|
| `candidate` | 诊断阶段新发现，尚未被成功重试验证。 |
| `confirmed` | 修复方案已通过重试或后续验证。 |
| `rejected` | 修复方案已验证无效。 |
| `deprecated` | 规则过时，不再建议使用。 |

状态流转：

```text
diagnosis creates candidate
  ↓
retry succeeds → confirmed
  ↓
retry fails → rejected 或 failure_count + 1
  ↓
experience-and-evolution 可从 confirmed 记录中生成 Skill candidate
```

`wrf-diagnosis-and-repair` 负责创建 candidate 和读取 confirmed。`wrf-retry-management` 或后续验证阶段负责根据重试结果更新 confirmed / rejected。

## 不负责的内容

- 不直接修改 namelist。
- 不直接提交新作业。
- 不删除失败产物。
- 不发布经验。
- 不代替用户补充缺失的核心需求。
- 不在缺少必需数据时假装已经完成诊断。

## 输入

```json
{
  "case_id": "chengdu_heat_202407",
  "plan_id": "plan_chengdu_heat_202407",
  "failure_source": "wrf_output_validation",
  "error_summary": {
    "phase": "l3_cross_validation",
    "failed_level": "L3",
    "message": "WRF 与 ERA5 近地面风速偏差超过阈值。"
  },
  "artifacts": [
    {"type": "wrf_output_validation", "status": "available"},
    {"type": "wrf_run_manifest", "status": "available"},
    {"type": "wrf_namelist", "status": "available"}
  ]
}
```

## 输出

```json
{
  "status": "diagnosed",
  "case_id": "chengdu_heat_202407",
  "stage": "wrf_diagnosis_and_repair",
  "diagnosis": {
    "failure_type": "cross_validation_failed",
    "phase": "l3_cross_validation",
    "root_cause": "近地面风场与 ERA5 偏差过大，可能与边界层方案或嵌套域设置有关",
    "confidence": 0.78
  },
  "recommended_fixes": [
    {
      "target_stage": "wrf-namelist-generation",
      "change_type": "parameter_update",
      "params": {
        "bl_pbl_physics": 2
      },
      "reason": "L3 风速交叉验证失败，建议回到 namelist generation 重新评估边界层方案。"
    }
  ],
  "next_stage": "wrf-retry-management"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/wrf_diagnosis_and_repair/
  __init__.py
  engine.py
  models.py
  failure_context_loader.py
  stage_failure_router.py
  evidence_collector.py
  issue_registry_reader.py
  issue_registry_writer.py
  issue_matcher.py
  resolution_recorder.py
  validation_report_analyzer.py
  preflight_report_analyzer.py
  collection_report_analyzer.py
  log_analyzer.py
  pattern_matcher.py
  knowledge_evidence_retriever.py
  web_evidence_retriever.py
  root_cause_ranker.py
  repair_recommender.py
  diagnosis_reporter.py
  artifact_registrar.py
  config/
    diagnosis_entrypoints.yaml
    issue_registry_policy.yaml
    error_patterns.yaml
    repair_strategies.yaml
    stage_routes.yaml
    confidence_policy.yaml
    web_query_policy.yaml
  schemas/
    wrf_diagnosis_request.schema.json
    wrf_diagnosis_result.schema.json
    repair_recommendation.schema.json
```

模块职责：

| 模块 | 职责 |
|---|---|
| `stage_failure_router.py` | 根据 `failure_source` 决定诊断路径和需要收集的证据。 |
| `evidence_collector.py` | 收集 provenance、validation report、preflight report、logs、collection report 等证据。 |
| `issue_registry_reader.py` | 按 stage、failure_type、trigger_conditions 读取问题-解决方法记录。 |
| `issue_registry_writer.py` | 写入或更新 issue-resolution 记录。 |
| `issue_matcher.py` | 在 prevention 或 diagnosis 模式下匹配历史问题。 |
| `resolution_recorder.py` | 将诊断、修复建议、重试结果写入 registry。 |
| `validation_report_analyzer.py` | 分析 namelist validation 和 L1/L2/L3 output validation 失败。 |
| `preflight_report_analyzer.py` | 分析环境检查、远程目录、可执行文件、磁盘空间等执行前失败。 |
| `collection_report_analyzer.py` | 分析输出收集、下载、checksum、远程清理失败。 |
| `log_analyzer.py` | 分析 geogrid、ungrib、metgrid、real、wrf 和 rsl 日志。 |
| `repair_recommender.py` | 生成修复建议和推荐回退阶段。 |

## web_control 使用原则

`web_control` 在本阶段可以启用，用于：

- 本地知识库没有匹配错误。
- 错误涉及 WRF、MPI、NetCDF、编译或版本兼容。
- 用户要求查询外部资料。
- 本地诊断置信度低。

网页证据不能直接覆盖结构化规则，必须作为 diagnosis evidence 记录。

## Tool 使用原则

```text
wrf_control
artifact_control
knowledge_control
web_control
case_control
plan_control
simulation_status
```

目标 action：

```text
wrf_control: diagnose、analyze_failure_context、analyze_logs、recommend_repair
web_control: search、open_page、extract_evidence、cite_source
knowledge_control: search_local_knowledge、search_case_memory
```

## 状态流转

```text
new_stage
  ↓
failure_context_loaded
  ↓
stage_failure_routed
  ↓
issue_registry_searched
  ↓
evidence_collected
  ↓
reports_analyzed
  ↓
logs_analyzed_if_available
  ↓
patterns_matched
  ↓
evidence_retrieved
  ↓
root_cause_ranked
  ↓
repair_recommended
  ↓
issue_resolution_recorded
  ↓
handoff_to_wrf-retry-management
```

## 推荐回退阶段

诊断结果必须给出推荐回退阶段，而不是只给自然语言建议。

| 根因类型 | 推荐回退阶段 |
|---|---|
| 用户需求缺失 | `simulation-planning` |
| 数据缺失或参考数据缺失 | `data-preparation` |
| 参数推荐错误 | `wrf-namelist-generation` |
| namelist 规则失败 | `wrf-namelist-generation` 或 `wrf-namelist-validation` |
| 环境 preflight 失败 | `wrf-execution` 或 `environment-setup` |
| 作业提交失败 | `wrf-execution` |
| real / wrf 运行失败 | `wrf-namelist-generation`、`wrf-execution` 或 `wrf-retry-management` |
| 输出收集失败 | `wrf-output-collection` |
| L1 输出完整性失败 | `wrf-diagnosis-and-repair` → `wrf-retry-management` |
| L2 物理不合理 | `wrf-namelist-generation` |
| L3 交叉验证失败 | `wrf-namelist-generation` 或 `data-preparation` |

最终路由由 `wrf-retry-management` 执行。

## 当前阶段结论

```text
wrf-diagnosis-and-repair = 覆盖 WRF 全生命周期可诊断失败，生成有证据支撑的修复建议和推荐回退阶段。
```

当前规划只定义目标架构，不表示已经实现。
