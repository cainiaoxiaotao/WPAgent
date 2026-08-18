---
name: recovery-management
description: 失败恢复管理 - 统一处理工具失败、运行失败、验证失败、重试、回退和用户硬约束保护
requires_skills:
  - lifecycle-management
step_patterns:
  - failed
  - error
  - rejected
  - blocked
  - diagnose
  - repair
  - retry
  - recovery
  - validate
  - monitor
tool_groups:
  - wrf
  - palm
  - remote
  - knowledge
  - file_control
  - simulation_control
  - execution
---

## 职责

`recovery-management` 是 WPAgent 的统一失败恢复入口。任何工具失败、软件运行失败、输出验证失败、数据缺失、远程操作异常或用户硬约束未满足时，先加载本 Skill，再决定诊断、修复、回退、重试、补数据、继续监控或停止并反馈用户。

本 Skill 不代表所有失败都可以自动修复。它的首要职责是保护用户目标，防止把失败、中间产物或降级结果说成任务完成。

## 路由规则

根据失败证据选择要读取的分文件：

| 失败场景 | 应读取的提示词 | 处理方向 |
|---|---|---|
| 任意失败、阻塞、重试、恢复或完成状态需要更新 | [统一生命周期规则](../lifecycle-management/SKILL.md) | 判断 SimulationCase、WorkflowStep、SoftwareRun、Artifact 等状态如何保守更新 |
| WRF `run_wrf`、`check_wrf_job`、`real.exe`、`wrf.exe`、rsl 日志或 WRF 输出验证失败 | [WRF 恢复](references/wrf-recovery.md) | 收集 rsl、namelist、运行目录和验证报告，定位原因 |
| WRF rsl 出现 FATAL、`does not exist`、`Cannot open file` 或陌生错误文本 | [WRF FATAL 诊断](references/wrf-fatal-diagnosis.md) | 先按证据链判断是缺文件、参数、数据、数值还是环境问题 |
| WRF 诊断后需要受控重试、回退步骤或限制 attempt | [WRF 重试](references/wrf-retry.md) | 判断是否允许重试，回到合适 WorkflowStep |
| PALM `run_palm`、`check_palm_job`、RUN_CONTROL、PALM 日志或 PALM 输出验证失败 | [PALM 恢复](references/palm-recovery.md) | 收集 PALM 日志、driver、namelist 和验证报告，定位原因 |
| PALM 诊断后需要受控重试、回退步骤或限制 attempt | [PALM 重试](references/palm-retry.md) | 判断是否允许重试，回到合适 WorkflowStep |
| PALMPY static driver 失败、建筑/地形/土地利用尺寸不一致、`shape mismatch`、`100×100 vs 101×101` | [PALM driver 与网格契约](../palm-driver-generation/references/palm-driver-contract.md) 和 [PALMPY static driver 流程](../palmpy-workflow/references/static-driver-workflow.md) | 先查输入契约、配置契约和环境依赖，再判断是否为 PALMPY 软件 bug |
| namelist 校验失败 | 回到对应 namelist generation Skill | 修复配置，不跳过校验 |
| 数据缺失、时间覆盖不足、雷达/ERA5/driver 输入不满足 | 加载 `data-preparation` | 补齐数据或停止反馈缺失项 |
| 远程连接、上传、下载、目录或权限异常 | 先按本 Skill 判定失败类型，再用远程工具诊断 | 不猜测 host、username、ssh_alias，不手工替代标准流程 |
| 输出未满足用户分辨率、时间范围、domain、变量或 FDDA 要求 | 读取对应 WRF/PALM 恢复提示词 | 不得把不完整输出报告为成功 |
| 修复方案需要降级用户目标 | 停止并请求用户确认 | 用户确认前不得执行降级 |

## 强制规则

1. 业务工具返回 `status=failed`、`status=error`、`status=rejected`，或返回内容说明阶段失败时，下一步必须先按本 Skill 路由，不要自由发挥。只读查询、列表、搜索、路径定位和文件检查失败不自动进入恢复，也不修改业务生命周期；先从 Artifact 和生命周期记录重新取证。
2. 如果工具结果包含 `recommended_next_skill`、`runtime_next_step_hint` 或类似下一步提示，必须优先执行该路由；若提示不是本 Skill，但属于失败恢复场景，应先加载本 Skill 统一判断。
3. 专用工具失败后，不得直接用 `ssh_execute` 手工替代完整标准流程；`ssh_execute` 只能用于读取日志、检查目录、确认文件或受控清理。`execute_python` 可用于失败数据修复、格式转换和诊断分析，但不得替代软件执行类标准工具，持久文件必须通过 `publish_artifact` 登记。
4. 用户硬约束未满足时，不能返回 succeeded，也不能说“完成”。必须说明未满足项、证据和下一步恢复方案。
5. 降级方案只能作为建议提出，不能自动执行。包括关闭 FDDA、缩短时间、降低分辨率、跳过 domain、把完整 WRF 改成 WPS-only。
6. 每次失败恢复都要保留失败证据：`SoftwareRun`、`WorkflowStep`、配置、日志、关键 artifact 和修复建议。
7. 同类错误多次重试仍失败时，应停止并向用户说明，而不是无限循环重试。
8. 需要更新生命周期状态时，先读取 [统一生命周期操作](../lifecycle-management/references/lifecycle-operations.md)，按保守原则更新原有记录。
9. 雷达 FDDA 场景中，`convert_radar_to_obs` 失败或 `coverage.ok=false` 时，不得使用历史 `radar_*.obs` 顶替本次产物；必须回到 `data-preparation` 修复转换或向用户说明数据不足。
10. WRF 正常结束且 wrfout 已生成时，FDDA 证据不足记为 `unconfirmed`，不得把它解释为零摄入，也不得把 SoftwareRun 误判为 failed；只有日志明确给出观测计数时才能判断摄入数量。FM-35 PROFILER 中 `QC=129` 表示地球相对风，不是坏数据。
11. PALMPY 或 WRF4PALM 失败时，先检查本次 ConfigVersion、Artifact 和 SoftwareRun 的输入契约。只有确认输入、配置和运行环境都正确，且错误位于第三方软件内部时，才可提出修改远程第三方源码；执行前必须说明这是临时实验补丁，并获得用户确认。

## 输出要求

恢复阶段给用户汇报时，应包含：

- 失败发生在哪个阶段。
- 已确认的证据。
- 当前是否影响用户硬约束。
- 下一步要加载或回退到哪个能力阶段。
- 是否需要用户确认。

不要把内部 JSON 大段贴给用户，除非用户明确要求。

## 生命周期路由

恢复期间的 WorkflowStep、SimulationCase、SoftwareRun 和 Artifact 处理统一遵循 [lifecycle-management](../lifecycle-management/SKILL.md) 的 [恢复与状态规则](../lifecycle-management/references/workflow-step-status.md)。本 Skill 只恢复原步骤；修复成功回到 `running`，确认不可恢复才进入 `failed`。
