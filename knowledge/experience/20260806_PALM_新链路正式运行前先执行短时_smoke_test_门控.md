# PALM 新链路正式运行前先执行短时 smoke test 门控

**记录时间**: 2026-08-06 21:54:44
**标签**: PALM, smoke-test, 运行门控, driver一致性, 城市LES, 恢复流程

场景：PALM 城市 LES 新 case（新 static/dynamic driver + 新 namelist）首次运行。
症状：直接提交正式运行连续失败——swrun_20260804_173751_9ec914 失败（PALM namelist 与静态或动态驱动不一致，failure_stage=provider_or_output_validation）；swrun_20260804_173930_637e1c 失败（PALM 作业失败或在超时时间内未形成有效输出）。
原因：namelist 与 driver 网格契约不一致等配置问题未在正式提交前暴露。
处理：先生成并运行 5 分钟 smoke test（end_time=300s、output_dt=60s，网格 nx=ny=191/nz=99/dx=dy=dz=10m 与正式完全一致，仅缩短时长，cfg_20260804_173922_262076），验证整条链路（输入 stage、PALM 启动、积分、输出写出）后再以同一网格契约提交正式 6 小时运行（cfg_20260804_175235_d77349，24 核）。
结果：smoke test（swrun_20260804_174344_3d58e8）成功后，正式运行（swrun_20260804_175245_6550a3）一次通过，RUN_CONTROL 跑满 006:00:00，4 个 NetCDF 输出。
置信度：medium（单次案例证据完整，泛化能力待多 case 验证）。
适用范围：PALM 新配置/新数据链路首次运行门控；已有成熟链路的例行重跑可不强制。
注意：smoke test 仅缩短模拟时长，不得降低分辨率或改变物理方案，否则不能作为正式运行门控证据。