# PALM L2 通量/湍流检查需要 namelist data_output 包含 shf 与 e（TKE）

**记录时间**: 2026-08-03 19:32:52
**标签**: palm, namelist, data_output, L2, shf, TKE, 湍流

## 场景
PALM namelist 配置与输出验证（palm-namelist-generation / palm-output-validation）。用户目标是城市 LES 基础验证，需要判断是否输出感热通量与湍流统计。

## 症状
validate_output(level=2, stage="palm") 的 fluxes 与 turbulence 两项返回 questionable（warning，不阻断）：
- fluxes："未输出感热通量变量 (PALM: shf/shf_av)，无法做通量方向检查"
- turbulence："未找到 TKE 变量 (e/tke)"

## 原因
本次 PALM namelist 的 data_output 仅包含 u/v/w/theta/qv/p，data_output_pr 仅 u/v/w/theta/qv，未列入 shf（感热通量）与 e（湍流动能 TKE）。PALM 只有将变量列入 data_output 才会写入 3d 输出。

## 处理
- 本次验证以 warning 不阻断通过（profiles plausible，用户目标为基础验证）。
- 若后续需要城市热环境、热舒适、湍流统计或边界层热力结构结论，必须在 namelist data_output 增加 shf、e（以及 data_output_pr 相应变量）后重跑，否则 L2 无法完成通量方向与湍流强度专项检查。

## 置信度
high：症状与原因在本次 validation Artifact 中明确记录，根因是 namelist 输出变量缺失，证据完整。

## 边界
适用于 PALM 3d 输出验证；若用户目标明确要求湍流统计或热通量，此 warning 应视为 L2 未完全满足，需补输出重跑，不能直接判定基础验证通过。