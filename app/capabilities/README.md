# Capabilities 目录

## 用途

本目录是 WPAgent 从"工具堆叠系统"重构为"能力模块系统"后的目标模块存放位置。

**当前状态：占位目录，不接入任何运行逻辑。**

## 规则

1. 每个子目录对应一个 Capability 模块
2. 模块内部可自行组织目录结构（service.py、engine.py、rules.py、templates/ 等）
3. 模块对外统一导出能力接口
4. 模块不直接注册为 @tool——由 agent/tools/ 中的 Tool 包装器调用
5. 模块不应导入 agent/ 层代码
6. 在迁移前每个模块目录下仅保留 README.md

## 候选模块

| 目录 | 对应领域 | 说明 |
|------|---------|------|
| `wrf_namelist/` | namelist 生成与校验 | generate_namelist、validate_namelist_config、apply_changes 等 |
| `palm/` | PALM 全流程 | PALMPY/WRF4PALM/PALM 三个子阶段 |
| `validation/` | L1/L2/L3 验证 | validate_output 及相关检查 |
| `knowledge/` | 知识库管理 | query/search/write 知识库 |
| `data_source/` | 数据源注册与获取 | 气象/地形/土地利用数据 |
| `radar/` | 雷达数据处理 | CDWL 雷达数据注册与格式转换 |
| `web_search/` | 联网搜索 | 互联网搜索与网页抓取 |
| `evolution/` | 进化系统 | Skill 注册、评测、匹配 |
| `remote_access/` | 远程访问 | SSH 执行、文件传输 |
| `visualization/` | 可视化 | 绘图提示词生成与编排 |
