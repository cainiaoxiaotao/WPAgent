# evolution Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装进化系统相关能力：

- Trace 记录与结构化存储
- 经验蒸馏（成功 Trace → 候选经验）
- Skill 注册与元数据管理
- Skill 确定性回归评测
- Skill 匹配（根据任务条件推荐 Skill）
- 候选经验列出与状态查询

## 预计依赖

- `agent/evolution/` — 进化系统各模块（controller、distiller、evaluator、skill_registry、trace_store、provenance、utils）

## 预计对应 @tool

- `list_evolution_candidates`
- `list_skills`
- `match_skills`
- `evaluate_evolution_candidate`
