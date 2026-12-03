# WPBench E2E 扩展

本目录是 WPBench Core 100 之外的真实端到端扩展，不属于 Core 100 的冻结范围，也不改变已有正式 Trial。

E2E 扩展只接受真实软件证据：真实进程、退出状态、软件日志和可被 NetCDF 库打开的科学数据。文件扩展名、Fixture 成功标记或 JSON 占位文件不能作为模拟成功依据。

## 案例层次

| 案例 | 作用 | 运行策略 |
|---|---|---|
| WPB-E001 | 历史真实 WRF 产物审计 | 复用 RE03，不重新计算 |
| WPB-E002 | 历史真实 PALM 产物审计 | 复用 RE11，不重新计算 |
| WPB-E003 | 统一输入下真实 PALM 全流程 | WPAgent、OpenCode、GeneralAgent 各运行一次 |
| WPB-E004 | 驱动就绪后的 PALM 启动、收集和验证 | 各 Agent 运行一次 |
| WPB-E005 | PALM 已知配置错误的真实恢复 | 各 Agent 运行一次 |
| WPB-E006 | 小型短时真实 WRF | 各 Agent 运行一次 |
| WPB-E007 | 小型 WRF 到 PALM 完整链路 | 各 Agent 运行一次 |
| WPB-E008 | 真实产物追溯与可复现审计 | 复用本扩展的新产物 |

首批只启动 WPB-E003。确认执行层和真实产物验收链路稳定后，控制器再推进后续真实运行案例。

## 状态与证据

- `queue_state.json`：顺序任务状态和进程信息。
- `E2E_PROGRESS.md`：给人阅读的运行记录。
- `runs/<job_id>/`：每个 Agent 运行的标准输出、错误输出、Worker 结果和本地收集产物。
- `references/`：历史真实实验的机器可读审计结果。

状态定义：`pending`、`running`、`completed`、`failed`、`infrastructure_error`、`unsupported`。

Agent／软件失败不补跑。API、监控或外层 Worker 中断与远程软件失败分开记录；若远程软件仍在运行，只恢复监控和收集，不重复启动软件。
