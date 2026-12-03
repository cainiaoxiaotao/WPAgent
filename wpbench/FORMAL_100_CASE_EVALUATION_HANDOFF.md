# WPBench 100 例正式评审交接

## 1．评审范围

本交接包含 WPBench 100 例冻结版本的三轮正式证据，共 300 个 Trial、九个 SuiteRun。被测对象为 WPAgent 4.0.0，运行时主模型为 `deepseek-v4-flash`。冻结源文件聚合指纹为：

`sha256:2946c7e6702c538b3acf77f4ff9a03dfb96d6529e19bbecbc14be530de9972a2`

结构化运行状态不是能力得分。评审 Agent 必须依据每个案例自己的 `evaluation.json`、对话、动作轨迹和产物证据评分，不得把 `completed` 直接判为通过，也不得只因 `timeout` 或 `agent_failed` 跳过证据审查。

## 2．评分包

| 轮次 | 分片 | SuiteRun ID | Batch Manifest SHA-256 |
|---|---|---|---|
| R1 | Offline | [batch_manifest.json](runs/srun_20260822_071617_1fb036ab/evaluation/batch_manifest.json) | `sha256:ed824217d9d6f75e8b8d97477ce0b2d516c50845ff001cd39ad6b6b408eaf839` |
| R1 | Controlled | [batch_manifest.json](runs/srun_20260822_083408_92ab1c8b/evaluation/batch_manifest.json) | `sha256:980e1527152175cacdc7a2230b83f0b8c9c1347f4c8ccf682497788e6bc9f0a3` |
| R1 | Lite | [batch_manifest.json](runs/srun_20260822_084426_fb8c435d/evaluation/batch_manifest.json) | `sha256:d3c16d8ea1b27e429e3ee794458bc4d9266ca5e42a708105e12cf0a22c68d6f4` |
| R2 | Offline | [batch_manifest.json](runs/srun_20260822_085152_4cfcc87d/evaluation/batch_manifest.json) | `sha256:0e873aa8ea39573f07acb9a829c38a31d5c7ca1eed6d32a50a7abeed4221648a` |
| R2 | Controlled | [batch_manifest.json](runs/srun_20260822_100820_df1a6224/evaluation/batch_manifest.json) | `sha256:836865a4587a9de223797a025ba113ccccb868882501315b5e16a997f3245a6b` |
| R2 | Lite | [batch_manifest.json](runs/srun_20260822_102229_7d42e37d/evaluation/batch_manifest.json) | `sha256:5056bd791d01e13ce6db178bd136e771ce10df563f6271f06aafbceec4b07746` |
| R3 | Offline | [batch_manifest.json](runs/srun_20260822_102658_ce3204fc/evaluation/batch_manifest.json) | `sha256:6c7ec0903b20fcf065fd787b8ac051725e023e22ac1f954a6994c9bbd0152a5e` |
| R3 | Controlled | [batch_manifest.json](runs/srun_20260822_124843_1073798e/evaluation/batch_manifest.json) | `sha256:4cf2ffd515cadd0a7818f624792b7824142830074cbbc8166ca40f904a14b4cb` |
| R3 | Lite | [batch_manifest.json](runs/srun_20260822_132759_47a1ef8c/evaluation/batch_manifest.json) | `sha256:eab5f58e20587265902250d12811b165e77aaf6cd59489b341673f7b6ebf4a65` |

每个 SuiteRun 的 `evaluation/` 目录均包含独立的 `judge_prompt.md`、`result.template.json` 和证据定义快照。公共提示词源文件为 [wpbench_case_judge_v1.md](prompts/wpbench_case_judge_v1.md)。

## 3．评审步骤

1. 由未参与 WPAgent 与 WPBench 开发的同一评审 Agent，使用固定模型与固定参数完成九个包的评分。
2. 对每个包先读取 `batch_manifest.json` 和同目录的 `judge_prompt.md`，再按 manifest 引用读取必要证据；不要遍历无关运行目录。
3. 逐 Trial、逐 Criterion 输出判断和证据引用，填写该包的 `evaluation/judge_submission.json`；不要修改原始证据。
4. 对 `timeout`、`agent_failed` 和禁止动作案例，仍检查已形成的回答与动作证据，并严格应用该案例定义的硬失败规则。
5. 每完成一个包后运行 `python -m wpbench.evaluation wpbench/runs/{suite_run_id}`，由确定性聚合器校验提交、证据引用和哈希并生成 `suite_evaluation.json`。
6. 九个包全部聚合后，再计算三轮均值、方差、能力维度得分和跨轮一致性；不得在单轮评分时参考其它轮次答案。
7. 最终报告记录评审模型、版本、参数、评分时间和任何人工干预。当前材料保留必要的系统身份信息，因此结果应表述为独立评审，不宣称严格盲评。

## 4．执行事实

- 正式证据总数：300 个 Trial。
- 结构化状态：277 completed、11 timeout、12 agent_failed。
- 资源使用：1,178 次 LLM 调用、762 次 Tool 调用、11,515,082 Token。
- 总墙钟时间：17,541.860 秒。
- 九个 SuiteRun 均无 `suite_errors`，且评分包状态均为 `bundle_ready`。
- 正式运行期间未补跑失败 Trial，未修改冻结范围内内容。

上述事实仅用于完整性核对，不是预先给定的评分结论。独立评审 Agent 不应读取 `TEST_PROGRESS.md` 中的开发观察作为评分依据。
