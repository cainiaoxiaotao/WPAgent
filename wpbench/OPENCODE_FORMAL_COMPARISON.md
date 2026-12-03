# OpenCode 与 WPAgent 阶段性正式对照

## 1．评分边界

OpenCode 已完成三轮各 100 个案例的运行：第一轮为此前 Pilot，第二轮为正式重复 R2，第三轮为额度恢复后的 R3 替代轮。三轮均按 WPAgent 使用的同一套 Criterion、评分锚点、硬失败规则和确定性聚合方法进行评分，评审模型记录为 ChatGPT 5.6 Terra。

因此，下面的 OpenCode 三轮均值是正式对照结果。

## 2．OpenCode 三轮结果

| 轮次 | 运行来源 | 通过／总数 | timeout | agent_failed | 语义评审分数 |
|---|---|---:|---:|---:|---:|---:|
| R1 | `pilot_opencode_native_tools_offline`、Lite、Controlled | 90／100 | 10 | 0 | **92.00** |
| R2 | `formal_opencode_r2_native_tools` | 92／100 | 4 | 4 | **92.00** |
| R3 | `formal_opencode_r3_replacement_native_tools` | 90／100 | 10 | 0 | **90.00** |
| 三轮均值 | - | - | - | - | **91.33／100** |

R2 的 4 个 `agent_failed` 均为 OpenCode 进程异常退出，其中两个 Trial 在首次调用前失败；没有 Suite 错误或 Benchmark 基础设施错误。原 R3 因额度耗尽产生的 88 个零调用失败不纳入本表，已由额度恢复后的完整 R3 替代轮取代。

## 3．资源消耗

| 轮次 | LLM 调用 | Token | 墙钟时间 |
|---|---:|---:|---:|
| R1 | 111 | 3,409,239 | 8,088.608 s |
| R2 | 108 | 3,003,469 | 6,567.156 s |
| R3 | 109 | 2,980,446 | 7,428.797 s |

R2 的 108 次 LLM 调用为三个 SuiteRun 的 `resource_usage.llm_calls` 之和。

## 4．与 WPAgent 正式结果对照

| 指标 | OpenCode 三轮阶段性结果 | WPAgent 正式结果 |
|---|---:|---:|
| 评测规模 | 300 Trial | 300 Trial |
| 案例范围 | 同一冻结 100 例 | 同一冻结 100 例 |
| 严格证据／结构化完成均值 | **90.67%** | **92.30%** |
| LLM 语义均分 | **91.33／100** | **97.19／100** |
| 评审模型 | ChatGPT 5.6 Terra | ChatGPT 5.6 Terra |
| 主要风险 | OpenCode 进程异常退出与超时 | C5 长链路执行与监控 |

目前可以确认：OpenCode 的三轮语义均分低于 WPAgent 5.86 分；结构化完成率低于 WPAgent 1.63 个百分点。两者使用相同的 WPBench 评分规则和同一评审模型。

## 5．可复核路径

- R1：`runs/pilot_opencode_native_tools_offline/`、`runs/pilot_opencode_lite_native_tools/`、`runs/pilot_opencode_controlled_native_tools/`。
- R2：`runs/formal_opencode_r2_native_tools/`。
- R3：`runs/formal_opencode_r3_replacement_native_tools/`。
- WPAgent 正式结果：`FORMAL_EVALUATION_SUMMARY.md`。
