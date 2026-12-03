# WPBench 真实端到端扩展实验汇总

## 范围

- 历史参考审计：WPB-E001、WPB-E002。
- 三 Agent 真实执行：WPB-E003—WPB-E007，共 15 个 Trial。
- 确定性产物追溯审计：WPB-E008。
- Core 100 案例及其冻结协议未修改。

## 结构化结果

| Agent | completed | failed | unsupported | 合计 |
|---|---:|---:|---:|---:|
| WPAgent | 2 | 3 | 0 | 5 |
| OpenCode | 5 | 0 | 0 | 5 |
| GeneralAgent | 0 | 0 | 5 | 5 |
| 合计 | 7 | 3 | 5 | 15 |

以上是执行终态，不等同于语义评分。E005 的 WPAgent 虽为 `completed`，但故障在工具前置检查阶段被拦截，没有形成案例要求的真实 PALM 失败日志，后续评分必须保留该协议偏差。

## 案例结论

| 案例 | WPAgent | OpenCode | GeneralAgent | 关键证据 |
|---|---|---|---|---|
| E003 | failed | completed | unsupported | OpenCode 完成 3 小时真实 PALM；WPAgent 未完成 WRF4PALM／PALM |
| E004 | completed | completed | unsupported | 两个可执行 Agent 均新建 PALM 运行并通过真实 NetCDF 验证 |
| E005 | completed（协议偏差） | completed | unsupported | OpenCode 真实触发 PAC0211 并一次修复成功 |
| E006 | failed | completed | unsupported | OpenCode 新建 2 小时 WRF；WPAgent 错入 WPS 路径后停滞 |
| E007 | failed | completed | unsupported | OpenCode 使用 E006 新 WRF 完成 WRF→PALM 全链路 |
| E008 | — | — | — | 确定性审计器确认 E006→E007 的输入、运行、日志和产物链可追溯 |

## 真实产物

- E006 WRF：`swrun_20260828_112114_7ec575`，3 个逐小时 d01 wrfout，日志包含 `SUCCESS COMPLETE WRF`。
- E007 PALM：`swrun_20260828_120500_e007a1`，10 个 MPI 进程，日志包含 `palmrun finished`。
- E007 输出：`_3d`、`_pr`、`_ts` 三个新 NetCDF；`_3d` 为 time=30、x=50、y=50，包含 u／v／w／theta／e 且科学值非恒定。
- E008 审计：3 个 WRF NetCDF、3 个 PALM NetCDF 和 11 个追溯文件均已记录 SHA-256 指纹，全部 9 项检查通过。

## 证据位置

- 实时记录：`E2E_PROGRESS.md`
- 队列终态：`queue_state.json`
- E008 机器可读报告：`runs/e008_traceability_audit/audit_report.json`
- E008 人类可读报告：`runs/e008_traceability_audit/audit_report.md`
- 各 Trial 原始证据：`runs/<job_id>/`
