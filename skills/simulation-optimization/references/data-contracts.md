# 数据契约

本文件定义每轮优化包的最小结构。字段可以增加，但不得改变已有字段含义。

## evaluation_contract.json

```json
{
  "schema_version": "1.0",
  "contract_id": "contract_...",
  "simulation_case_id": "sim_...",
  "target_model": "WRF",
  "research_goal": "研究问题",
  "evaluation_purpose": "predictive_skill",
  "status": "frozen",
  "comparison": {
    "time_key": "time",
    "alignment": "exact",
    "exclude_initial": true,
    "minimum_common_times": 2
  },
  "objectives": [
    {
      "id": "wind_error",
      "metric_path": "metrics.wind.rmse",
      "direction": "minimize",
      "aggregation": "mean",
      "evidence_role": "independent",
      "unit": "m s-1",
      "scientific_rationale": "风速 RMSE 直接衡量独立观测误差",
      "success_interpretation": "只能支持目标时空范围内的风速误差降低",
      "minimum_effect": {
        "mode": "absolute",
        "value": 0.2
      }
    }
  ],
  "hard_constraints": [
    {
      "id": "outputs_complete",
      "check_path": "checks.outputs_complete",
      "required_value": true,
      "on_failure": "invalid_experiment"
    }
  ],
  "protected_metrics": [
    {
      "id": "large_scale_temperature",
      "metric_path": "metrics.temperature.mean",
      "aggregation": "mean",
      "unit": "K",
      "mode": "max_absolute_change",
      "threshold": 0.5
    }
  ],
  "reference_datasets": [
    {
      "id": "station_holdout",
      "role": "held_out",
      "artifact_id": "art_...",
      "variables": ["temperature", "wind"],
      "metadata_path": "..."
    }
  ],
  "acceptance_requires_independent_evidence": true,
  "stop_conditions": ["目标达到阈值且保护指标通过"]
}
```

`minimum_effect.mode` 只能是 `absolute` 或 `relative_percent`。数值方向由 `direction` 决定，不能用模糊的“0.5”同时表示绝对值和百分比。

`direction` 可以是 `minimize`、`maximize`、`target` 或 `compare`。`compare` 只判断变化是否超过最小效应，不把增减解释为改善。模式内部统计量没有充分科学方向依据时必须使用 `compare`。

## Baseline／Candidate 指标包

```json
{
  "schema_version": "1.0",
  "simulation_case_id": "sim_...",
  "run_id": "swrun_...",
  "config_version_id": "cfg_...",
  "model": "WRF",
  "source_artifact_ids": ["art_wrf_output_..."],
  "generator": {
    "type": "tool",
    "name": "extract_metrics"
  },
  "checks": {
    "config_applied": true,
    "outputs_complete": true
  },
  "records": [
    {
      "time": "2026-05-22T12:00:00Z",
      "metrics": {
        "wind": {
          "rmse": 1.2,
          "mean": 2.4
        },
        "temperature": {
          "mean": 298.1
        }
      }
    }
  ],
  "metric_units": {
    "metrics.wind.rmse": "m s-1",
    "metrics.wind.mean": "m s-1",
    "metrics.temperature.mean": "K"
  },
  "provenance": [
    {
      "reference_id": "station_holdout",
      "role": "held_out"
    }
  ]
}
```

Baseline 与 Candidate 必须使用相同指标定义和单位。场景化脚本负责生成指标值，不负责判定证据状态。

所有时间必须是带 `Z` 或 UTC offset 的 ISO-8601 字符串，并由比较脚本统一转换为 UTC。`metric_units` 的键必须与合同中的 `metric_path` 完全一致。

`generator.type` 可以是 `tool` 或 `script`。使用场景化脚本时必须同时记录脚本文件名和 `script_sha256`，并把该脚本加入最终 `script_paths`。

指标值本体保存在 `records[].metrics` 的嵌套对象中，例如
`{"metrics": {"theta": {"mean": 306.7}}}`；评价合同中的
`metric_path` 和指标包中的 `metric_units` 键使用同一个 dot-path，例如
`metrics.theta.mean`。不要把 `records[].metrics` 改成扁平键，也不要把
`metric_units` 改成嵌套对象。

