# 受控进化系统

## 定位

WPAgent 的“进化”是外部知识与策略的受控更新，不是在线训练基础模型。系统从成功运行中提炼可审核的 Skill，并通过确定性评测、人工发布和版本回滚控制其影响范围。

## 数据流

```text
Agent 运行
  → 结构化 Trace
  → 质量门检查
  → 候选经验
  → 回归评测
  → 人工确认发布
  → 已发布 Skill
  → 仅补全用户未提供的参数
```

### Trace

每次 `WpaAgent.run()` 在 `data/traces/{project_id}/{run_id}/trace.json` 写入：

- 模型、Provider、系统提示词和工具 Schema 哈希
- 用户输入、事件、工具输入输出和执行状态
- 质量门指标、产物路径和最终回复
- 脱敏后的配置数据，不记录明文密钥

Trace 采用增量原子写入，异常退出后仍保留已完成的证据。

### 参数溯源

`generate_namelist` 会在输出目录生成 `parameter_provenance.json`。每个参数记录值、来源类型、来源 ID、理由、证据和置信度。

来源优先级遵循：

1. 用户明确输入
2. 已验证场景预设
3. 已发布 Skill
4. 确定性派生值
5. 代码默认值

Skill 只能补全缺失参数，不能覆盖用户输入。

### 候选与 Skill

- 候选：`knowledge/candidates/`，属于运行期状态，不自动生效。
- 已发布 Skill：`knowledge/skills/`，通过评测并经人工确认后生效。
- 历史版本：`knowledge/skill_archive/`，供回滚使用。
- 原始 Markdown 经验仍可供模型检索，但不再直接修改科学配置。

## 发布门控

候选发布必须同时满足：

- 至少有一条 Trace 或人工证据；
- 包含参数建议或可执行步骤；
- 至少匹配一个评测样例；
- 不降低回归集通过率；
- 所有正向样例仍保持有效；
- 候选状态为 `approved`；
- 管理 API 收到显式 `confirm=true`。

LLM 工具只提供查询、匹配和评测能力。发布与回滚没有注册为 LLM 工具，只能通过“进化中心”或管理 API 执行。

## API

| 方法 | 路径 | 作用 |
|------|------|------|
| GET | `/api/traces` | 列出 Trace |
| GET | `/api/traces/{project_id}/{run_id}` | 获取完整 Trace |
| GET | `/api/evolution/candidates` | 列出候选 |
| POST | `/api/evolution/candidates/{id}/evaluate` | 运行回归评测 |
| POST | `/api/evolution/candidates/{id}/publish` | 人工确认发布 |
| POST | `/api/evolution/candidates/{id}/reject` | 拒绝候选 |
| GET | `/api/evolution/skills` | 列出已发布 Skill |
| POST | `/api/evolution/skills/{id}/rollback` | 回滚 Skill |

## 当前边界

- 当前评测是确定性 namelist 回归评测，不替代真实 WRF/PALM 科学验证。
- 当前不会自动修改代码、系统提示词或模型权重。
- 当前不会自动发布候选，避免单次偶然成功污染生产策略。
- 扩展到自动代码修复前，应增加沙箱、代码评测集、灰度发布和权限审计。
