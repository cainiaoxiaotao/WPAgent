# validation Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装 WRF/PALM 输出验证相关能力：

- L1 数据完整性验证（远程：文件/日志/ncdump；本地：变量/NaN/全零）
- L2 物理合理性验证（剖面/通量/TKE）
- L3 交叉验证（ERA5/PALM vs WRF/雷达/custom）
- 诊断信息生成与修复建议
- 验证报告构建
- 配置解析与 stage 路由

## 预计依赖

- `app/functions/validation/` — 验证引擎（remote_checks、local_checks、diagnosis、l2_checks、l3_checks、report）
- `app/services/ssh_skill_client.py` — SSH 执行远程检查

## 预计对应 @tool

- `validate_output`
- `check_guard`（部分）
- `check_requirement`（部分）