不同指标可以具有不同时间频率。`records` 使用所有指标时间的并集；某一时刻
没有 d01、d04、观测或参考指标时，省略该指标字段，不填造零值，也不把其他
指标下采样到最低频率。比较器会按 `metric_path` 分别寻找 Baseline 与
Candidate 的共同时间，并在每个目标和保护指标下记录独立的
`time_alignment`。

`run_id`、`config_version_id` 和 `source_artifact_ids` 必须分别等于当前
SimulationCase 中真实持久化的 SoftwareRun、ConfigVersion 和该 Run 的输出
Artifact。它们是生命周期身份，不是显示标签；所有优化文件和 Candidate
目录都必须原样使用，禁止创建短别名。

指标包中的 `source_artifact_ids` 必须是数组，且每个 ID 必须能在当前
SimulationCase 的 Artifact 记录中查到，并且属于对应 SoftwareRun 的输出。
如果某次输出还没有注册为 Artifact，先发布或登记输出 Artifact，再生成指标包。

使用场景化脚本生成指标包时，`generator` 必须写成：

```json
{
  "type": "script",
  "name": "generate_metrics.py",
  "script_sha256": "复制到本轮 optimization_workdir 后的脚本 SHA-256"
}
```

不得把 `execute_python`、`python`、`bash` 或 `ssh_execute` 写成指标生成器。

## hypothesis_cards.json

必须包含 `contract_id` 和假设数组。每张假设卡包含 `hypothesis_id`、问题、证据 Artifact ID、物理机制、替代解释、修改内容、预期响应、证伪条件、保护指标、置信度、成本、风险和重跑 Skill。

## experiment_plan.json

生成 `experiment_plan.json` 前先读取
[ExperimentPlan 模板](../templates/experiment_plan.json)，保留模板中的嵌套结构，
再替换所有 `__...__` 占位符。最终 JSON 中不得残留占位符。

必须使用以下嵌套结构记录 Baseline 和 Candidate。不要另造顶级
`baseline_run_id`／`candidate_run_id` 字段，也不要使用
`software_run_id` 替代 `run_id`：

```json
{
  "schema_version": "1.0",
  "contract_id": "contract_...",
  "hypothesis_id": "hypothesis_...",
  "baseline": {
    "run_id": "swrun_...",
    "config_version_id": "cfg_..."
  },
  "candidate": {
    "run_id": "swrun_...",
    "config_version_id": "cfg_...",
    "execution_mode": "planned_candidate_run",
    "planned_modification": "只描述本 Candidate 的受控修改"
  },
  "user_confirmation": {
    "status": "confirmed",
    "scope": "candidate_execution",
    "action": "run_candidate",
    "message_id": "msg_...",
    "message_content": "用户消息原文",
    "message_sha256": "用户消息 UTF-8 内容的 SHA-256"
  },
  "budget": {},
  "workflow_step_id": "step_...",
  "expected_outputs": []
}
```

`candidate.execution_mode` 只有两种常用值：

- `planned_candidate_run`：本轮要创建并运行 Candidate。`user_confirmation.scope`
  必须是 `candidate_execution`，`action` 必须是 `run_candidate`。
- `existing_candidate_run`：本轮只复用已经完成的 Candidate 输出做离线比较，
  不重新运行求解器。`user_confirmation.scope` 必须是 `candidate_reuse`，
  `action` 必须是 `reuse_candidate`。

当 Baseline 或 Candidate 来自另一个 SimulationCase 时，不要复制旧
SoftwareRun、ConfigVersion 或 Artifact JSON 后把 `simulation_case_id` 改成
当前案例。旧运行仍然属于旧案例，当前案例只能通过 ExternalRef 引用它。
先在当前 SimulationCase 下创建 ExternalRef，再在 `baseline.external_source`、
`candidate.external_source` 或对应指标包的 `external_source` 中记录来源：

```json
{
  "external_ref_id": "eref_...",
  "source_project_id": "proj_...",
  "source_conversation_id": "conv_...",
  "source_simulation_case_id": "sim_...",
  "software_run_id": "swrun_...",
  "config_version_id": "cfg_...",
  "artifact_ids": ["art_..."],
  "software_name": "PALM",
  "copy_policy": "copied_outputs_to_current_workdir",
  "usage": "reuse_completed_candidate_for_offline_comparison"
}
```

