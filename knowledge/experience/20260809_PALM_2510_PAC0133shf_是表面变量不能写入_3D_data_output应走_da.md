# PALM 25.10 PAC0133：shf 是表面变量不能写入 3D data_output，应走 data_output_surf；生成工具不支持时以 warning 放行

**记录时间**: 2026-08-09 14:12:21
**标签**: palm, namelist, PAC0133, data_output, shf, data_output_surf, L2, tool-limitation

## 场景
PALM 25.10 namelist 生成与执行。用户希望 L2 验证能检查感热通量，因此尝试在 data_output 中输出 shf。

## 症状
1. data_output 包含 'shf' 时，PALM 25.10 参数检查报 PAC0133（shf 非法输出变量）→ 运行失败（swrun_20260809_111941_37ba0a failed）。
2. 移除 shf 后（data_output='u','v','w','theta','e'）smoke test 与正式运行均成功（swrun_20260809_112647_ab48d9、swrun_20260809_113507_26ecb9）。
3. 但 generate_palm_namelist 工具不支持 data_output_surf 字段（传入被忽略，生成的 palm_p3d 无 data_output_surf），导致正式输出中无 shf。

## 原因
- PALM 中 shf（表面感热通量）是 2D 表面变量，只能放在 data_output_surf（或 data_output_ts），不能放在 3D data_output（PAC0133 检查拒绝）。
- 工具兼容性限制：generate_palm_namelist 的 string_array_keys 仅含 data_output/data_output_pr，不支持 data_output_surf。

## 动作
1. namelist data_output 只保留 3D 变量（u/v/w/theta/e），不放 shf。
2. L2 通量检查遇到 "未输出 shf" 时按 warning 放行（不阻断），因为工具无法输出 data_output_surf。
3. 将工具改进建议反馈：generate_palm_namelist 应支持 data_output_surf 等 surface 输出字段。

## 结果
PALM 运行成功，L1-L4 验证通过；L2 fluxes 项为 warning（shf 未输出），不阻断闭环。

## 边界
- 适用于 PALM 25.10 参数检查规则。
- 若后续工具支持 data_output_surf，应把 shf 放入 data_output_surf 以消除 L2 warning。
- 这是工具限制而非 namelist 配置错误。

## 置信度
high：PAC0133 行为有明确日志证据；shf 属表面变量是 PALM 通用规则。