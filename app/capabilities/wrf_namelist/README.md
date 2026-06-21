# wrf_namelist Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

重构后此模块将封装 WRF namelist 生成与校验相关的能力：

- namelist.input & namelist.wps 生成
- namelist 约束校验（嵌套、配对、稳定性、IO 格式）
- 参数修改决策记录（apply_changes）
- namelist schema 定义
- 已知参数集合、必填参数集合
- io_form 自动修正逻辑
- 物理方案配对规则
- 嵌套网格几何约束

## 预计依赖

- `app/services/namelist_renderer.py` — namelist 模板渲染
- `app/services/namelist_schemas.py` — 参数 schema
- `knowledge/constraints/` — 约束规则

## 预计对应 @tool

- `generate_namelist`
- `validate_namelist_config`
- `apply_changes`
- `validate_wrf`（部分）