ExternalRef 记录中 `provider` 使用 `wpagent`，`ref_type` 使用
`wpagent_software_run`、`wpagent_artifact` 或同类外部引用类型，`metadata`
必须包含与 `external_source` 一致的来源案例、Run、ConfigVersion、Artifact
和模型名称。指标包中的 `source_artifact_ids` 必须能被该 ExternalRef 的
`artifact_ids`、`output_artifact_ids` 或 `source_artifact_ids` 覆盖。

回顾已经运行的 Candidate 时，如果要证明当时的运行授权，则引用当时授权运行
该 Candidate 的消息；如果本轮只是把已有 Baseline/Candidate 结果拿来重新比较，
则引用当前用户允许“复用已有结果／离线比较”的消息。不能用当前“重新比较”
的消息冒充当时的运行授权，也不能把“不要重新运行求解器”的消息写成
`run_candidate`。
Candidate 完成后补充实际 Run／ConfigVersion ID，不覆盖原计划。

`user_confirmation` 必须包含：

```json
{
  "status": "confirmed",
  "scope": "candidate_execution 或 candidate_reuse",
  "action": "run_candidate 或 reuse_candidate",
  "message_id": "msg_...",
  "message_content": "用户消息原文",
  "message_sha256": "用户消息 UTF-8 内容的 SHA-256"
}
```

门禁将其与当前 Conversation 的 `messages.json` 核对，并检查消息语义是否明确授权对应动作。填写消息引用时必须使用 `message_id` 字段，不要使用兼容字段 `id`。最终接受、保留或继续迭代使用 `scope="optimization_decision"`，`action` 必须等于实际决策。运行授权、复用授权与最终接受是不同记录。“只比较”“不替我决定”“先分析”等消息不能作为任何终局决策确认。

## optimization_evidence.json

只能由 `candidate_comparison.py` 生成。必须包含合同、Baseline、Candidate、时间对齐、执行检查、目标结果、保护结果、证据范围、限制和 `evidence_status`。

证据范围：

- `independent_skill`
- `assimilation_fit`
- `sensitivity_or_process`
- `mixed`

证据状态：

- `supported`
- `rejected`
- `inconclusive`
- `invalid_experiment`

## optimization_decision.json

生成 `optimization_decision.json` 前先读取
[OptimizationDecision 模板](../templates/optimization_decision.json)，保留模板中的
字段骨架，再替换所有 `__...__` 占位符。最终 JSON 中不得残留占位符。

```json
{
  "schema_version": "1.0",
  "decision_id": "decision_...",
  "contract_id": "contract_...",
  "evidence_id": "evidence_...",
  "evidence_status": "inconclusive",
  "evidence_scope": "assimilation_fit",
  "simulation_case_id": "sim_...",
  "baseline_run_id": "swrun_...",
  "candidate_run_id": "swrun_...",
  "decision_basis": "candidate_comparison",
  "decision": "request_user_decision",
  "scientific_conclusion": "只陈述证据能够支持的内容",
  "limitations": ["缺少独立观测"],
  "user_confirmation_required": true,
  "script_paths": ["..."],
  "document_paths": {
    "evaluation_contract": "evaluation_contract.json",
    "hypothesis_cards": "hypothesis_cards.json",
    "experiment_plan": "experiment_plan.json",
    "optimization_evidence": "optimization_evidence.json",
    "optimization_decision": "optimization_decision.json",
    "baseline_metrics": "metric_package_baseline.json",
    "candidate_metrics": "metric_package_candidate.json"
  },
  "artifact_ids": ["art_..."]
}
```

`decision` 只能是 `accept_candidate`、`keep_baseline`、`continue_iteration`、`request_more_evidence`、`request_user_decision` 或 `repair_experiment`。

- `request_user_decision`：比较工作已经完成，但用户尚未选择接受、保留或继续；必须设置 `user_confirmation_required=true`，不得附带 `status="confirmed"` 的最终确认。
- `request_more_evidence`：科学上还缺少指定证据，下一步是补充证据，不等同于等待用户在现有结果中作选择。
- `accept_candidate`、`keep_baseline`、`continue_iteration`：都是终局或迭代决策，必须设置 `user_confirmation_required=false`，并填写真实 `user_confirmation`；其中 `user_confirmation.action` 必须与 `decision` 完全一致。
- `repair_experiment`：表示试验无效，需要修复配置、输出或比较流程；不得把它写成用户已接受的最终结果。

