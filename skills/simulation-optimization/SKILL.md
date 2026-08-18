---
name: simulation-optimization
description: 对已完成基础验证的 WRF、PALM 或 WRF→PALM 结果进行场景化科学诊断、物理假设构建、Candidate 试验设计、统一证据比较和优化决策。用于判断模拟结果是否满足研究目标、主动发现可改进问题、在用户确认后组织可追溯的优化迭代，并区分参数敏感性、同化拟合和独立预测能力。
requires_skills:
  - lifecycle-management
step_patterns:
  - validate_output
  - extract_metrics
  - generate_plots
  - generate_simulation_report
  - execute_python
  - publish_artifact
  - list_config_versions
  - list_workflow_steps
  - update_workflow_step_status
  - create_workflow_steps
tool_groups:
  - plot
  - execution
  - knowledge
  - web
  - simulation_control
---

# Simulation Optimization

## 核心职责

本 Skill 只负责“优化闭环”，不替代配置生成、软件执行、结果收集、固定验证或失败恢复。需要修改配置、运行软件、收集输出、验证结果或处理失败时，必须通过 `load_skill` 加载对应业务 Skill。

WRF Candidate 若只修改物理、同化或数值参数，可在加载 WRF 配置能力后使用 `apply_changes` 形成候选参数。若工具返回 `requires_regeneration`，说明候选涉及 domain／投影结构，当前参数没有被原地应用；必须加载 `wrf-namelist-generation`，以当前有效 ConfigVersion 为父版本重新生成成对的 WPS／WRF 配置，并重新校验。若返回 `rejected`，不得绕过工具直接改文件。

优化闭环统一采用：

```text
确认优化对象和研究目标
→ 建立评价合同
→ 补充场景证据
→ 形成可证伪物理假设
→ 选择优化策略
→ 用户确认 Candidate
→ 运行 Candidate
→ 统一比较 Baseline 与 Candidate
→ 生成证据包和决策记录
→ 等待用户接受、保留或继续迭代
```

## 第一判断：优化对象

进入本 Skill 后，先判断当前优化对象，只能选择一个主对象：

- `WRF`：优化中尺度 WRF 结果或 WRF 配置。
- `PALM`：优化 PALM LES 结果、PALM 配置或 PALM static／dynamic driver 使用方式。
- `WRF_TO_PALM`：优化 WRF 作为 PALM 驱动的耦合链路。

不要把三类问题混在一起处理。若用户没有说明，先从当前 `SimulationCase`、`SoftwareRun`、输出 Artifact、WorkflowStep 和最近用户消息判断；仍不明确时，只提出澄清问题，不启动 Candidate。

## 分文件路由

按顺序读取需要的引用文件：

1. 通用优化流程、策略选择、贝叶斯优化和敏感性分析入口：读取 [优化框架](references/optimization-framework.md)。
2. 如果主对象是 WRF：读取 [WRF 优化](references/wrf-optimization.md)。
3. 如果主对象是 PALM：读取 [PALM 优化](references/palm-optimization.md)。
4. 如果主对象是 WRF_TO_PALM：读取 [WRF→PALM 优化](references/wrf-to-palm-optimization.md)。
5. 建立评价合同和研究目标：读取 [场景评价](references/scenario-review.md)。
6. 设计 L1～L4 之外的证据：读取 [补充验证](references/supplementary-validation.md)。
7. 构建假设卡和用户选择：读取 [优化诊断与决策](references/optimization-decision.md)。
8. 创建 Candidate、运行完整 Skill 链和比较新旧结果：读取 [迭代与对比](references/iteration-and-comparison.md)。
9. 生成证据包、解释证据边界和最终决策：读取 [证据与决策](references/evidence-and-decision.md)。
10. 创建、更新或发布生命周期对象和 Artifact：读取 [生命周期对接](references/lifecycle-integration.md)。
11. 字段结构和跨文件关系：读取 [数据契约](references/data-contracts.md)。
12. 生成 Candidate 计划前，读取 [ExperimentPlan 模板](templates/experiment_plan.json)。
13. 生成优化决策前，读取 [OptimizationDecision 模板](templates/optimization_decision.json)。

## 优化包

每轮优化都在 Runtime 注入的 optimization 工作目录中生成公共文件。`agent_run_id`、`candidate_run_id`、`software_run_id`、`config_version_id` 和 `artifact_id` 必须原样使用生命周期记录中的 ID，禁止改成日期、短别名或自拟名称。

回顾已经完成的历史优化包时，不要根据历史对话或旧路径拼接
`SimulationCase/work/{agent_run_id}/optimization/...`。先读取当前 WorkflowStep
metadata 中的 `optimization_bundle_artifact_id`、`candidate_run_id` 和
`baseline_run_id`，再通过 Artifact 位置读取已发布的 ZIP、manifest 或解包目录。
本轮 Runtime 注入的 `optimization_workdir` 只用于本轮新生成的文件。

基本文件：

1. `evaluation_contract.json`：冻结的研究目标和评价标准。
2. `hypothesis_cards.json`：有证据、机制和证伪条件的假设卡。
3. `optimization_decision.json`：基于证据状态和用户决定形成的结论。

用户确认运行 Candidate 后，再生成：

4. `experiment_plan.json`：用户确认后的 Candidate 试验计划。
5. `metric_package_baseline.json`：Baseline 标准化指标包。
6. `metric_package_candidate.json`：Candidate 标准化指标包。
7. `optimization_evidence.json`：确定性脚本产生的同口径比较证据。
8. `bundle_validation.json`：优化包门禁结果。

