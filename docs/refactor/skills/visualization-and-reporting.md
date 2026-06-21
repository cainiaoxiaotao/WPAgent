# visualization-and-reporting Skill 规划

## 当前定位

`visualization-and-reporting` 是 WRF/PALM 输出验证通过后的结果展示阶段。

它负责根据用户目标、输出 artifact 和绘图规范生成图、摘要、对比结果和用户可读报告。

## 类型定义

```text
Skill：visualization-and-reporting
Capability：visualization_and_reporting
主要 Tools：plot_control、artifact_control、case_control、plan_control、knowledge_control、simulation_status
核心 action：plot_control(action="generate")
运行位置：wrf-output-validation 或 palm-output-validation 通过之后
```

## 目标

```text
把通过验证的模拟输出转化为可审查、可复现、可解释的图表和报告。
```

具体目标：

- 读取 WRF/PALM output artifact。
- 根据 objectives 选择图种。
- 默认围绕 `target_area` A 和 `target_time` B 生成结果图和结论。
- 对 `simulation_domain` C / `simulation_time` D 只做背景说明或必要 overview，不把扩展计算范围误写成用户目标范围。
- 应用项目绘图规范。
- 生成图片、数据摘要和报告。
- 登记 plot/report artifact。
- 为经验沉淀提供摘要证据。

## Target 优先原则

如果模拟过程中为了边界、spin-up 或数值稳定性扩大了计算区域 C 或延长了计算时间 D，报告必须明确区分：

| 范围 | 报告用途 |
|---|---|
| `target_area` A | 主要结论、指标统计、图表裁剪、用户目标回答。 |
| `target_time` B | 主要时间序列、峰值分析、事件分析。 |
| `simulation_domain` C | 只用于说明计算背景、边界条件和 overview 图。 |
| `simulation_time` D | 只用于说明 spin-up、完整运行时间和边界过渡。 |

默认图表应裁剪或筛选到 A / B；如果展示 C / D，标题和图注必须说明这是“计算范围”而非“用户目标范围”。

输出 artifact 应记录：

```json
{
  "analysis_scope": {
    "area_basis": "target_area",
    "time_basis": "target_time"
  },
  "simulation_scope_used_for_context": true
}
```

## 输出

```json
{
  "status": "ready",
  "case_id": "chengdu_heat_202407",
  "stage": "visualization_and_reporting",
  "artifacts": [
    {
      "artifact_id": "wind_field_plot_v1",
      "type": "plot",
      "status": "available"
    },
    {
      "artifact_id": "simulation_report_v1",
      "type": "report",
      "status": "available"
    }
  ],
  "next_stage": "experience-and-evolution"
}
```

## Capability 内部模块

```text
code/V4/app/capabilities/visualization_and_reporting/
  __init__.py
  engine.py
  models.py
  output_reader.py
  plot_plan_builder.py
  style_resolver.py
  plot_renderer.py
  report_builder.py
  artifact_registrar.py
  config/
    plot_catalog.yaml
    style_policy.yaml
    report_templates.yaml
  templates/
    report.md.j2
  schemas/
    visualization_request.schema.json
    plot_plan.schema.json
    visualization_result.schema.json
```

## Tool 使用原则

```text
plot_control
artifact_control
case_control
plan_control
knowledge_control
simulation_status
```

默认不启用 `web_control`。

## 当前阶段结论

```text
visualization-and-reporting = 将验证通过的模拟输出转化为图表、摘要和可追踪报告 artifact。
```

当前规划只定义目标架构，不表示已经实现。
