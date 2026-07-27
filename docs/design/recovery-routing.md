# 恢复路由

恢复路由用于处理工具失败、软件运行失败、下载失败、验证失败和流程走偏。它的目标不是立刻把案例判定为失败，而是保留当前上下文，诊断是否可恢复。

![Recovery Routing](../assets/images/recovery-routing.svg)

## 设计目标

- 错误发生时不丢失当前 SimulationCase 和 WorkflowStep。
- 优先进入 `blocked`，而不是直接 `failed`。
- 让 `recovery-management` 统一处理 WRF、PALM、下载、配置和验证问题。
- 明确哪些问题可自动恢复，哪些需要开发者修复。

## 标准流程

```text
Tool or solver failure
→ set WorkflowStep blocked
→ load recovery-management
→ diagnose from logs and artifacts
→ repair if possible
→ return to original WorkflowStep
→ mark failed only if unrecoverable
```

## 失败类型

| 类型 | 示例 | 处理方式 |
|---|---|---|
| 输入缺失 | ERA5 时间不覆盖、雷达文件缺失。 | 回到数据准备。 |
| 配置错误 | namelist 参数非法、domain 偏移。 | 回到配置生成或校验。 |
| 软件失败 | `real.exe`、`wrf.exe`、`palmrun` 失败。 | 读取软件日志并诊断。 |
| 下载失败 | 远程输出存在但本地未收集。 | 检查 DownloadRun 和 Artifact。 |
| 验证失败 | L1／L2 不通过。 | 生成验证 Artifact 并决定是否优化或修复。 |
| 工具代码 bug | Python 异常、变量未定义。 | 开发者修复代码，不能让 LLM 绕过门禁。 |

## 状态边界

- `blocked` 表示当前步骤可恢复或等待外部条件。
- `failed` 表示确认不可恢复或用户放弃。
- Candidate 失败不一定导致 Baseline 或整个 SimulationCase 失败。
- 已完成的 SimulationCase 不应因为后续可选优化失败而被改成 failed。

## 与 Skill 的关系

业务 Skill 发现失败后，应加载 `recovery-management`。恢复完成后，流程回到原业务 Skill，而不是在恢复 Skill 中继续完成所有业务。

## 禁止行为

- 不要用 `ssh_execute` 绕过标准 WRF／PALM 工具链。
- 不要因为一次工具失败就删除整个案例。
- 不要把工具 bug 包装成用户输入错误。
- 不要在没有 Artifact 的情况下声称结果已保存。

## 后续演化

后续可以为常见失败建立结构化 issue registry，并把恢复成功案例自动交给经验沉淀判断。
