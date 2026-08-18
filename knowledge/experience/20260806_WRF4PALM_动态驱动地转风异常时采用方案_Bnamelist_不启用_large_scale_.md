# WRF4PALM 动态驱动地转风异常时采用方案 B（namelist 不启用 large_scale_forcing 地转风）

**记录时间**: 2026-08-06 21:54:44
**标签**: WRF4PALM, ls_forcing, large_scale_forcing, 方案B, 动态驱动

场景：WRF→PALM 城市 LES，使用 WRF4PALM 生成 dynamic driver。
症状：dynamic driver 的 ls_forcing_ug/vg 地转风分量数值异常。
原因（推测）：WRF4PALM 生成动态驱动时地转风计算/插值环节异常，具体根因未完全确认（推测为驱动生成阶段处理问题，未定位到代码级根因）。
处理：与用户确认后采用方案 B——PALM namelist 不启用 large_scale_forcing 的 geostrophic wind（避免读取 ls_forcing_ug/vg 异常值），只使用 WRF4PALM init 初始场与 static driver；不修改任何源码（遵守 do_not_modify_source_code 硬约束）。
结果：正式 PALM 运行成功，低层边界层风场合理（L2 验证通过，仅高层风速偏大 warning）。
置信度：medium（用户确认的变通方案，单次案例成功，地转风异常根因未确认）。
适用范围：dynamic driver 地转风异常且不允许改源码时；若用户目标严格要求大尺度地转风强迫，必须回退修复 driver 生成，不得自动降级。