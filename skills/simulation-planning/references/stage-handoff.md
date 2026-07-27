# WorkflowStep 交接

本文件用于 planning 完成后的交接说明。交接目标是让下一步 `WorkflowStep` 知道要做什么、已有信息是什么、还缺什么。

## 动态 Skill 加载边界

当前 WPAgent runtime 支持通过工具加载 Skill，但不要假设后续 Skill 已经自动完成执行。正确表述是：

- “下一步建议为 `data-preparation`。”
- “当前 `RuntimeContext.workflow_step_id` 应指向数据准备步骤。”
- “可使用 `load_skill` 加载 `data-preparation` 后继续。”

不要说：

- “已经进入 data-preparation Skill。”
- “已经完成 wrf-namelist-generation。”
- “已经提交 WRF/PALM 软件运行。”

## 常见下一步

根据 `SimulationCase` 和已有条件选择下一步：

- WRF 新模拟：通常是 `data-preparation`。
- WRF 且已有完整输入数据：可以建议 `wrf-namelist-generation`。
- PALM 新模拟：通常是 `data-preparation` 或 `palm-driver-generation`。
- WRF-PALM 耦合：先完成 WRF 相关步骤，再进入 `palm-driver-generation`。
- 已有模拟结果：可以进入 `visualization-and-reporting`。
- 出现错误：加载 `recovery-management` 进行恢复路由。

## 交接内容

规划完成时，应给下一步留下这些信息：

- `project_id`。
- `conversation_id`。
- `simulation_case_id`。
- 当前或下一 `workflow_step_id`。
- 推荐加载的 `skill_refs`。
- 已确认的 `target_area`、`simulation_domain`、`target_time`、`simulation_time`。
- 已知数据、artifact、远程环境约束。
- 用户硬约束、禁止降级项和成功标准。
- 仍缺失的信息和需要用户确认的问题。

如果已经有 `SoftwareRun`、`DownloadRun` 或 `Artifact`，交接中应引用对应 ID；不要使用旧作业或旧计划标识表达。

## 给用户的回复方式

回复用户时，应简洁说明：

1. 当前规划对应哪个 `SimulationCase`，或需要创建哪个 `SimulationCase`。
2. 已规划哪些高层 `WorkflowStep`。
3. 当前或下一步应加载哪个 Skill。
4. 下一步需要用户补充什么，或建议继续执行哪个步骤。

如果当前只是中间阶段完成，必须明确说“中间完成”，不要说整个模拟任务已完成。推荐格式：

```text
已完成：
中间产物：
未完成：
阻塞原因：
下一步：
```

如果下一步需要降级或替代方案，必须写明“需要用户确认”，不能自行继续。

不要把内部 JSON 全量贴给用户，除非用户明确要求查看。

## 与其他文件的关系

- 交接内容来自 [需求解析](requirement-analysis.md)。
- 缺失信息判断来自 [追问策略](clarification-policy.md)。
- `SimulationCase` 信息来自 [SimulationCase 管理](case-management.md)。
- `WorkflowStep` 信息来自 [WorkflowStep 创建与维护](plan-creation.md)。
