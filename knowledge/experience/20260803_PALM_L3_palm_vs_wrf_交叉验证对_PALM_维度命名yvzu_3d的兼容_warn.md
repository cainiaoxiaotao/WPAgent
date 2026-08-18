# PALM L3 palm_vs_wrf 交叉验证对 PALM 维度命名（yv/zu_3d）的兼容 warning 处理

**记录时间**: 2026-08-03 19:32:52
**标签**: palm, validation, L3, palm_vs_wrf, 维度兼容, warning

## 场景
PALM 输出验证阶段（palm-output-validation）执行 L3 交叉验证，check_type=palm_vs_wrf，将 PALM 3d 输出与驱动它的 WRF wrfout 对比。

## 症状
validate_output(level=3, stage="palm", check_type="palm_vs_wrf") 返回 passed=true，但 2 个检查项为 questionable（warning，不阻断）：
- mean_wind_profile："风廓线对比异常: 'y' not found in array dimensions ('time', 'zu_3d', 'yv', 'x')"
- mean_theta_profile："位温对比异常: len() of unsized object"
metrics 为空，无实际数值对比。

## 原因
这是验证工具对 PALM 输出维度命名的兼容问题，不是模拟数据问题：PALM 3d 输出使用交错网格维度 yv（u/v 所在维度）与 zu_3d/zw_3d（垂直坐标），而 palm_vs_wrf 检查代码按 WRF 风格期望 'y'/'z' 维度；theta 处理路径对 PALM 的垂直坐标对象调用 len() 也失败。此外 PALM（LES，10 m）与 WRF（d01 网格）尺度差异本身不要求逐点相等。

## 处理
- 结果按 passed=true 记录，保留 warning 并在验证报告中明确说明工具兼容性，不阻断进入下一阶段。
- 未修改 PALM 输出文件（不得为通过验证而改动数据）。

## 建议（代码测试阶段）
- 改进 validate_output 的 palm_vs_wrf 检查：对 PALM 文件做维度映射（yv→y、zu_3d→z 或按坐标最近邻插值）后再计算平均廓线；theta 检查改用 xarray 对象而非 len()。
- 或在 L3 检查中为 PALM 文件单独走 profile 对比逻辑，复用 L2 profiles 的维度处理方式。

## 置信度
medium：单案例明确复现，证据完整，根因清楚（工具代码维度假设），但修复方案尚未在多个案例验证。

## 边界
适用于 PALM 3d 输出与 WRF 参考的 L3 交叉验证；如果 L3 报 implausible 或 failed_checks>0，应视为真实验证失败进入 recovery-management，不能套用本经验。