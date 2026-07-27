---
name: experience-and-evolution
description: 经验记录、知识库治理与 Skill 进化候选管理。用于在 WRF/PALM/WRF-PALM 工作流结束后沉淀可复用经验；用户主动添加、查询、删除、整理知识；以及基于 `SimulationCase` 关联的 `Artifact`、`Trace`、报告和日志写入经验、列出候选、匹配已发布 Skill、评测 evolution candidates。不要将单次观察直接升级为全局规则；LLM 不直接发布或回滚 Skill。
requires_skills:
  - lifecycle-management
step_patterns:
  - write_experience
  - user_add_knowledge
  - delete_user_knowledge
  - list_user_knowledge
  - list_knowledge
  - search_knowledge
  - query_knowledge
  - list_evolution_candidates
  - evaluate_evolution_candidate
tool_groups:
  - knowledge
  - evolution
---

## 职责

管理 WRF/PALM 工作流中的长期经验与知识。该 Skill 是长期记忆的质量控制入口：负责从真实 `SimulationCase` 中沉淀有证据、有边界、可追溯的经验；支持用户主动管理知识；并将高价值经验整理为待评测的 Skill 进化候选。

该 Skill 不负责直接修改、发布或回滚生产 Skill。

## 任务路由

根据用户意图或当前工作流状态读取对应分文件：

- 工作流完成后总结经验、写入经验、复盘 `SimulationCase`、从报告中提炼经验：读取 [经验沉淀](references/experience-capture.md)。
- 用户要求添加、查询、列出、删除、整理知识库内容：读取 [知识库管理](references/knowledge-management.md)。
- 用户要求查看候选、匹配已发布 Skill、评测进化候选：读取 [Skill 进化候选](references/evolution-candidates.md)。
- 需要判断经验能否升级为候选、候选能否用于 Skill 修改、或说明发布/回滚边界时：读取 [进化治理](references/evolution-governance.md)。

如果一次任务同时涉及多类操作，先读取最直接相关的分文件；需要跨阶段时再读取其他分文件。

## 触发时机

以下节点必须加载本 Skill，判断是否需要经验沉淀：

- `SimulationCase` 满足用户原始目标并准备闭环时。
- WRF、PALM、WRF4PALM、PALMPY 或数据下载的关键 `SoftwareRun` 成功完成后。
- 失败恢复闭环后，尤其是配置、环境、输入数据、运行日志或下载问题被确认修复时。
- 输出验证、可视化报告或优化迭代形成可复用结论后。
- 用户明确要求“总结经验”“沉淀经验”“记住这次问题”“加入知识库”时。

触发本 Skill 不代表一定写入经验。若没有可复用结论、证据不足或只是一次临时操作，应明确说明“本轮不新增经验”，并保留原因。

## 通用原则

- 事实、推测和建议必须区分清楚。
- 单次 `SimulationCase` 经验不能直接写成全局规则。
- 写入经验前必须查询已有知识，避免重复和冲突。
- 每条经验必须保留 provenance，例如 `simulation_case_id`、`workflow_step_id`、`software_run_id`、artifact、日志、报告或 trace。
- 用户手动添加的知识不被自动覆盖。
- 未经评测的 evolution candidate 不得用于自动决策。
- LLM 只能沉淀、查询、匹配和评测；发布与回滚不在 LLM 工具范围内。

## 生命周期路由

经验记录使用 SimulationCase、WorkflowStep、Artifact、SoftwareRun 和 Trace 作为证据时，统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [字段与追溯规则](../lifecycle-management/references/lifecycle-model.md)。`write_experience` 保存到知识库并创建待评测候选；不要直接修改生命周期 JSON。

## 真实工具

- `query_knowledge`：读取指定 topic 的完整知识。
- `search_knowledge`：按关键词搜索知识库。
- `list_knowledge`：列出系统知识库主题。
- `write_experience`：保存经验到 `knowledge/experience/`，并创建待评测 evolution candidate。
- `user_add_knowledge`：导入用户提供的文本或 URL 知识。
- `list_user_knowledge`：列出用户导入知识。
- `delete_user_knowledge`：删除用户知识条目。
- `list_evolution_candidates`：列出候选经验。
- `evaluate_evolution_candidate`：运行确定性回归评测；通过不代表自动发布。
- `list_skills`：列出已发布 Skill。
- `match_skills`：根据任务上下文匹配已发布 Skill，不修改配置。
