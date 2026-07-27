# 执行约束与禁止降级

本文件用于把用户需求转为 `SimulationCase.metadata` 和 `WorkflowStep.metadata` 中的硬约束，防止后续阶段擅自改变目标、跳过要求或把中间产物说成完成。

## 核心原则

用户明确提出的目标是硬约束，不是可随意优化的建议。

如果后续工具失败、数据缺失或环境不满足，Agent 只能：

- 报告当前失败阶段。
- 列出缺失项或失败证据。
- 给出可选修复方案。
- 询问用户是否接受降级或替代方案。

Agent 不能自行把原目标改成更容易完成的目标。

## 必须固化的约束

在创建或更新 `SimulationCase` 时，应在 `metadata` 中记录以下结构：

```json
{
  "requirements": {
    "simulation_type": "wrf",
    "target_area": "",
    "target_time": "",
    "simulation_time": "",
    "target_resolution": "",
    "target_domains": [],
    "required_data": [],
    "output_purpose": ""
  },
  "hard_constraints": [
    {
      "name": "radar_assimilation",
      "required": true,
      "source": "user_explicit",
      "downgrade_requires_user_confirmation": true
    }
  ],
  "success_criteria": [
    "输出必须覆盖用户要求的时间范围",
    "输出必须包含用户要求的目标分辨率或目标 domain",
    "如果要求雷达融合，WRF 日志必须确认观测被读入"
  ],
  "forbidden_downgrades": [
    "不要把 FDDA 改成普通 WRF",
    "不要把完整 WRF 改成 WPS-only",
    "不要把 1km 目标改成 3km 输出",
    "不要缩短用户要求的输出时段"
  ]
}
```

不要求所有字段一开始都完整。未知值可以写空字符串、空数组或放入 `missing_required_info`，但已知硬约束必须记录。

## 常见硬约束

以下用户表达必须转成硬约束：

- “融合雷达数据”“雷达同化”“把雷达加入 WRF”：必须记录 `radar_assimilation=true`，不允许自动降级为普通 WRF。
- “要 1km 分辨率”：必须记录目标分辨率，不允许只生成 3km 后报告成功。
- “要 12:00 到 18:00”：必须记录目标时间范围，不允许只输出部分时段后报告成功。
- “完整跑 WRF”：不能把 `wps_only` 或 `met_em` 生成当作最终完成。
- “用于 PALM / WRF4PALM”：必须记录后续驱动需求，WRF 输出变量和时间覆盖要满足后续链路。

## 失败后的行为

工具或阶段失败后，先判断失败是否影响硬约束：

- 影响硬约束：当前步骤必须进入 `failed` 或 `blocked`，不能继续伪装推进。
- 不影响硬约束：可以继续，但必须记录 warning 和剩余风险。

典型判断：

- FDDA `.obs` 缺失：回到 data-preparation，不能改跑普通 WRF。
- `OBS_DOMAIN*` 生成失败：停在 execution / diagnosis，不能跳过同化。
- `real.exe` 失败：加载 `recovery-management` 进行恢复路由，不能说 WRF 已完成。
- `wrfout` 缺目标 domain：进入 output-validation failed，不能报告成功。
- 输出时间不足：进入 output-validation failed 或 blocked。

## 降级规则

降级必须由用户确认。降级包括：

- FDDA → 非 FDDA。
- 完整 WRF → WPS-only。
- 高分辨率 → 低分辨率。
- 指定时段 → 更短时段。
- WRF4PALM / PALM 目标 → 只生成 WRF 图表。
- 本地可追踪 Artifact → 只保留远程临时文件。

当需要降级时，回复必须包含：

```text
当前目标：
失败证据：
可修复方案：
可选降级方案：
需要用户确认：
```

在用户确认前，不得执行降级方案。

## WorkflowStep metadata

创建 `WorkflowStep` 时，可以把相关约束复制到每个步骤的 `metadata` 中，方便动态加载 Skill 后仍能读取约束：

```json
{
  "required_capabilities": ["radar_fdda"],
  "hard_constraints": ["radar_assimilation", "target_resolution", "target_time"],
  "success_criteria": ["FDDA logs confirm observations ingested"],
  "blocked_if_missing": ["radar_obs_artifact", "namelist_fdda_params"]
}
```

不要把约束只写在对话回复里；必须写入 `SimulationCase.metadata` 或 `WorkflowStep.metadata`，否则后续阶段容易遗忘。

## 回复边界

回复用户时必须区分：

- `已完成`：已经有工具结果、Artifact 或验证结果支撑。
- `中间完成`：例如 WPS 成功、namelist 生成、数据下载完成。
- `未完成`：目标结果尚未生成或尚未验证。
- `阻塞`：缺用户输入、缺数据、缺环境或工具失败。
- `下一步`：可执行的后续动作。

不能把中间完成写成最终完成。
