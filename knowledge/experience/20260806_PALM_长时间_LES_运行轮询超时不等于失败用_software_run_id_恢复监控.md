# PALM 长时间 LES 运行轮询超时不等于失败，用 software_run_id 恢复监控

**记录时间**: 2026-08-06 21:54:44
**标签**: PALM, 监控, 轮询超时, 长时间运行, 恢复监控

场景：6 小时（end_time=21600s）192×192×100 网格、24 核 PALM LES 运行监控。
症状：本地 check_palm_job 轮询调用超时/API 连接断开，last_poll_message 出现"PALM 作业失败或在超时时间内未形成有效输出"的历史提示，但远程 palmrun/mpirun 进程仍在运行、wpagent_palmrun.log 持续写入。
原因：长时间 LES 的 wall time 远超单次本地轮询超时阈值，属预期现象而非物理失败（本次 6h 模拟 wall time 约 24.5 小时）。
处理：不把轮询超时视为失败；用 software_run_id 继续调用 check_palm_job 恢复监控，必要时读取 MONITORING/wpagent_palmrun.log 确认进程与进度条推进（本次观察到剩余时间从 45 分钟逐步降到 3 分钟，RUN_CONTROL 最终推进到 006:00:00）。
结果：监控最终确认 completed，输出 4 个 NetCDF（_3d/_av_3d/_pr/_ts），无崩溃签名。
置信度：high（与 palm-execution SKILL 规则一致，多次轮询验证）。
适用范围：所有 PALM/WRF 长时间作业监控；判断依据以 process_running、crash_signatures、日志写入、进度条/RUN_CONTROL 为准，不以本地轮询超时为准。