一个 Candidate 比较对应一个独立优化包。比较多个 Candidate 时，在 Runtime 注入的 `optimization_workdir/comparisons/{candidate_run_id}/` 为每个 Baseline／Candidate 对分别生成合同引用、计划、指标包、证据、决策和门禁报告；不能用只校验一个 Candidate 的门禁结果宣称全部 Candidate 都已通过。

`validate_optimization_bundle.py` 的 `valid` 和 `completion_allowed` 都必须为 `true`，才能发布 `optimization_bundle` 或把 WorkflowStep 设为 `completed`。如果门禁未通过，禁止把它解释为平台问题、路径问题或已知问题后强行闭环；必须修复输入文件、路径、生命周期记录或证据包，直到门禁通过。确认为平台问题时，也只能将 WorkflowStep 设为 `blocked`，并加载 `recovery-management`。

## 稳定脚本与灵活脚本

稳定规则不得由 LLM 重写：

- [评价合同校验](scripts/validate_contract.py)
- [Baseline／Candidate 比较](scripts/candidate_comparison.py)
- [优化包完成门禁](scripts/validate_optimization_bundle.py)

场景化方法允许复制后修改：

- [过程诊断模板](scripts/process_diagnostics.py)
- [假设卡模板](scripts/hypothesis_plan.py)
- [敏感性试验模板](scripts/sensitivity_design.py)

运行脚本前，将实际使用的脚本复制到本轮 optimization 工作目录。场景化脚本必须保存后再执行；不得只把临时代码传给 `execute_python` 而不保留脚本。

稳定脚本是确定性程序，不是提示词。不要使用 `read_file` 把脚本全文放入 LLM 上下文；使用文件复制操作原样复制后，通过公开命令行接口调用。任何稳定脚本报错都先修复输入数据或加载 `recovery-management`，不得通过删除校验项绕过。

复制稳定脚本时，只能从本 Skill 的 `scripts/` 目录复制：

- `skills/simulation-optimization/scripts/validate_contract.py`
- `skills/simulation-optimization/scripts/candidate_comparison.py`
- `skills/simulation-optimization/scripts/validate_optimization_bundle.py`

不得从历史 Artifact、历史 `work/` 目录、当前对话旧 bundle 或 LLM 自己生成的短脚本复制同名文件。复制后以复制到本轮 `optimization_workdir` 的脚本为准计算 SHA-256，并把这些脚本路径写入 `optimization_decision.script_paths`。

## JSON 模板

以下模板是字段骨架，不是科学结论：

- [ExperimentPlan 模板](templates/experiment_plan.json)：用于生成 `experiment_plan.json`。
- [OptimizationDecision 模板](templates/optimization_decision.json)：用于生成 `optimization_decision.json`。

生成这两个文件时，先读取模板，保留字段结构，再把所有 `__...__` 占位符替换为当前生命周期、证据和用户确认中的真实值。最终文件中不得残留任何 `__PLACEHOLDER__` 字符串。

`experiment_plan.candidate.execution_mode` 必须如实填写：本轮要运行新 Candidate 时写 `planned_candidate_run`，并使用 `candidate_execution/run_candidate` 用户确认；本轮只复用已有 Candidate 输出做离线比较时写 `existing_candidate_run`，并使用 `candidate_reuse/reuse_candidate` 用户确认。引用用户消息时只能使用 `messages.json` 中的 `message_id`，不要使用兼容字段 `id`，不要自行构造 Message ID。

跨 SimulationCase 复用已经完成的 Baseline 或 Candidate 时，必须在当前
SimulationCase 中登记 ExternalRef，并在 ExperimentPlan 和指标包中写入
`external_source.external_ref_id`。不要复制旧 SoftwareRun、ConfigVersion 或
Artifact 记录后修改 `simulation_case_id`；这会破坏生命周期来源。

如果 `optimization_decision.decision` 是 `request_user_decision`，表示等待用户决定：`user_confirmation_required=true`，且不得填入 `status="confirmed"` 的 `user_confirmation`。如果是 `accept_candidate`、`keep_baseline` 或 `continue_iteration`，必须填入真实用户确认消息，且 `user_confirmation.action` 必须与 `decision` 完全一致。

## 完成条件

以下任一分支完成后，当前 optimization WorkflowStep 才能结束或阻塞：

- 用户接受当前 Baseline，`baseline_review` 门禁通过，审阅证据已发布：步骤可设为 `completed`。
- Candidate 完成比较，优化包门禁通过，但用户尚未选择接受、保留或继续：步骤设为 `blocked`，等待用户决策。
- 用户明确接受 Candidate、保留 Baseline 或继续迭代，且对应确认消息已通过门禁：按决策更新步骤。
- Candidate 试验本身无效、配置未生效、输出不完整或比较脚本失败：证据状态写成 `invalid_experiment`，保持步骤未完成并加载 `recovery-management` 修复。
- 必要数据或用户决定缺失：步骤保持 `blocked` 并记录原因。

没有通过优化包门禁时，不得把步骤标记为 `completed`。比较、分析、画图或生成报告不等于用户接受 Candidate。不得构造 Message ID；所有运行授权、复用授权和最终决策必须引用当前 Conversation 中真实存在的用户消息。
