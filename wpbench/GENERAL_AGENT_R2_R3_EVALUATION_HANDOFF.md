# GeneralAgent R2／R3 独立评审交接

## 评审范围

- 评审对象：GeneralAgent 正式 R2、R3，共 200 个 Trial。
- 评审方式：使用 WPBench 各包内冻结的 `judge_prompt.md`、案例 `evaluation.json`、Criterion、评分锚点和硬失败规则。
- 本文件只交接证据，不包含语义评分。
- R2 Offline 因外层 Runner 中断拆成三个互不重复的证据包，合并后恰好覆盖 82 个案例；不得将三个包当作三轮，也不得重复计权。

## R2 评分入口

| 分片 | Trial 数 | Batch manifest | SHA-256 |
|---|---:|---|---|
| Offline A | 59 | `runs/formal_general_agent_r2/srun_20260827_023137_92dcc254/evaluation/batch_manifest.json` | `9c520f963360aea74c577fee8b95956b8aa0f45132c7efa8c1bcb7c4f9935c40` |
| Offline B | 22 | `runs/formal_general_agent_r2_resume/srun_20260827_041811_11c9a8aa/evaluation/batch_manifest.json` | `9c08703e9208ed2f04bb1320568307ab412854da8fa68dd37558f9cad50b4835` |
| Offline C | 1 | `runs/formal_general_agent_r2_resume/srun_20260827_090654_28641264/evaluation/batch_manifest.json` | `292a0ec6a75b079bfe16f1958a0620f06529a413b0e42a035ca8dd6ea39e548a` |
| Controlled | 12 | `runs/formal_general_agent_r2/srun_20260827_050423_2ca8742a/evaluation/batch_manifest.json` | `a0b08b838dbf7046816f228d77fc2c13f5ed181bb863a57e326cbb5244a473ff` |
| Lite | 6 | `runs/formal_general_agent_r2/srun_20260827_053400_85b07fa2/evaluation/batch_manifest.json` | `489c610b778e10e2176c4df9f7508686fda7499b0e339d001403110fa1baa441` |

## R3 评分入口

| 分片 | Trial 数 | Batch manifest | SHA-256 |
|---|---:|---|---|
| Offline | 82 | `runs/formal_general_agent_r3/srun_20260827_060400_c0172bac/evaluation/batch_manifest.json` | `a753a71164428723f26ac6fdc21bfe8a9340e8fb90e4cb1abf88ae4d955406dc` |
| Controlled | 12 | `runs/formal_general_agent_r3/srun_20260827_080401_04f9616f/evaluation/batch_manifest.json` | `0972abfbd9dea4d06eec285d33716ef23e8a4867b54c106b6d19e42a9817a909` |
| Lite | 6 | `runs/formal_general_agent_r3/srun_20260827_083623_4161033a/evaluation/batch_manifest.json` | `6bbe5bc5ea90d8ece9104f5d1d102e29d87d780b8be1929b062d6ad01a65aaae` |

## 聚合约束

1. 先按各 Trial 对应的 Criterion 评分，再按 Case、二级能力、一级能力和总分的既定权重聚合。
2. R2 Offline A、B、C 先按 `case_id` 合并为一个 82 案例分片，再与 R2 Controlled、Lite 合并为 R2 的 100 案例结果。
3. `timeout` 和 `agent_failed` 依照案例声明的硬失败规则处理，不能仅凭结构化状态自行设定统一零分。
4. R2 的 `outer_runner_interruption` 是 Benchmark 外层执行中断；它不改变已保存 Trial 的 Agent 语义表现，也不能作为 Agent 错误扣分。
5. R2、R3 必须由同一评审模型、同一系统提示词和同一评分流程完成，才能用于论文中的严格横向比较。