Candidate 分支完成 WorkflowStep 前，必须把 Baseline／Candidate 指标包一并交给 `validate_optimization_bundle.py` 核对指纹。

`evidence_status`、`evidence_scope` 和证据文件中的限制必须原样进入决策文件。不得在文字解释中扩大证据范围。

最终报告中的数值必须读取 `optimization_evidence.json` 的
`objective_results`、`protected_metric_results` 和各自的
`time_alignment`。不得把原始输出摘要、绘图统计或另一时间窗口的数值写成
比较器结论。

所有 JSON 和场景化 Python 文件必须以严格 UTF-8 保存。门禁会重新从 `document_paths` 读取文件并与内存中的校验对象比较；非 UTF-8、文件缺失或内容不一致都不能完成步骤。

`decision_basis` 有两种：

- `baseline_review`：用户接受当前 Baseline，不要求创建虚假的 Candidate 文件；必须记录 Baseline Run ID、审阅 Artifact ID 和用户确认 Message ID。
- `candidate_comparison`：必须具有完整的 ExperimentPlan 和 `optimization_evidence.json`。

`decision_basis` 只表示决策来源，不能写成 `supported`、`inconclusive`、
`rejected` 或 `invalid_experiment`；这些属于 `evidence_status`。

## Candidate 目录与门禁调用

每个 Candidate 必须在独立目录保存一套规范文件：

```text
{optimization_workdir}/
├── validate_contract.py
├── candidate_comparison.py
├── validate_optimization_bundle.py
├── generate_metrics.py
└── comparisons/
    └── {candidate_run_id}/
        ├── evaluation_contract.json
        ├── hypothesis_cards.json
        ├── experiment_plan.json
        ├── metric_package_baseline.json
        ├── metric_package_candidate.json
        ├── optimization_evidence.json
        ├── optimization_decision.json
        └── bundle_validation.json
```

`{candidate_run_id}` 是完整的 `swrun_...`，不是 Candidate 显示名称。Windows
路径较长也不能成为缩短 ID、改变目录名或将文件移出 Runtime 工作目录的理由。

门禁只接受目录级调用，由脚本自动读取规范文件，避免将 A 的计划与 E 的证据混用：

```text
python {optimization_workdir}/validate_optimization_bundle.py --bundle-dir {optimization_workdir}/comparisons/{candidate_run_id} --messages {conversation_messages_json} --expected-workdir {optimization_workdir}
```

生成顺序必须固定为：冻结指标脚本 → 生成指标包 → 生成 Evidence → 创建
Decision → 运行门禁。指标脚本或指标包一旦改变，必须按此顺序重新生成所有
下游文件，不能只手工更新哈希。

## 门禁前固定清单

运行 `validate_optimization_bundle.py` 前必须逐项确认：

1. 三个稳定脚本从 `skills/simulation-optimization/scripts/` 原样复制到本轮 `optimization_workdir`。
2. 所有场景化脚本先保存到 `optimization_workdir`，再执行；Evidence 中记录的是保存后的脚本 SHA-256。
3. `metric_package_baseline.json` 与 `metric_package_candidate.json` 已写入真实 `source_artifact_ids`。
4. `optimization_evidence.input_packages.baseline` 和 `optimization_evidence.input_packages.candidate` 必须是对象，至少包含 `path`、`package_sha256`、`run_id`、`config_version_id`、`source_artifact_ids` 和 `generator`。
5. 生成 Evidence 后，不得再修改评价合同、指标包或脚本；如果任何上游文件改变，必须重新生成 Evidence 和 Decision。
6. `optimization_decision.limitations` 必须逐字包含 `optimization_evidence.limitations` 中的每一项。
7. 用户确认可以使用中文动作描述，也可以直接使用枚举值，如 `keep_baseline`、`accept_candidate` 或 `continue_iteration`；但必须引用真实 `messages.json` 中的 user message。
8. 门禁命令只对 Candidate 目录运行，不要把 root workdir 与 Candidate bundle 目录混用。
9. 门禁未通过时不得发布 `optimization_bundle`，不得设置 WorkflowStep `completed`。如果无法修复，应设置为 `blocked` 并说明唯一阻塞项。
