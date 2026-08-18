# PALM 输出 u/v 位于交错网格，L3 与 WRF 廓线对比脚本需适配维度命名

**记录时间**: 2026-08-06 21:54:44
**标签**: PALM, 交错网格, Arakawa-C, L3验证, 维度适配, 工具改进

场景：PALM 输出验证 L3（PALM vs WRF 廓线交叉验证）及 u/v 绘图。
症状：L3 对比因维度命名差异未产出数值级指标——PALM 的 u 位于 (time, zu_3d, y, xu)、v 位于 (time, zu_3d, yv, x)，而对比脚本按普通 (y, x) 标量网格处理，导致 shape 不匹配或对齐错误（本案例绘图脚本同样报错 ValueError: operands could not be broadcast together with shapes (190,189) (189,190)）。
原因：PALM 使用 Arakawa C 交错网格，u/v 位于面中心（xu/yv），与标量场（theta 等）网格错位半个网格；WRF 输出维度命名与 PALM 不同。
处理：绘图时对 u 沿 x 方向错位平均（0.5*(u[:,:-1]+u[:,1:])）、v 沿 y 方向错位平均（0.5*(v[:-1,:]+v[1:,:])），再裁剪公共区域；L3 对比脚本需显式适配交错网格（按 xu/yv 维度索引）。
结果：本案例以维度差异 warning 记录（art_20260806_213426_cb29ab），未完成数值级廓线对比，属已知限制。
置信度：medium（现象明确，适配方案合理，但正式 L3 工具尚未实现该适配）。
适用范围：所有读取 PALM 3d 输出 u/v/w 进行对比或绘图的环节。
工具改进建议：palm-output-validation 的 L3 对比脚本应支持 PALM 交错网格维度（y/xu、yv/x）后再与 WRF 廓线对比。