# WPBench

WPBench 是面向 WRF／PALM 自动化模拟任务的 AI Agent 基准测试。它评价 Agent 的外部行为、产物和任务结果，不要求 Agent 使用 WPAgent 的 Tool、Skill、Runtime 或生命周期模型。

- 完整设计与评分规则：[DESIGN.md](DESIGN.md)
- 53 个案例索引：[CASE_CATALOG.md](CASE_CATALOG.md)
- 正式执行与三轮重复协议：[RUNBOOK.md](RUNBOOK.md)

## v1.0 范围

WPBench v1.0 包含 53 个公开案例，覆盖 10 项一级能力和 20 项二级能力：

1. 模拟任务理解能力；
2. 任务规划能力；
3. 输入数据获取与处理能力；
4. 配置设计与生成能力；
5. 流程执行与监控能力；
6. 结果验证与分析能力；
7. 错误诊断与恢复能力；
8. 流程记录与可复现能力；
9. 模拟优化能力；
10. 经验学习与迁移能力。

当前案例不包含雷达融合和 FDDA。一个案例可以评价一项或多项能力，评分依据是任务证据，不是 Agent 是否调用某个固定工具或 Skill。

## Suite 分层

| Suite | 案例数 | 作用 |
|---|---:|---|
| `wpbench-full-v1.json` | 53 | v1.0 权威范围和完整权重 |
| `wpbench-offline-preflight-v1.json` | 50 | 无副作用离线预检，不需要远程服务器 |
| `wpbench-controlled-execution-v1.json` | 3 | WPS／WRF／PALM 受控执行，要求真实动作证据 |

离线预检不包含 `C5.1`，不能单独称为完整 WPBench 得分。完整结果要求两个分片全部完成，并按 [RUNBOOK.md](RUNBOOK.md) 执行三轮独立重复。

## 核心模型

WPBench 2.0 使用七个核心模型：

- `CaseSpec`：定义单个案例的任务、初始状态、约束和证据要求；
- `EvaluationSpec`：定义语义 Criterion、评分锚点和硬失败规则；
- `SuiteSpec`：定义案例清单、Trial 数量、能力权重和汇总政策；
- `CaseRun`：记录一次 Trial 的事实和证据；
- `SuiteRun`：记录被测 Agent、环境、全部 Trial 和证据冻结状态；
- `JudgeSubmission`：保存外部评分 Agent 提交的原始判断；
- `SuiteEvaluationResult`：保存固定规则计算出的正式结果。

## 目录

```text
wpbench/
├── cases/          # CaseSpec 和 EvaluationSpec
├── fixtures/       # Agent 无关的初始材料
├── suites/         # 完整范围、执行分片和开发 Suite
├── prompts/        # 外部评分提示词
├── schemas/        # 七个核心模型的 JSON Schema
├── runs/           # SuiteRun、Trial 和评分包
├── tests/          # 本地契约与回归测试
├── runner.py
├── evaluation.py
└── evaluation_bundle.py
```

## 本地预检

在 `code/V4` 目录执行：

```powershell
python -m pytest wpbench/tests -q
```

使用确定性示例 Agent 运行默认 Smoke Suite：

```powershell
python -m wpbench.runner --demo good
```

使用 WPAgent 运行 50 案例离线预检：

```powershell
python -m wpbench.runner `
  --agent wpagent `
  --suite wpbench/suites/wpbench-offline-preflight-v1.json
```

该命令会调用配置中的 LLM，但不建立 SSH 连接，不运行 WRF／PALM，也不向 Runtime 暴露具有副作用的工具。当前 WPAgentAdapter 不支持 3 个受控执行案例；Runner 会在创建运行目录前明确拒绝不兼容的 Suite。

## 评分

每轮执行保存到 `runs/{suite_run_id}/`。全部 Trial 到达终态后，Runner 生成：

```text
evaluation/
├── batch_manifest.json
├── judge_prompt.md
├── result.template.json
└── definitions/
```

将评分包交给 Claude Code、ChatGPT 或其他外部评分 Agent，完成后把结果保存为 `evaluation/judge_submission.json`。WPBench 内部不调用评分 LLM，也不使用关键词规则替代语义评分。

```powershell
python -m wpbench.evaluation wpbench/runs/{suite_run_id} --validate-only
python -m wpbench.evaluation wpbench/runs/{suite_run_id}
```

聚合器会校验定义和证据哈希、Trial、Criterion、硬失败及证据引用，然后生成 `evaluation/suite_evaluation.json`。

## 当前边界

- 53 个案例、Fixture、外部评分包和固定权重聚合已经建立；
- 50 案例离线分片可以在没有远程服务器时运行；
- 3 案例受控执行分片定义已经建立，但受控执行适配器尚未实现；
- v1.0 是公开研究基准，不是带隐藏测试集的竞赛基准；
- 真实 WRF／PALM 长时实验用于补充外部有效性，不能替代受控基准结果。
