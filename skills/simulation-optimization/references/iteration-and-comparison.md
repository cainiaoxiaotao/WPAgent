# 迭代与对比

本阶段在用户确认后创建 Candidate，并将其重新接入标准模拟链。

## 创建 Candidate

1. 保留 Baseline ConfigVersion、SoftwareRun、Artifact、脚本和报告。
2. 创建 `experiment_plan.json`，严格使用 `baseline.run_id`、
   `baseline.config_version_id`、`candidate.run_id` 和
   `candidate.config_version_id`，引用冻结合同和用户确认的假设卡。
3. 为 Candidate 创建新的 ConfigVersion，并通过父版本关系记录来源。
4. 根据实际修改追加配置、校验、执行、监控、收集和验证 WorkflowStep。
5. Candidate 完成固定验证后，重新加载 `simulation-optimization`。

`experiment_plan.candidate.execution_mode` 决定确认语义：本轮创建并运行
Candidate 时使用 `planned_candidate_run`，确认字段为
`scope="candidate_execution"`、`action="run_candidate"`；本轮只复用已经完成的
Candidate 输出做离线比较时使用 `existing_candidate_run`，确认字段为
`scope="candidate_reuse"`、`action="reuse_candidate"`。填写消息引用时必须使用
`messages.json` 中的 `message_id`，不要使用兼容字段 `id`。

回顾已有 Candidate 时，若要证明当时的运行授权，查找原授权消息；若当前用户
明确允许复用已有结果做离线比较，则引用当前复用授权消息。不能把“不要重新
运行求解器”的消息写成 `run_candidate`。

如果复用的 Baseline 或 Candidate 属于其他 SimulationCase，先在当前案例创建
ExternalRef，并在 `experiment_plan` 与指标包中写入同一个
`external_source.external_ref_id`。不要复制旧案例的 SoftwareRun、
ConfigVersion 或 Artifact 生命周期文件，也不要把旧记录的
`simulation_case_id` 改成当前案例。

候选链必须使用真实 Skill 名称。候选标签放在描述和结构化文件中，不用虚构 Skill 名称替代阶段名。

## 低成本 Candidate

当用户明确允许“区域小一点”“模拟时间短一些”“先跑半小时”等低成本优化时，可以先创建 low-cost Candidate。它的目标是快速检验假设方向、暴露配置问题或判断是否值得正式复跑，不是直接产出最终科学结论。

低成本 Candidate 必须遵守：

- `experiment_plan.budget` 中写明 `mode="low_cost"`、模拟时长、空间范围、输出频率和相对正式方案缩减了什么。
- 如果 Candidate 缩短时间或缩小区域，Baseline 指标包必须裁剪到同一时间窗口和同一空间范围后再比较。
- 不能把 30 分钟小区域 Candidate 与 3 小时全区域 Baseline 直接比较成“更好”或“更差”。
- 低成本 Candidate 的 `evidence_scope` 通常是 `sensitivity_or_process`。只有它使用独立观测、同一时空窗口、同一指标口径时，才可提升为更强证据。
- 低成本 Candidate 支持某个假设时，默认下一步是询问用户是否在正式目标范围复跑；不得直接把它设为最终 Baseline。
- 如果低成本 Candidate 的目标只是工程排错，例如验证 PALM 配置能运行，决策必须写成 `repair_experiment` 或 `request_user_decision`，不能写成科学优化成功。

## 标准化指标包

Baseline 与 Candidate 分别生成一个指标包，至少包含：

- SoftwareRun 和 ConfigVersion ID。
- 模型名称。
- 配置实际生效、输出完整等检查。
- 使用统一时间格式的记录数组。
- 每条记录中的标准化指标。
- 数据来源及 `assimilated`、`independent`、`held_out` 或 `model_internal` 角色。

指标计算可以由场景化脚本完成，但证据状态只能由稳定比较脚本产生。

各 domain 或参考数据频率不同时，指标包保留各自全部有效时刻，并以时间并集
组织 records。某指标不存在的时刻省略该字段。不得为了让 d01 与 d04、观测与
模式或不同输出频率看起来一致，而先对所有指标取全局时间交集。

若现有 `extract_metrics` 不支持当前目录或指标，不要在 `execute_python` 调用中反复拼临时代码。先在本轮工作目录保存一个 UTF-8 指标脚本，单独调试并运行；Baseline 和所有 Candidate 必须调用同一个脚本。指标包记录 `generator.type="script"`、脚本名和 SHA-256。指标脚本调试完成后先冻结脚本，再从该最终脚本重新生成所有指标包；生成 Evidence 后不得继续修改脚本或指标包。

## 强制比较流程

1. 将未经修改的 `validate_contract.py` 和 `candidate_comparison.py` 一起复制到 Runtime 注入的 `optimization_workdir`。不要读取稳定脚本正文。
2. 使用冻结合同、Baseline 指标包和 Candidate 指标包运行该脚本。
3. 通过复制后脚本的命令行接口传入合同、Baseline 指标包、Candidate 指标包和输出路径；脚本负责按指标独立进行时间对齐，并处理单位、阈值口径、目标指标、硬约束、保护指标及证据范围。
4. 每个 Candidate 在
   `optimization_workdir/comparisons/{candidate_run_id}/` 中使用规范文件名
   `experiment_plan.json`、`metric_package_baseline.json`、
   `metric_package_candidate.json`、`optimization_evidence.json` 和
   `optimization_decision.json`，不要在公共根目录使用 `_a`、`_e` 后缀。
   `{candidate_run_id}` 必须是生命周期记录中的完整 SoftwareRun ID，不能使用
   `candA`、`candE` 或其他别名。
5. 创建 Decision 后，以该 Candidate 子目录调用一次目录级门禁；不得逐个
   拼接合同、计划、Evidence 和指标包参数。
6. 禁止读取或反射稳定脚本源码后另写一套 `supported`／`rejected` 判断；
   完成门禁只调用文档规定的 CLI。

一次门禁只验证一个 Baseline／Candidate 对。比较多个 Candidate 时，每个 Candidate 使用独立子目录和独立 `optimization_evidence.json`；汇总报告只能汇总已经分别通过门禁的结果。
比较子目录可以引用 `optimization_workdir` 根目录中原样复制的稳定脚本，不需要为每个 Candidate 重复复制。

比较多个 Candidate 时，必须先让每个子目录分别通过门禁，再生成汇总报告。
当前要求只是比较且用户没有最终选择时，每个 Decision 都使用
`request_user_decision`；不要把某个 Candidate 的科学假设被证伪自动转换成
用户已经选择 `keep_baseline`。

比较失败时：

- 配置未实际使用、输出不完整、时间不一致、指标缺失或单位不符：`invalid_experiment`。
- 有效比较但变化未达到最小效应或多目标冲突：`inconclusive`。
- 硬约束或保护指标失败：按合同归为 `rejected` 或 `invalid_experiment`。

## 继续迭代

继续下一轮时创建新假设卡、ExperimentPlan、ConfigVersion、SoftwareRun 和证据文件，不覆盖任何旧结果。复杂优化方法只有在基本假设和小规模试验无法解决问题、且用户确认预算后才启用。
